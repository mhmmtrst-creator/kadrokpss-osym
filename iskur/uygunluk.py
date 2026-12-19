# -*- coding: utf-8 -*-
"""İŞKUR ilanlarının uygunluk okuması (2026-12-19): UYGUNLUK anahtarıyla açılır/kapanır (kapatmak için False + gönder).

Kural: Mac okur, telefon hesaplar. Her İŞKUR ilanı memur ilanlarının okuma biçimine (ai/ilan/<id>.json ile aynı şema, tek kadro)
çevrilir; telefon aynı motorla uygunluğu hesaplar. Yeni anahtarlar yalnızca ai/iskur/liste.json'a eklenir (v değişmez; mağazadaki
sürümler bu dosyayı okumaz):
  ilan başına   kind     "GENERAL" | "DISABLED" | "EX_CONVICT" | "TMY" (e-Şube'nin İlan Türü süzgeci; yoksa bilinmiyor)
                reading  en üstteki "readings" içindeki anahtar
                kodlu, kod   ilanın kendi kodları (kod dili): başvuru kapsamından ikamet
  en üstte      readings {anahtar: okuma}
Okuma metninde işveren, il, ilçe ve tarih yoktur: aynı şartlı ilanlar (ör. 81 ilin temizlik görevlisi ilanı) tek okumayı paylaşır.
Hiçbir hata listeyi durdurmaz: okuması yapılamayan ilan okumasız kalır, telefon onu "Tam Uygun" göstermez.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OKUMA = ROOT / "ai" / "iskur" / "okuma"

UYGUNLUK = True         # açıldı 2026-12-19 (kullanıcı: "Evet, aç"). False: liste eskisi gibi yazılır, ek istek ve okuma harcaması olmaz
MAX_READS = 12          # bir çalıştırmada en çok bu kadar yeni okuma
READ_SECONDS = 45       # bir okuma için kalması gereken süre
EXTRA = ("kind", "reading", "kodlu", "kod")
KINDS = (("9", "GENERAL"), ("10", "DISABLED"), ("13", "EX_CONVICT"), ("15", "TMY"))
KIND_FIELD = "ctl04$ctlKisiselDurum"
INSTITUTION = "İŞKUR kamu işçi alımı"
METHOD = {"KPSS": "KPSS puan sıralaması", "LOTTERY": "noter kurası (KPSS puanı aranmaz)", "EXAM": "kurum sınavı"}
LEVEL = {"İlköğretim": 0, "Ortaöğretim (Lise ve Dengi)": 1, "Önlisans": 2, "Ön Lisans": 2, "Lisans": 3}
NAME = {1: "ortaöğretim (lise ve dengi)", 2: "ön lisans", 3: "lisans"}

ASK = (" Bu belge bir İŞKUR kamu işçi ilanının özetidir: tek kadro satırı çıkar (title = meslek, count ve place null). İşveren, il, ilçe"
       " ve başvuru tarihleri belgede yoktur, yazma. 'En çok öğrenim' verilmişse education yalnızca o aralıktaki düzeylerdir; ilköğretim"
       " düzeyi şemada yoktur: aralık ilköğretimle bitiyorsa education boş kalır ve bunu other_conditions'a cümle olarak yaz."
       " Belgede öğrenim hiç verilmemişse ve meslek adı yasa gereği belli bir lisans programını gerektiren bir unvansa (mühendis,"
       " mimar, avukat, hekim, eczacı, veteriner hekim gibi) education ['LISANS'] ve departments o unvanın lisans programıdır"
       " (Makine Mühendisi → Makine Mühendisliği, Avukat → Hukuk); emin değilsen ikisini de boş bırak.")


def document(j: dict) -> str:
    """Okuyucuya verilen metin. İşveren, il, ilçe, kişi sayısı ve tarih yok: anahtar yalnızca şartlara bağlıdır."""
    lines = ["İŞKUR e-Şube kamu işçi ilanı (tek meslek, tek kadro satırı).", f"Meslek: {j.get('occupation') or ''}"]
    m = METHOD.get(j.get("method") or "", "")
    if m:
        lines.append(f"Seçim yöntemi: {m}")
    if j.get("scoreType"):
        lines.append(f"KPSS puan türü: {j['scoreType']}")
    if j.get("minEducation") or j.get("maxEducation"):
        lines.append(f"En az öğrenim: {j.get('minEducation') or 'belirtilmemiş'}; en çok öğrenim: {j.get('maxEducation') or 'belirtilmemiş'}")
    months = j.get("experienceMonths")
    if isinstance(months, int) and not isinstance(months, bool) and months > 0:  # e-Şube'nin "meslekte deneyim süresi" alanı
        y, m = divmod(months, 12)
        lines.append("Meslekte deneyim: en az " + " ".join(s for s in (f"{y} yıl" if y else "", f"{m} ay" if m else "") if s))
    groups: dict = {}  # e-Şube'nin "öğrenim / bölüm" tablosu (Mac'e özel alan): düzeye göre, sayfadaki sırayla
    for p in j.get("programs") or []:
        if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"].strip():
            names = groups.setdefault((p.get("level") or "").strip() if isinstance(p.get("level"), str) else "", [])
            name = " ".join(w if w not in ("Ve", "İle") else w.replace("İ", "i").lower()  # "ELEKTRİK-ELEKTRONİK" → "Elektrik-Elektronik"
                            for w in ("-".join(tr_title(x) for x in w.split("-")) for w in p["name"].split()))
            if name not in names:
                names.append(name)
    if groups:
        lines.append("Aranan öğrenim ve bölümler (e-Şube alanı): " + " / ".join(
            (f"{lv}: " if lv else "Düzey belirtilmemiş: ") + "; ".join(ns) for lv, ns in groups.items()))
    lines +=["İlanın özel şartları:", " ".join((j.get("specialTerms") or "").split())]
    return "\n".join(lines)


def key(doc: str) -> str:
    return hashlib.sha1(doc.encode("utf-8")).hexdigest()[:20]


def tr_title(s: str) -> str:
    """'KIRKLARELİ' → 'Kırklareli', 'İSTANBUL' → 'İstanbul' (Türkçe büyük/küçük harf)."""
    def word(w: str) -> str:
        low = w.replace("I", "ı").replace("İ", "i").lower()
        return ("İ" if low[:1] == "i" else low[:1].upper()) + low[1:]
    return " ".join(word(w) for w in (s or "").split())


def residence(j: dict):
    """Başvuru kapsamından ikamet kodu: (kodlu, kod) ya da (None, None) (ülke geneli ya da kapsam bilinmiyor)."""
    scope, il = (j.get("scope") or "").strip(), tr_title(j.get("il") or "")
    if not il or not scope.startswith(("İl ", "İlçe ")):
        return None, None
    ilce = tr_title(j.get("ilce") or "") if scope.startswith("İlçe ") else ""
    if scope.startswith("İlçe ") and not ilce:
        return None, None
    return ["ikamet"], [{"tur": "ikamet", "iller": [il], "ilce": ilce, "metin": f"{scope}: {il}" + (f" / {ilce}" if ilce else "")}]


def with_limit(rec: dict, j: dict) -> dict:
    """e-Şube'nin 'en çok öğrenim' alanı metinde cümle olarak geçmiyorsa cümlesi eklenir (üst öğrenim mezunu başvuramaz)."""
    hi = LEVEL.get(j.get("maxEducation") or "")
    posts = (rec.get("result") or {}).get("positions") or []
    if hi not in NAME or len(posts) != 1:
        return rec
    said = any("en fazla" in s.lower() or "en çok" in s.lower() for s in posts[0].get("other_conditions") or [] if isinstance(s, str))
    if not said:
        posts[0]["other_conditions"] = [f"En fazla {NAME[hi]} mezunu olmak; daha üst öğrenim mezunları başvuramaz."] + \
            list(posts[0].get("other_conditions") or [])
    return rec


