"""Kural dilinin işi (22 Aralık 2026): açık ilanların şartlarını kural.py'nin talimatıyla ikinci kez okutur ve okumaya bağlar.

KURAL = False iken hiçbir şey yapmaz: istek göndermez, dosya yazmaz. Okuyucu onu kendi işinden sonra çağırır
(okuyucu.rule_pass, read_and_publish'in son adımı).

Üç adım, her biri kendi başına: collect (biten toplu işin yanıtı ai/kural/<id>.json'a olduğu gibi yazılır), submit (yeni ya da kadro
listesi değişen ilan gönderilir), bind (yanıt telefonun biçimine çevrilip okumaya yazılır). bind her çalıştırmada baştan derler:
sözlük, belge listesi ya da derleme düzelince ilan yeniden okutulmaz. Kadro listesi değişen okumadan eski kurallar silinir
(kural.fingerprint). Durum ve harcama okuyucununkinden ayrıdır: buradaki bir hata ilk okumayı durdurmaz.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import math
import time

import duzeltme
import ikiz
import il
import kredi
import kural
import okuyucu
import sinama
import sira
import sozluk
import yama

DIR = okuyucu.OUT / "kural"
STATE = DIR / "durum.json"
MONTHLY_LIMIT_USD = 40.0        # bu işin kendi aylık sınırı (okuyucunun sınırı ayrıca geçerli)
MONTH_LIMITS = {"2027-01": 90.0}        # kullanıcı 31 Aralık 2026: "90 dolar olsun" (üniversite ilanlarının hepsi de okunsun); krediyi aşamaz (kredi.py)
RESERVE_USD = 4.0               # sınırın son bu kadarı memur ve İŞKUR ilanlarına ayrılır, üniversite ilanlarına harcanmaz (waits)
DAY_USD = 1.0                   # ayın kalan her günü için de bu kadarı onlara ayrılır (günde ~8 memur ilanı 0,6 $, İŞKUR 0,3 $)
ACADEMIC_USD = 0.2              # bir üniversite ilanının ortalama tutarı (Aralık 2026: 78 ilan 15,84 $)
PER_RUN = 10                    # bir çalıştırmada en çok bu kadar ilan gönderilir
BIND_PER_RUN = 25               # bir çalıştırmada en çok bu kadar okuma yeni read_at alır: telefonlar hepsini birden indirmesin
ATTEMPTS = 2
DOWNLOADS = 12                  # belgesi indirilemeyen ilan bu kadar çalıştırmada denenir (para harcanmaz; portal kısa süre kapanabilir)
PAUSE = 1.5                     # belge indirmeleri arasındaki saniye: portal arka arkaya isteklerde bağlantıyı kesiyor
WAIT = 600                      # yeni gönderilen iş en çok bu kadar saniye beklenir: yeni ilan telefonlara kurallarıyla birlikte çıksın
POLL = 20
QUEUES = (kural.MODEL, "claude-opus-5-5")       # ilk sıra tıkanırsa ikincisi (sira.py); fiyatları aynı (4 $ / 20 $, toplu işte yarısı)
LATE = 12                       # dakika: bitmeyen kural paketi sonraki çalıştırmada öteki sıraya geçer (bugüne kadar en uzunu 7,7 dakika sürdü)
BYTES = 22_000_000              # belgelerin base64 öncesi toplamı (okuyucu.submit ile aynı)
# $ / milyon token (girdi, çıktı, önbellek okuma, önbellek yazma); toplu işte yarısı.
PRICES = {"claude-opus-5": (4.0, 20.0, 0.20, 5.0), "claude-sonnet-5": (2.0, 10.0, 0.10, 2.5)}


def limit() -> float:
    """İçinde bulunulan ayın sınırı."""
    return MONTH_LIMITS.get(okuyucu.month(), MONTHLY_LIMIT_USD)


def cost(model: str, u) -> float:
    price = next((v for k, v in PRICES.items() if str(model).startswith(k)), max(PRICES.values()))
    used = (u.input_tokens or 0, u.output_tokens or 0, u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0)
    return sum(a * b for a, b in zip(used, price)) / 1e6 * okuyucu.BATCH_DISCOUNT


def load_state() -> dict:
    s = okuyucu.read_state_file(STATE, {}) if STATE.exists() else {}
    for k, v in (("pending", []), ("attempts", {}), ("spent", {})):
        s.setdefault(k, v)
    return s


def save_state(s: dict) -> None:
    okuyucu.write_atomic(STATE, json.dumps(s, ensure_ascii=False, indent=1, sort_keys=True))


def answer(lid: str) -> dict | None:
    try:
        return json.loads((DIR / f"{lid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def posts(rec: dict) -> list:
    return (rec.get("akademik") or {}).get("rows") or rec["result"].get("positions") or []


def stripped(rec: dict) -> dict:
    """Okumanın kuralsız, düzeltme ilansız, bölünmemiş hali (kopya); elle düzeltilen bilgileri yerinde (yama.py)."""
    rec = json.loads(json.dumps(rec))
    for r in (rec.get("akademik") or {}).get("rows") or []:
        if "fields_ilan" in r:
            r["fields"] = r.pop("fields_ilan")      # kural.compiled, alanı öteki yazılışlarıyla yazmış
    il.undone(rec)
    ikiz.undone(rec)        # satırlar yerine dönsün ki düzeltmenin satır sıraları tutsun
    duzeltme.undone(rec)
    for box in (rec["result"], rec.get("akademik") or {}):
        box.pop("kurallar", None)
        for p in (box.get("positions") or []) + (box.get("rows") or []):
            if isinstance(p, dict):
                p.pop("kural", None)
                p.pop("okul", None)     # kural.NO_SCHOOL yazar
                p.pop("kural_denendi", None)    # sinama.settled yazar
    return yama.apply(rec)


def why_not(rec: dict | None, lid: str, s: dict) -> str:
    """İlan neden gönderilmez; gönderilecekse boş."""
    if not rec or not isinstance(rec.get("result"), dict) or not posts(rec):
        return "okuması ya da kadrosu yok"
    if rec.get("korunsun"):
        return "elle yazılmış okuma"
    now = okuyucu.tr_now().date()
    days = okuyucu.round_days(rec.get("range") or "", now)
    if days and (days[1] < now or days[1] == now and rec["result"].get("academic")):      # üniversite ilanı son gününde artık okutulmaz (0,2 $)
        return "başvurusu bitmiş"
    if any(lid in p["ids"] for p in s["pending"]):
        return "sırada"
    print_ = kural.fingerprint(stripped(rec))      # ikizinden ayrılan okuma eksik satırlarıyla yeniden (paralı) okutulmasın
    a = answer(lid)
    if a and a.get("imza") == print_:
        return "kuralları var"
    if s["attempts"].get(f"{lid}:{print_}", 0) >= ATTEMPTS:
        return "okunamadı"
    return ""


def room(s: dict) -> int:
    """Bugün daha kaç üniversite ilanı gönderilebilir. Ayın sınırından sınırın sonu (RESERVE_USD) ve kalan günlerin payı (DAY_USD) düşülür: 40 $'lık ayda
    ilk gün 30 ilan, sonra memur ve İŞKUR ilanlarının o gün harcamadığı kadar, son gün 36 $'a kadar kalan. 30-31 Aralık 2026'da 232 üniversite ilanı
    açıldı: 78'i bir günde 16 $ tuttu, 151'i yeni aya kaldı; hepsi birden gitse 30 $ olur, memur ilanlarına bir ay boyunca 10 $ kalırdı. Claude
    kredisinin yenilenmesine kalan günlerin payı da böyle korunur (kredi.spare)."""
    now = okuyucu.tr_now()
    left = calendar.monthrange(now.year, now.month)[1] - now.day
    usd = min(limit() - RESERVE_USD - left * DAY_USD - s["spent"].get(okuyucu.month(), 0.0), kredi.spare(kredi.NEED_USD + kredi.FIRST_USD, rules=s))
    return max(0, math.ceil(round(usd / ACADEMIC_USD, 6)) - sum(len(p["ids"]) for p in s.get("pending") or []))      # yoldakilerin parası henüz yazılmadı


def waits(rec: dict, s: dict) -> bool:
    """Üniversite ilanı sırasını (room) bekliyor mu. Telefon onu o güne kadar akademik okumasıyla değerlendirir."""
    return bool(rec["result"].get("academic")) and not room(s)


def affordable(p: dict, s: dict) -> bool:
    """Paketin ilanları iptal edilirse bu ay yeniden gönderilebilir mi (sınır, waits)."""
    rest = {**s, "pending": [q for q in s.get("pending") or [] if q is not p]}
    return s["spent"].get(okuyucu.month(), 0.0) < limit() and not any(waits(rec, rest) for lid in p["ids"] if (rec := okuyucu.stored(lid)))


def submit(client, listings: list, metas: dict, s: dict, dry: bool = False) -> list:
    due = [l for l in listings if not why_not(okuyucu.stored(l["id"]), l["id"], s)]
    # Memur ilanları önce: akademik ilanların çok olduğu günde beklemesinler. Üniversite ilanlarının günlük payı var; başvurusu önce biten önce gider.
    ak = [l for l in due if okuyucu.stored(l["id"])["result"].get("academic")]
    ak.sort(key=lambda l: (okuyucu.round_days(l.get("range") or "", okuyucu.tr_now().date()) or [dt.date.max] * 2)[1])
    todo = [l for l in due if l not in ak] + ak[:room(s)]
    if len(todo) < len(due):
        print(f"Kural: {len(due) - len(todo)} üniversite ilanı sırasını bekliyor (günlük pay ya da kredi)")
    if dry or not todo:
        return [l["id"] for l in todo]
    month = okuyucu.month()
    if s["spent"].get(month, 0.0) >= limit():
        print(f"Kural: bu ayın sınırı doldu ({s['spent'][month]:.2f} $ / {limit()} $)")
        return []
    o = okuyucu.opener()
    o.open(okuyucu.BASE, timeout=60).read()  # oturum çerezi
    requests, prints = [], {}
    for l in todo[:PER_RUN]:
        rec = stripped(okuyucu.stored(l["id"]))
        time.sleep(PAUSE)
        try:
            content = kural.documents(o, l, metas.get(l["id"]) or {})
            if sum(len(str(c.get("source", {}).get("data", ""))) for c in content) * 3 // 4 > BYTES:
                raise ValueError("belgeler çok büyük")
        except Exception as e:  # noqa: BLE001 - bir ilanın hatası ötekileri durdurmaz
            key = f"{l['id']}:{kural.fingerprint(rec)}"
            s["attempts"][key] = s["attempts"].get(key, 0) + ATTEMPTS / (1 if isinstance(e, ValueError) else DOWNLOADS)
            print(f"Kural: belge alınamadı: {l['institution']} - {okuyucu.clean(str(e))[:120]}")
            continue
        requests.append({"custom_id": l["id"], "params": kural.request_params(rec, content)})
        prints[l["id"]] = kural.fingerprint(rec)
    if requests:
        def sent(p: dict) -> None:
            s["pending"].append({**p, "imza": {lid: prints[lid] for lid in p["ids"]}})
            save_state(s)   # gönderilen iş hemen yazılır: kaydedilmezse sonraki çalıştırma aynı ilanlara yeniden para öder
            print(f"Kural: {len(p['ids'])} ilan gönderildi" + (f" (yedek sıra: {p['model']})" if p["model"] != QUEUES[0] else ""))

        sira.send(client, s, QUEUES, requests, lambda params, m: {**params, "model": m}, sent, lambda lid: f"{lid}:{prints[lid]}")
    return list(prints)


def collect(client, s: dict) -> int:
    got = 0
    for p in list(s["pending"]):
        if client.messages.batches.retrieve(p["batch"]).processing_status != "ended":
            continue
        any_answer = False
        for r in client.messages.batches.results(p["batch"]):
            lid = r.custom_id
            any_answer |= r.result.type == "succeeded"
            if lid in p.setdefault("toplanan", []):
                continue
            p["toplanan"].append(lid)
            if r.result.type in sira.UNSENT:
                sira.returned(s, p, lid, QUEUES, r.result.type)
                print(f"Kural: modele gitmeden döndü ({r.result.type}), yeniden gönderilecek: {lid}")
                save_state(s)
                continue
            key, why, paid = f"{lid}:{p['imza'].get(lid)}", r.result.type, 0.0
            if r.result.type == "succeeded":
                msg = r.result.message
                paid = cost(msg.model, msg.usage)
                s["spent"][okuyucu.month()] = round(s["spent"].get(okuyucu.month(), 0.0) + paid, 4)
                why = "" if msg.stop_reason == "end_turn" else msg.stop_reason
                try:
                    raw = None if why else json.loads(okuyucu.text_of(msg))
                    if raw is not None and not (isinstance(raw.get("sartlar"), list) and isinstance(raw.get("kadrolar"), list)):
                        raise ValueError("şemaya uymayan yanıt")
                except (ValueError, AttributeError) as e:
                    why = f"yanıt bozuk: {e}"
            if why:
                kind = okuyucu.result_error(r)[0]
                if r.result.type != "succeeded" and kind in okuyucu.TRANSIENT or not sira.unable(s, p, lid, QUEUES, key, kind):
                    s["attempts"][key] = s["attempts"].get(key, 0) + (1 if r.result.type == "succeeded" else 0)
                print(f"Kural: okunamadı ({why}): {lid}")
            else:
                sira.forget(s, lid, key)
                if not sira.superseded(p, lid, (answer(lid) or {}).get("okundu")):
                    okuyucu.write_atomic(DIR / f"{lid}.json", json.dumps(
                        {"imza": p["imza"].get(lid), "model": msg.model, "okundu": okuyucu.now_iso(), "maliyet": round(paid, 4), "yanit": raw}, ensure_ascii=False, indent=1))
                    got += 1
            save_state(s)
        if any_answer:
            sira.flows(s, p, QUEUES)
        s["pending"].remove(p)
        save_state(s)
    return got


def bound(rec: dict, a: dict | None, d=None, table: dict = None, fixes: list = (), twin: tuple = None) -> tuple:
    """(okumanın olması gereken hali, uyarılar). Yanıt yoksa ya da başka bir kadro listesi içinse kuralsız hali.
    fixes: ilanın düzeltmeleri, [(kimlik, kuralsız okuma, yanıt, satırlar)] (duzeltme.pairs).
    twin: aynı belgeyle açılmış ikizi varsa (ikizleri, kendi satırları) (ikiz.pairs).
    Elle yazılmış okuma ("korunsun") yalnız elle yazılmış yanıtla ("elle") kural alır."""
    bare = stripped(rec)
    if not kural.KURAL:
        return bare, []
    if not a or rec.get("korunsun") and not a.get("elle") or a.get("imza") != kural.fingerprint(bare):
        return (ikiz.split(bare, None, *twin)[0] if twin else bare), []
    said, apart = a["yanit"], []
    for lid, fix, b, hit in fixes:
        if b and b.get("imza") == kural.fingerprint(fix):
            try:
                bare, said = duzeltme.merged(bare, said, lid, fix, b["yanit"], hit)
            except (ValueError, KeyError, TypeError, IndexError) as e:      # düzeltme bağlanamasa da ilan kendi kurallarını alır
                apart.append(f"düzeltme ilanı {lid[:8]} bağlanmadı: {e}"[:200])
    if twin:
        bare, said = ikiz.split(bare, said, *twin)
    clean, w1 = kural.check(said, len(posts(bare)))
    new, w2 = kural.compiled(bare, clean, d, table)
    new = kural.typed_names(new)
    box = new["akademik"] if (new.get("akademik") or {}).get("rows") else new["result"]
    # Hiçbir kadroya kural bağlanmadıysa okuma olduğu gibi kalır.
    return (new if box["kurallar"]["sartlar"] else bare), apart + w1 + w2


def bind(d=None, table: dict = None, dry: bool = False, tested: dict = None, untested: list = None) -> tuple:
    """Bütün okumalar: (değişenlerin kimlikleri, {kimlik: uyarılar}). Değişen okuma yeni read_at alır; telefon onu öyle indirir.
    tested: sınamanın kararları (sinama.load); içeriği henüz denenmemiş okumalar untested'a eklenir."""
    changed, told, recs = [], {}, {}
    for f in sorted(okuyucu.RESULTS.glob("*.json")) if okuyucu.RESULTS.exists() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(rec, dict) and isinstance(rec.get("result"), dict):
                recs[f] = rec, stripped(rec)
        except Exception as e:  # noqa: BLE001 - bir okumanın hatası ötekileri durdurmaz, o okuma olduğu gibi kalır
            told[f.stem] = [f"derlenemedi: {type(e).__name__}: {e}"[:200]]
    bare = {f.stem: b for f, (_, b) in recs.items()}
    try:
        fixes = duzeltme.pairs(bare)
    except Exception as e:  # noqa: BLE001 - düzeltmeler bağlanamasa da ilanlar kendi kurallarını alır
        fixes, told["duzeltme"] = {}, [f"{type(e).__name__}: {e}"[:200]]
    try:
        twins = ikiz.pairs(bare)
    except Exception as e:  # noqa: BLE001 - ikizler ayrılamasa da ilanlar kendi kurallarını alır
        twins, told["ikiz"] = {}, [f"{type(e).__name__}: {e}"[:200]]
    for f, (rec, _) in recs.items():
        try:
            new, warn = bound(rec, answer(f.stem), d, table, [(lid, bare[lid], answer(lid), hit) for lid, hit in fixes.get(f.stem, [])], twins.get(f.stem))
            # Kurallarla birlikte tanık da geldi ya da gitti: cümle çevirisi (kalip.py 11-13) aynı yazımda yenilenir, telefon okumayı bir kez indirir.
            new = il.placed(d and sozluk.translate(new, d) or new)      # görev yerinin yanına ili (il.py)
            if tested is not None and rec.get("id") == f.stem:
                new = sinama.settled(new, tested, [] if untested is None else untested)
        except Exception as e:  # noqa: BLE001 - bir okumanın hatası ötekileri durdurmaz, o okuma olduğu gibi kalır
            told[f.stem] = [f"derlenemedi: {type(e).__name__}: {e}"[:200]]
            continue
        if warn:
            told[f.stem] = warn
        # Yalnız akademik okuması olan ilanı telefon ai/akademik.json'daki zamana göre indirir (Repository.academicDue): üstteki read_at
        # tek başına yenilenince kurallar, ilanı önceden indirmiş telefona hiç ulaşmıyordu (2026-12-25, bağımsız inceleme).
        ak = new.get("akademik") or {}
        unseen = bool(new.get("akademik_yalniz") and ak.get("rows")) and (ak.get("read_at") or "") < (rec.get("read_at") or "")
        if new == rec and not unseen or len(changed) >= BIND_PER_RUN:
            continue
        changed.append(f.stem)
        if not dry:
            now = okuyucu.now_iso()
            new["okuyucu_read_at"] = rec.get("okuyucu_read_at") or rec.get("read_at")
            new["read_at"] = now
            if ak.get("rows"):
                ak["read_at"] = now
            okuyucu.write_atomic(f, json.dumps(new, ensure_ascii=False, indent=1))
    return changed, told