KPSS_OF = {"ORTAOGRETIM": "P94", "ONLISANS": "P93", "LISANS": "P3"}


def with_kpss(rec: dict, j: dict) -> dict:
    """KPSS sıralamasıyla alımda e-Şube puan türünü yazmıyorsa: işçi alım yönetmeliği gereği ortaöğretim P94, ön lisans P93,
    lisans P3. Öğrenim düzeyi okunamadıysa dokunulmaz (telefon 'kontrol edin' der). Saklanan okuma değişmez: kopyası döner."""
    posts = (rec.get("result") or {}).get("positions") or []
    if j.get("method") != "KPSS" or len(posts) != 1 or posts[0].get("kpss_types"):
        return rec
    types = [KPSS_OF[e] for e in posts[0].get("education") or [] if e in KPSS_OF]
    if not types or len(types) != len(posts[0].get("education") or []):
        return rec
    rec = json.loads(json.dumps(rec))
    rec["result"]["positions"][0]["kpss_types"] = types
    return rec


def _tools():
    yz = str(ROOT / "yapay_zeka")
    if yz not in sys.path:
        sys.path.insert(0, yz)
    import kapi, kod, okuyucu, sozluk  # noqa: E401
    return kapi, kod, okuyucu, sozluk


class Budget(Exception):
    pass


class Reader:
    """Okuyucunun kendi talimatı, şeması ve modeliyle tek ilan okur; harcama okuyucunun aylık hesabına yazılır."""

    def __init__(self):
        _, _, self.o, _ = _tools()
        self.client = None

    def __call__(self, j: dict) -> dict:
        o = self.o
        state = o.load_state()
        if state["spent"].get(o.month(), 0.0) >= o.MONTHLY_LIMIT_USD:
            raise Budget("bu ayın harcama sınırı doldu")
        if self.client is None:
            import anthropic
            m = o.KEY.search((Path.home() / ".kadrokpss" / "anthropic_api_key.txt").read_text(encoding="utf-8", errors="replace"))
            if not m:
                raise IOError("anahtar okunamadı")
            self.client = anthropic.Anthropic(api_key=m.group(0), max_retries=2, timeout=120.0)
        doc = document(j)
        p = o.request_params(doc, INSTITUTION, j.get("occupation") or "")
        p["max_tokens"] = 8000
        p["messages"][0]["content"][-1]["text"] += ASK
        msg = self.client.messages.create(**p)
        state = o.load_state()
        state["spent"][o.month()] = round(state["spent"].get(o.month(), 0.0) + o.cost_of(msg.usage) / o.BATCH_DISCOUNT, 4)
        o.save_state(state)
        result = o.restore_nulls(json.loads(next(x.text for x in msg.content if x.type == "text")))
        return {"schema": o.SCHEMA_VERSION, "id": key(doc), "institution": INSTITUTION, "title": j.get("occupation") or "", "range": "",
                "read_at": o.now_iso(), "model": o.MODEL, "result": result, "reading": o.READING_VERSION}


def finish(rec: dict, j: dict, today: dt.date, gate=None) -> dict | None:
    """Ham okumadan yayımlanacak okuma: tek kadro değilse None. Sözlük + kalıp + kod çevirisi (İŞKUR okumalarını yalnızca kodları
    bilen sürümler okur: kodlar hep yazılır); kapının gördüğü eksik 'kontrol' koduna dönüşür (kimse Tam Uygun olmaz)."""
    kapi, kod, _, sozluk = _tools()
    posts = (rec.get("result") or {}).get("positions")
    if not isinstance(posts, list) or len(posts) != 1 or (rec.get("result") or {}).get("academic"):
        return None
    rec = with_limit(json.loads(json.dumps(rec)), j)
    d, _why = sozluk.load()
    if d is not None:
        was, kod.KOD = kod.KOD, True
        try:
            rec = sozluk.translate(rec, d, now=rec.get("read_at"), day=today.isoformat()) or rec
        finally:
            kod.KOD = was
    flags = (gate or kapi.judge)([rec], today)
    seen = (flags or {}).get(rec["id"]) or []
    if seen:
        p = rec["result"]["positions"][0]
        texts = [s for f in seen for s in (f.get("sartlar") or []) if isinstance(s, str)]
        p["kod"] = list(p.get("kod") or []) + [{"tur": "kontrol", "metin": (texts[0] if texts else "İlanın özel şartları")[:300]}]
    return rec