def unruled(listings: list, s: dict, tested: dict, told: dict, moving: bool = False) -> str:
    """Portaldaki açık ilanlardan okuması üç saati geçtiği halde bir kadrosu bile kuralsız duranlar, nedeniyle; yoksa boş. Telefon o kadroyu
    eski yolundan değerlendirir: sonucu yanlış değildir ama kimsenin haberi olmadan sürmesin. Elle yazılmış okumalar sayılmaz.
    moving: bu çalıştırmada paket gönderildi; kalanlar yalnızca sırasını bekliyor (PER_RUN)."""
    out, now = [], dt.datetime.now(dt.timezone.utc)
    sent = {lid for p in s["pending"] if sira.minutes(p.get("sent")) < 180 for lid in p["ids"]}     # kuralları yeni istendi
    for l in listings:
        rec = okuyucu.stored(l["id"])
        if not rec or not isinstance(rec.get("result"), dict) or rec.get("korunsun"):
            continue
        rows = [p for p in posts(rec) if isinstance(p, dict)]
        left, why = sum(not p.get("kural") for p in rows), why_not(rec, l["id"], s)
        try:
            age = (now - dt.datetime.fromisoformat((rec.get("okuyucu_read_at") or rec["read_at"]).replace("Z", "+00:00"))).total_seconds() / 3600
        except (KeyError, TypeError, ValueError):
            age = 99
        if not left or age < 3 or l["id"] in sent or why == "başvurusu bitmiş" or not why and (moving or waits(rec, s)):
            continue
        if ((tested.get("ilanlar") or {}).get(l["id"]) or {}).get("kuralsiz"):
            why = "örnek kişilerle denemede bulgu çıktı"
        elif why == "kuralları var":
            why = next((w[:160] for w in told.get(l["id"]) or [] if "kuralsız" in w or "yazılmayan" in w or "derlenemedi" in w), "kurallar bağlanmadı")
        out.append(f"{l['institution']} ({l['id'][:8]}): {left}/{len(rows)} kadro, {why or 'gönderilemedi'}")
    return "; ".join(sorted(out))[:900]