def kinds(site, left, ids) -> dict:
    """{ilan no: tür}: e-Şube'nin İlan Türü süzgeciyle üç küçük arama (engelli, eski hükümlü, TMY). Üçü de sonuna kadar
    okunduysa hiçbirinde çıkmayan ilan geneldir; biri yarıda kaldıysa çıkmayanlar türsüz kalır (telefon Tam Uygun göstermez)."""
    import oku
    found: dict = {}
    twice = set()
    whole = True
    for value, kind in KINDS:
        if kind == "GENERAL":
            continue
        if left() < 30:
            whole = False
            break
        read = oku.kamu_pages(site.search_kamu({KIND_FIELD: value}), site.next_page, left)
        whole = whole and bool(read.get("complete"))
        for j in read.get("jobs") or []:
            if found.get(j["id"], kind) != kind:
                twice.add(j["id"])
            found[j["id"]] = kind
    out = {i: k for i, k in found.items() if i not in twice}
    if whole:
        out.update({i: "GENERAL" for i in ids if i not in found})
    return out


def stored(k: str, store: Path) -> dict | None:
    try:
        v = json.loads((store / f"{k}.json").read_text(encoding="utf-8"))
        return v if isinstance(v, dict) and v.get("id") == k else None
    except (OSError, ValueError):
        return None


def apply(doc: dict, prev: dict | None, *, full: bool, site=None, left=lambda: 1e9, today: dt.date | None = None, reader=None,
          gate=None, store: Path | None = None, log=print) -> dict:
    """doc'un ilanlarına tür, okuma ve kod yazar; doc["readings"] kullanılan okumalardır. Sonuç: {"okunan", "bekleyen", "tur"}."""
    today = today or dt.date.today()
    store = store or OKUMA
    old = {j["id"]: j for j in (prev or {}).get("jobs") or []}
    kind_of = None
    unknown = any(not (old.get(j["id"]) or {}).get("kind") for j in doc["jobs"])  # ilk açılış ya da yarıda kalmış tür araması
    if (full or unknown) and site is not None:
        try:
            kind_of = kinds(site, left, [j["id"] for j in doc["jobs"]])
        except Exception as e:  # noqa: BLE001 - tür okunamadıysa eldeki kalır
            log(f"uygunluk: ilan türleri okunamadı ({type(e).__name__})")
    made = waiting = 0
    readings: dict = {}
    for j in sorted(doc["jobs"], key=lambda x: (x.get("deadline") or "9999", x["id"])):
        j["kind"] = (kind_of or {}).get(j["id"]) or (None if full and kind_of is not None else (old.get(j["id"]) or {}).get("kind"))
        j["kodlu"], j["kod"] = residence(j)
        j["reading"] = None
        if not j.get("detailLoaded"):
            continue
        k = key(document(j))
        rec = stored(k, store)
        if rec is None:
            if made >= MAX_READS or left() < READ_SECONDS:
                waiting += 1
                continue
            try:
                reader = reader or Reader()
                raw = reader(j)
                rec = finish(raw, j, today, gate) or {"id": k, "okunamadi": True, "read_at": raw.get("read_at")}
            except Budget as e:
                log(f"uygunluk: {e}")
                made = MAX_READS
                waiting += 1
                continue
            except Exception as e:  # noqa: BLE001 - okunamayan ilan bir sonraki çalıştırmada yeniden denenir
                log(f"uygunluk: {j['id']} okunamadı ({type(e).__name__})")
                made += 1
                waiting += 1
                continue
            rec["id"] = k
            store.mkdir(parents=True, exist_ok=True)
            (store / f"{k}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            made += 1
        if rec.get("okunamadi"):
            continue
        readings[k] = with_kpss(rec, j)
        j["reading"] = k
    doc["readings"] = readings
    return {"okunan": made, "bekleyen": waiting, "tur": sum(1 for j in doc["jobs"] if j.get("kind"))}


def strip(doc: dict) -> None:
    """Kapalıyken: ilanlarda ek anahtar kalmaz."""
    for j in doc["jobs"]:
        for k in EXTRA:
            j[k] = None
    doc.pop("readings", None)