def step(client, listings: list, metas: dict) -> bool:
    """Okuyucunun her çalıştırmasındaki iş; okuma dosyası değiştiyse True (ai/liste.json yeniden yazılmalı). Hata yükseltmez."""
    if not kural.KURAL:
        return False
    try:
        s, sent = load_state(), []
        try:
            collect(client, s)
            sira.unblock(client, s, QUEUES, LATE, lambda: collect(client, s), lambda: save_state(s), lambda p: affordable(p, s))
            sent, until = submit(client, listings, metas, s), time.time() + WAIT
            while sent and any(p["ids"] for p in s["pending"]) and time.time() < until:
                time.sleep(POLL)
                collect(client, s)
        except Exception as e:  # noqa: BLE001 - Claude'a ulaşılamasa da eldeki yanıtlar bağlanır
            print(f"Kural: Claude'a ulaşılamadı: {okuyucu.KEY.sub('[ANAHTAR]', f'{type(e).__name__}: {e}')[:200]}")
        save_state(s)
        d, why = sozluk.load()
        if d is None:
            raise ValueError(why)
        tested, untested = sinama.load(DIR), []
        try:
            il.find(listings)
        except Exception as e:  # noqa: BLE001 - ili bulunamayan okuma olduğu gibi yayımlanır
            print(f"Görev ili kuralı çalışmadı: {type(e).__name__}: {e}"[:200])
        changed, told = bind(d, sozluk.twins(), tested=tested, untested=untested)
        if sinama.step(DIR, untested, tested, d):        # yayından önce örnek kişilerle: bulgusu olan kadro kuralsız gider
            changed += bind(d, sozluk.twins(), tested=tested)[0]
        okuyucu.write_atomic(DIR / "uyarilar.json", json.dumps(told, ensure_ascii=False, indent=1, sort_keys=True))
        okuyucu.note_health("sinama", sinama.trouble(tested))
        okuyucu.note_health("kural", unruled(listings, s, tested, told, bool(sent)))      # GitHub yeni çıkan ilanı bir kez e-postayla bildirir (okuma-saglik.py)
        if changed:
            print(f"Kural: {len(changed)} okumanın kuralları yazıldı, {len(told)} okumada uyarı var")
        return bool(changed)
    except Exception as e:  # noqa: BLE001 - kural işi ilk okumayı ve yüklemeyi durdurmaz
        print(f"Kural işi yarıda kaldı: {okuyucu.KEY.sub('[ANAHTAR]', f'{type(e).__name__}: {e}')[:200]}")
        return False


def main() -> None:
    argparse.ArgumentParser(description="Hangi ilanın kurala ihtiyacı olduğunu yazar; istek göndermez, dosya yazmaz.").parse_args()
    s, say = load_state(), {}
    for f in sorted(okuyucu.RESULTS.glob("*.json")):
        rec = okuyucu.stored(f.stem)
        why = why_not(rec, f.stem, s) or ("günlük payını bekliyor" if waits(rec, s) else "gönderilecek")
        say.setdefault(why, []).append(f.stem[:8])
    for k, v in sorted(say.items(), key=lambda x: -len(x[1])):
        print(f"{len(v):4d} {k}")


if __name__ == "__main__":
    main()
