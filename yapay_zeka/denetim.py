#!/usr/bin/env python3
"""
Mac okumalarının otomatik denetimi (2026-12-01). yapay_zeka.sh içinde okuyucu.py'den hemen sonra çalışır.

Neden: okuma hataları ancak kullanıcı fark edince bulunuyordu (HSK 8 memur: "sayılan bölümler VEYA sertifikalı her lise
mezunu" yolu yalnızca bir cümlede kalmış, sertifikalı adaylar reddedilmişti; Kültür ve Turizm: KPSS yılı tek yıl yazılmıştı).

Her (ilan, read_at) EN ÇOK BİR KEZ denetlenir (ai/denetim_durum.json):
  1. Kural denetimi (Claude yok): toplam ≠ satırların toplamı; ikiz satırı olmayan ikinci yol cümlesi ("mezun olmayanlar",
     "bölüm şartını taşımayanlar", "veya en az … sertifika"); yalnızca notlarda kalan birkaç KPSS yılı; belirsiz bölüm
     ("ilgili bölüm": yalnızca uyarı, düzeltme yapılmaz).
  2. Motor denetimi: uygulamanın kendi motoru (kmp core, denetim.jar) her satıra uyan bir aday kurar; aday reddediliyorsa
     okuma kendi içinde çelişiyordur.
  3. Düzeltme (Claude'un TEK kullanımı): 1 ya da 2'de işaretlenen ilan için PDF, eldeki okuma ve işaretlerle tek bir
     doğrudan çağrı. Yeni okuma ancak 1 ve 2'den geçer ve eskisinden eksik değilse (okuyucu.worse) yazılır.

HARCAMA KORUMALARI (kullanıcı 2026-12-01: "sürekli tekrara düşüp 100 doları bitirme"). Hepsi zorunludur:
  - bir (ilan, read_at) için en çok 1 düzeltme çağrısı; çağrıdan ÖNCE duruma yazılır (yarıda kesilse de hak kullanılmıştır);
  - düzeltilmiş okuma ("denetlendi") denetlenir ama bir daha asla düzeltilmez; bir ilan toplamda en çok
    MAX_CORRECTIONS_PER_ID kez düzeltilir;
  - bir çalıştırmada en çok MAX_CORRECTIONS_PER_RUN çağrı;
  - denetimin kendi aylık sınırı AUDIT_MONTHLY_LIMIT_USD; harcaması ayrıca okuyucunun aylık toplamına da eklenir;
  - okuyucunun MONTHLY_LIMIT_USD sınırı dolduysa hiç çağrı yapılmaz;
  - bir çağrının en kötü maliyeti (RESERVE_USD) sınıra sığmıyorsa çağrı yapılmaz: sınır aşılmaz;
  - API hatası hakkı kullanılmış sayar ve o çalıştırmada başka çağrı yapılmaz.
  Bir koruma düzeltmeyi durdurduğunda ilan "çözülemedi" listesine girer ve HİÇBİR ŞEY onu yeniden denemez.

Çıktı: ai/denetim.json {schema, checked_at, unresolved: [{id, institution, title, flags, first_seen, why}]}. Dosya yalnızca
liste değişince yazılır; GitHub'daki iş (osym.yml son adım) listeye YENİ giren ilan için bir kez hata verir, GitHub da
kullanıcıya e-posta atar. Başvuru süresi biten ya da sonraki okuması temiz çıkan ilan listeden düşer.

Elle bakılıp doğru bulunan bir okuma dosyasına "denetim_tamam": true yazılırsa o okuma temiz sayılır.

Kuru çalıştırma (Claude'a, portala gitmez; hiçbir dosya yazmaz):
  ~/.kadrokpss/venv/bin/python -I yapay_zeka/denetim.py --kuru          (durumda denetlenmemiş okumalar)
  ~/.kadrokpss/venv/bin/python -I yapay_zeka/denetim.py --kuru --hepsi  (durumu yok sayar, bütün okumalar)
"""
import argparse
import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I betiğin klasörünü yola eklemez
import okuyucu  # noqa: E402

AUDIT_MONTHLY_LIMIT_USD = 10.0   # denetimin bir ayda harcayabileceği en çok tutar (okuyucunun 100 $'ından ayrı sayılır, ona da eklenir)
MAX_CORRECTIONS_PER_RUN = 3      # bir çalıştırmada en çok düzeltme çağrısı
MAX_CORRECTIONS_PER_ID = 2       # bir ilan (bütün okumaları boyunca) en çok bu kadar düzeltilir
# Tek bir çağrının en kötü maliyeti: 128 bin token yanıt (1,28 $) + 100 sayfalık PDF ve ekleri (~0,6 $) + pay. Sınıra bu
# kadar yer kalmadıysa çağrı yapılmaz; böylece sınırlar çağrıdan sonra da aşılmış olmaz.
RESERVE_USD = 2.5
STATE_SCHEMA = 1

ERROR, WARNING = "hata", "uyari"

# Sonuç adları (denetim_durum.json "sonuc").
CLEAN, WARNED, FIXED, UNRESOLVED, CLOSED, SKIPPED = "temiz", "uyari", "duzeltildi", "cozulemedi", "kapali", "atlandi"


def state_path() -> Path:
    return okuyucu.OUT / "denetim_durum.json"


def report_path() -> Path:
    return okuyucu.OUT / "denetim.json"


# ---------------------------------------------------------------- metin yardımcıları

def tr_lower(s: str) -> str:
    """Türkçe küçük harf: "İLGİLİ" → "ilgili", "IŞIK" → "ışık" (Python'un lower()'ı İ'yi "i̇" yapar)."""
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


def tr_upper(s: str) -> str:
    return (s or "").replace("i", "İ").replace("ı", "I").upper()


MONTHS = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8, "eylül": 9,
          "ekim": 10, "kasım": 11, "aralık": 12}


def end_day(rec: dict):
    """Başvurunun son günü. Önce portalın tarih aralığı ("14 Aralık - 18 Aralık": ilanın kimliği de ondan), yoksa
    okumanın apply_end'i. Portal yıl yazmaz: okuma tarihinden en çok iki ay geride kalan gün bir sonraki yıla aittir."""
    m = re.findall(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)", rec.get("range") or "")
    if m:
        day, month = int(m[-1][0]), MONTHS.get(tr_lower(m[-1][1]))
        if month:
            try:
                read = dt.date.fromisoformat((rec.get("read_at") or "")[:10])
            except ValueError:
                read = dt.date.today()
            for year in (read.year, read.year + 1):
                try:
                    d = dt.date(year, month, day)
                except ValueError:
                    continue
                if d >= read - dt.timedelta(days=62):
                    return d
    try:
        return dt.date.fromisoformat(((rec.get("result") or {}).get("apply_end") or "")[:10])
    except ValueError:
        return None


def ended(rec: dict, today: dt.date, on_portal) -> bool:
    """Başvuru süresi bitmiş ya da portaldan kalkmış ilan: denetlenmez, düzeltilmez, listede tutulmaz."""
    if on_portal is not None and rec.get("id") not in on_portal:
        return True
    d = end_day(rec)
    return d is not None and d < today


# ---------------------------------------------------------------- 1. kural denetimi

# İkinci bir başvuru yolu anlatan cümleler (HSK 8 memur, 2026-12-01). Türkçe küçük harfe çevrilmiş metinde aranır.
ROUTE = re.compile(
    r"mezun olmayanlar"
    r"|(?:bölüm|program|alan|öğrenim)\w*\s+şartını\s+taşımayanlar"
    r"|(?:veya|ya da)\s+en az\b.{0,160}?(?:sertifika|kurs bitirme)"
)
# Denklik ikinci bir yol sayılmaz: "listedeki bölümlerden mezun olmayanlar için YÖK'ten eşdeğerlik belgesi" her ilanda
# geçebilen bir kalıptır, uygulama bunu zaten "Bölüm listede yok (denklik)" uyarısıyla karşılar (Kaymakam adayı 2026-12-01).
EQUIVALENCE = re.compile(r"denkli|eşdeğer")
TWIN = re.compile(r"SERTİFİKA İLE|BELGE İLE")
VAGUE = re.compile(r"\bilgili\s+(?:bölüm|fakülte|alan|program|lisans|ön\s*lisans|dal)")
YEAR = re.compile(r"20[1-4]\d")


def flag(code: str, level: str, text: str) -> dict:
    return {"code": code, "level": level, "text": text}


def kpss_years(sentences) -> set:
    """Aynı cümlede birlikte kabul edilen KPSS yılları (uygulamanın AiReading.severalKpssYears'ı gibi)."""
    out = set()
    for s in sentences:
        low = tr_lower(s)
        if "kpss" not in low and "kamu personel" not in low:
            continue
        ys = {int(y) for y in YEAR.findall(low) if 2015 <= int(y) <= 2040}
        if len(ys) >= 2:
            out |= ys
    return out


def rule_flags(rec: dict) -> list:
    """Claude'suz, ucuz denetim. "hata" düzeltme ister; "uyari" yalnızca yazılır."""
    r = rec.get("result") or {}
    posts = [p for p in (r.get("positions") or []) if isinstance(p, dict)]
    out = []
    if not posts or r.get("academic"):
        return out
    # a) Açıklanan toplam satırların toplamını tutmuyor. Sayısı boş satırlar kontenjanı başka satırla paylaşır (2c, 2d).
    declared = r.get("declared_total")
    _, total = okuyucu.posts_and_total(r)
    if declared and total != declared:
        out.append(flag("toplam", ERROR, f"İlan {declared} kişilik alım bildiriyor, okunan satırların toplamı {total}."))
    # b) İkinci yol cümlesi var, ikiz satır yok.
    for p in posts:
        title = tr_upper(p.get("title") or "")
        if TWIN.search(title):
            continue
        stem = re.split(r"[(,]", title)[0].strip()[:24]
        twin = any(q is not p and TWIN.search(tr_upper(q.get("title") or "")) and tr_upper(q.get("title") or "").startswith(stem) for q in posts)
        if twin:
            continue
        for c in p.get("other_conditions") or []:
            if ROUTE.search(tr_lower(c)) and not EQUIVALENCE.search(tr_lower(c)):
                out.append(flag("yol", ERROR, f"\"{p.get('title')}\" kadrosunda ikinci bir başvuru yolu yalnızca cümle olarak duruyor, kendi satırı yok: \"{c[:220]}\""))
                break
    # c) Birkaç KPSS yılı kabul ediliyor ama kpss_year tek yıl. Şartların içindeyse uygulama iki yılı da kabul eder
    #    (Kültür ve Turizm düzeltmesi); yalnızca notlarda kalmışsa telefon tek yılı arar (Kamu Denetçiliği, SGK 2026-11).
    stated = kpss_years((r.get("general_conditions") or []) + [c for p in posts for c in (p.get("other_conditions") or [])])
    noted = kpss_years([r.get("notes") or ""])
    if r.get("kpss_year") and noted and not stated:
        ys = " ve ".join(str(y) for y in sorted(noted))
        out.append(flag("yil", ERROR, f"Notlara göre {ys} KPSS'si kabul ediliyor, ama okumada yalnızca {r.get('kpss_year')} yazıyor ve şartlarda iki yılı birlikte yazan bir cümle yok."))
    # d) Belirsiz bölüm: adı yazılmamış ("Fakültelerin ilgili bölümü"). Yalnızca uyarı: ilan öyle yazıyorsa düzeltilecek bir şey yoktur.
    for p in posts:
        vague = [d for d in (p.get("departments") or []) if VAGUE.search(tr_lower(d))]
        if vague:
            out.append(flag("belirsiz", WARNING, f"\"{p.get('title')}\" kadrosunda bölüm adı belirsiz: \"{vague[0][:120]}\""))
    # Aynı kadro birkaç satırda yazılıysa aynı işaret bir kez.
    return list({x["text"]: x for x in out}.values())


# ---------------------------------------------------------------- 2. motor denetimi

def jar_path():
    """denetim.jar: KADRO_DENETIM_JAR, ~/.kadrokpss/denetim.jar ya da kaynak ağacındaki derleme (kmp/core/build/libs)."""
    for p in (os.environ.get("KADRO_DENETIM_JAR"), Path.home() / ".kadrokpss" / "denetim.jar",
              okuyucu.ROOT.parent.parent / "kmp" / "core" / "build" / "libs" / "denetim.jar"):
        if p and Path(p).is_file():
            return Path(p)
    return None


def run_engine(files: list):
    """{kimlik: motor sonucu}; motor çalıştırılamıyorsa None (o zaman hiçbir şey denetlenmiş sayılmaz)."""
    jar = jar_path()
    java = shutil.which("java") or "/usr/bin/java"
    if not jar or not files:
        return None if not jar else {}
    out = {}
    for i in range(0, len(files), 200):
        try:
            p = subprocess.run([java, "-jar", str(jar)] + [str(f) for f in files[i:i + 200]], capture_output=True, timeout=600)
            if p.returncode != 0:
                print("Motor denetimi çalışmadı:", p.stderr.decode("utf-8", "replace")[:300])
                return None
            for item in json.loads(p.stdout.decode("utf-8")):
                out[Path(item.get("file") or "").stem or item.get("id")] = item
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            print(f"Motor denetimi çalışmadı: {type(e).__name__}: {e}"[:300])
            return None
    return out


def engine_flags(item) -> list:
    """Motorun şüpheli bulduğu satırlar, satır başına bir işaret (en çok 8; gerisi sayılır)."""
    if not item or not item.get("suspicious"):
        return []
    rows = [r for r in item.get("rows") or [] if r.get("flagged")]
    out = []
    for r in rows[:8]:
        why = "; ".join(
            f"{c.get('title')}: {c.get('summary')}" + (f" (ilan: {c.get('required')}, aday: {c.get('yours')})" if c.get("required") else "")
            for c in (r.get("blockers") or []) + (r.get("warnings") or [])
        )
        out.append(flag("motor", ERROR, f"\"{r.get('title')}\" satırına uyan aday ({r.get('candidate')}) uygulamada \"{r.get('tier')}\" çıkıyor: {why}"[:600]))
    if len(rows) > 8:
        out.append(flag("motor", ERROR, f"… ve aynı durumda {len(rows) - 8} satır daha."))
    return out


# ---------------------------------------------------------------- durum

def load_audit_state() -> dict:
    p = state_path()
    s = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    s.setdefault("schema", STATE_SCHEMA)
    for k in ("audited", "attempts", "by_id", "spent"):
        s.setdefault(k, {})
    return s


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True)


def save_audit_state(s: dict) -> None:
    """Yalnızca değişince yazılır: 15 dakikada bir boş yere yükleme olmasın."""
    p, text = state_path(), dump(s)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")


def load_report() -> dict:
    p = report_path()
    try:
        return {u["id"]: u for u in json.loads(p.read_text(encoding="utf-8")).get("unresolved", []) if isinstance(u, dict) and u.get("id")}
    except (OSError, ValueError):
        return {}


def save_report(unresolved: dict) -> bool:
    """ai/denetim.json. Liste değişmediyse dosyaya dokunulmaz (checked_at da değişmez): GitHub'daki iş yalnızca yeni
    girenler için e-posta attırır, aynı dosya yeniden yüklenmez."""
    rows = sorted(unresolved.values(), key=lambda u: (u.get("first_seen", ""), u["id"]))
    p = report_path()
    try:
        old = json.loads(p.read_text(encoding="utf-8")).get("unresolved")
    except (OSError, ValueError):
        old = None
    if old == rows or (old is None and not rows):
        return False
    p.write_text(dump({"schema": 1, "checked_at": okuyucu.now_iso(), "unresolved": rows}), encoding="utf-8")
    return True


# ---------------------------------------------------------------- 3. düzeltme (Claude'un tek kullanımı)

HINTS = {
    "yol": "A post with a second way in must be two entries (rules 2c and 2d): the bölüm route without the certificate, then the same title with \", SERTİFİKA İLE\" (or \", KPSS'SİZ BELGE İLE\"), count null, departments empty, any_department true, and the document as a \"Belge:\" line. Remove the alternative-route sentence from the first entry.",
    "toplam": "Re-count the table: every row and every place of every page; the rows must add up to the total the announcement states, unless the document itself does not add up (then say so in notes).",
    "yil": "The schema holds one kpss_year. When the announcement accepts several years, also write one general_conditions sentence that names all of them (for example \"2025 veya 2026 yılı KPSS'den en az 70 puan almış olmak\").",
    "motor": "For each flagged post check its education levels, KPSS types, score, departments, gender, age and licence fields against the document: a candidate who meets what the row itself says must not be refused by those same fields (for example an ön lisans post must carry P93, not P3; a post must carry its own education level).",
}


def correction_params(pdf: bytes, rec: dict, flags: list, extra: list) -> dict:
    """okuyucu'nun isteği (aynı model, talimat ve şema) + işaretler ve eldeki okuma. Talimatın kendisi değişmez."""
    params = okuyucu.request_params(pdf, rec.get("institution", ""), rec.get("title", ""), extra)
    codes = sorted({f["code"] for f in flags if f["level"] == ERROR})
    text = (
        "An automatic audit found problems in an earlier reading of this announcement. Read the announcement again and return the "
        "corrected FULL reading in the same schema: keep everything that is right, change only what the document supports.\n\n"
        "Problems found (Turkish):\n" + "\n".join(f"- [{f['code']}] {f['text']}" for f in flags) + "\n\n"
        "What each kind of problem asks:\n" + "\n".join(f"- [{c}] {HINTS[c]}" for c in codes if c in HINTS) + "\n\n"
        "If the document really says what the earlier reading says, keep it and explain in notes (in Turkish).\n\n"
        "Earlier reading (JSON):\n" + json.dumps(rec.get("result"), ensure_ascii=False)
    )
    params["messages"][0]["content"].append({"type": "text", "text": text})
    return params


def fetch_documents(rec: dict):
    """İlanın PDF'i ve (okumada kullanıldıysa) bağlantılı belgeleri portaldan. (pdf, ekler) ya da (None, neden)."""
    o = okuyucu.opener()
    try:
        html = o.open(okuyucu.BASE, timeout=60).read().decode("utf-8", "replace")
    except Exception as e:
        return None, f"portal açılamadı ({type(e).__name__})"
    l = next((x for x in okuyucu.parse_timeline(html) if x["id"] == rec.get("id")), None)
    if not l:
        return None, "ilan portalda bulunamadı"
    try:
        pdf = o.open(okuyucu.BASE + l["href"], timeout=120).read()
    except Exception as e:
        return None, f"PDF indirilemedi ({type(e).__name__})"
    if b"%PDF" not in pdf[:1024] or len(pdf) > okuyucu.MAX_PDF_BYTES:
        return None, "PDF değil ya da çok büyük"
    extra = []
    if rec.get("ekler"):
        # okuyucu.submit ile aynı sınırlar: toplam sayfa ve istek boyutu.
        room, size = okuyucu.MAX_PAGES - okuyucu.page_count(pdf), len(pdf)
        for url, data in okuyucu.linked_documents(o, pdf):
            if room <= 0:
                break
            data = okuyucu.trimmed(data, room)
            if size + len(data) > 22_000_000:
                continue
            room -= okuyucu.page_count(data)
            size += len(data)
            extra.append((url, data))
    kk = rec.get("kariyer_kapisi")
    if kk:
        # Kadrolar Kariyer Kapısı'ndaki sayfadan okunduysa düzeltme de aynı sayfayı görür (okuyucu.kk_text).
        text = okuyucu.kk_text(kk.rsplit("=", 1)[-1])
        if text:
            extra.append((kk, text))
    return pdf, extra


def make_client():
    """okuyucu.main ile aynı yol: anahtar ortamdan ya da ~/.kadrokpss/anthropic_api_key.txt'ten, yalnızca düzenli ifadeyle
    alınır ve hiçbir yere yazdırılmaz. Anahtar yoksa None."""
    key_file = Path.home() / ".kadrokpss" / "anthropic_api_key.txt"
    raw = os.environ.get("ANTHROPIC_API_KEY") or (key_file.read_text(encoding="utf-8") if key_file.exists() else "")
    m = okuyucu.KEY.search(raw)
    if not m:
        return None
    import anthropic
    # Yeniden deneme az: bağlantı hatasında SDK kendisi 2 kez dener (faturalanmayan denemeler); gerisi "hak kullanıldı".
    return anthropic.Anthropic(api_key=m.group(0), max_retries=2)


def call_claude(client, params: dict):
    """Tek doğrudan çağrı (toplu iş değil). 128 bin tokenlik yanıt sınırı akışla istenir; yanıtın tamamı döner."""
    with client.messages.stream(**params) as stream:
        return stream.get_final_message()


def direct_cost(usage) -> float:
    """Doğrudan çağrı tam fiyattır: okuyucu.cost_of toplu işin yarı fiyatını hesaplar."""
    return okuyucu.cost_of(usage) / okuyucu.BATCH_DISCOUNT


def month_spent(d: dict) -> float:
    return float(d.get("spent", {}).get(okuyucu.month(), 0.0))


def guard(rec: dict, audit: dict, reader: dict, calls: int, halted: bool):
    """Düzeltmeyi durduran ilk koruma (metni), yoksa None. Hiçbiri Claude'a gitmez."""
    lid, key = rec["id"], f"{rec['id']}|{rec.get('read_at', '')}"
    if rec.get("korunsun"):
        return "korunan okuma (korunsun): kendiliğinden düzeltilmez, elle bakılmalı"
    if rec.get("denetlendi"):
        return "bu okuma zaten bir düzeltmenin sonucu: ikinci kez düzeltilmez"
    if key in audit["attempts"]:
        return "bu okuma için düzeltme hakkı kullanıldı"
    if audit["by_id"].get(lid, 0) >= MAX_CORRECTIONS_PER_ID:
        return f"bu ilan {MAX_CORRECTIONS_PER_ID} kez düzeltildi: daha fazlası denenmez"
    if halted:
        return "bu çalıştırmada bir çağrı hata verdi: başka çağrı yapılmadı"
    if calls >= MAX_CORRECTIONS_PER_RUN:
        return f"bir çalıştırmada en çok {MAX_CORRECTIONS_PER_RUN} düzeltme yapılır"
    if month_spent(audit) + RESERVE_USD > AUDIT_MONTHLY_LIMIT_USD:
        return f"denetimin aylık sınırı ({AUDIT_MONTHLY_LIMIT_USD:.0f} $) doldu ya da bir çağrıya yer kalmadı ({month_spent(audit):.2f} $ harcandı)"
    if month_spent(reader) >= okuyucu.MONTHLY_LIMIT_USD or month_spent(reader) + RESERVE_USD > okuyucu.MONTHLY_LIMIT_USD:
        return f"okuyucunun aylık sınırı ({okuyucu.MONTHLY_LIMIT_USD:.0f} $) doldu ya da bir çağrıya yer kalmadı"
    return None


def correct(client, rec: dict, flags: list, audit: dict, reader: dict, engine, fetch, call):
    """Bir düzeltme denemesi. (yeni kayıt ya da None, neden). Hak çağrıdan önce yazılır; harcama iki sayaca da eklenir."""
    lid, key = rec["id"], f"{rec['id']}|{rec.get('read_at', '')}"
    pdf, extra = fetch(rec)
    if pdf is None:
        return None, f"düzeltme yapılamadı: {extra}"
    params = correction_params(pdf, rec, flags, extra)
    # Önce yaz: çağrı yarıda kesilse, Mac kapansa bile bu okuma bir daha gönderilmez.
    audit["attempts"][key] = {"at": okuyucu.now_iso(), "sonuc": "basladi", "usd": 0.0}
    audit["by_id"][lid] = audit["by_id"].get(lid, 0) + 1
    save_audit_state(audit)
    try:
        msg = call(client, params)
    except Exception as e:  # iletide anahtar asla yer almaz
        audit["attempts"][key]["sonuc"] = "api_hatasi"
        save_audit_state(audit)
        print("  Düzeltme çağrısı hata verdi:", okuyucu.KEY.sub("[ANAHTAR]", f"{type(e).__name__}: {e}")[:300])
        return None, "API_HATASI"
    usd = round(direct_cost(msg.usage), 4)
    m = okuyucu.month()
    audit["spent"][m] = round(audit["spent"].get(m, 0.0) + usd, 4)
    reader.setdefault("spent", {})[m] = round(reader["spent"].get(m, 0.0) + usd, 4)
    audit["attempts"][key].update({"sonuc": "yanit", "usd": usd})
    save_audit_state(audit)
    okuyucu.save_state(reader)

    def refuse(why: str):
        audit["attempts"][key]["sonuc"] = "reddedildi"
        return None, f"düzeltme denendi ({usd:.2f} $), kabul edilmedi: {why}"

    if msg.stop_reason in ("refusal", "max_tokens"):
        return refuse(f"yanıt tamamlanmadı ({msg.stop_reason})")
    try:
        result = okuyucu.restore_nulls(json.loads(next(x.text for x in msg.content if x.type == "text")))
        if not isinstance(result, dict) or not isinstance(result.get("positions"), list):
            raise ValueError("şemaya uymuyor")
    except (StopIteration, ValueError) as e:
        return refuse(f"yanıt bozuk ({e})")
    new = copy.deepcopy(rec)
    new.update({"result": result, "read_at": okuyucu.now_iso(), "model": msg.model, "reading": okuyucu.READING_VERSION,
                "schema": okuyucu.SCHEMA_VERSION, "denetlendi": True, "duzeltilen": [f["text"] for f in flags if f["level"] == ERROR]})
    # Yeni okuma da aynı iki denetimden geçmeli; geçemezse bir daha düzeltilmez, eskisi kalır.
    left = [f for f in rule_flags(new) if f["level"] == ERROR]
    if left:
        return refuse("kural denetiminden geçmedi: " + left[0]["text"][:200])
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / f"{lid}.json"
        f.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        judged = engine([f])
    if judged is None:
        return refuse("motor denetimi çalıştırılamadı")
    left = engine_flags(judged.get(lid))
    if left:
        return refuse("motor denetiminden geçmedi: " + left[0]["text"][:200])
    if okuyucu.worse(result, rec.get("result") or {}):
        return refuse("yeni okuma eskisinden eksik")
    audit["attempts"][key]["sonuc"] = "kabul"
    return new, f"düzeltildi ({usd:.2f} $)"


# ---------------------------------------------------------------- çalıştırma

def readings() -> list:
    out = []
    for f in sorted(okuyucu.RESULTS.glob("*.json")) if okuyucu.RESULTS.exists() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(rec, dict) and isinstance(rec.get("result"), dict):
            rec.setdefault("id", f.stem)
            out.append((f, rec))
    return out


def portal_ids():
    """Portalda duran ilanların kimlikleri (okuyucunun yazdığı ai/portal.json); dosya yoksa None (bilinmiyor)."""
    try:
        rows = json.loads((okuyucu.OUT / "portal.json").read_text(encoding="utf-8")).get("ilanlar") or []
        return {r["id"] for r in rows} or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def run(dry: bool = False, everything: bool = False, today=None, engine=run_engine, fetch=fetch_documents, client_factory=make_client, call=call_claude) -> dict:
    """Bir denetim turu. Deneme için motor, indirme ve Claude dışarıdan verilebilir. Özet sözlüğü döner."""
    today = today or dt.date.today()
    audit = load_audit_state()
    reader = okuyucu.load_state()
    on_portal = portal_ids()
    all_recs = readings()
    by_id = {rec["id"]: rec for _, rec in all_recs}
    unresolved = load_report()
    summary = {"new": 0, "flagged": 0, "calls": 0, "fixed": 0, "unresolved_new": [], "would_fix": []}

    # Çözülemeyenler listesinden düşenler: okuması silinmiş ya da başvurusu bitmiş ilanlar.
    for lid in list(unresolved):
        if lid not in by_id or ended(by_id[lid], today, on_portal):
            unresolved.pop(lid)
    # Okuması kalmamış ilanların durum kaydı da silinir (dosya büyümesin). Harcama ve hak sayaçları kalır.
    for lid in [x for x in audit["audited"] if x not in by_id]:
        audit["audited"].pop(lid)

    new = [(f, rec) for f, rec in all_recs if everything or audit["audited"].get(rec["id"], {}).get("read_at") != rec.get("read_at")]
    todo = []
    for f, rec in new:
        r = rec["result"]
        if ended(rec, today, on_portal):
            audit["audited"][rec["id"]] = {"read_at": rec.get("read_at"), "at": okuyucu.now_iso(), "sonuc": CLOSED}
        elif r.get("academic") or not r.get("positions"):
            audit["audited"][rec["id"]] = {"read_at": rec.get("read_at"), "at": okuyucu.now_iso(), "sonuc": SKIPPED}
            unresolved.pop(rec["id"], None)
        else:
            todo.append((f, rec))
    summary["new"] = len(todo)
    judged = engine([f for f, _ in todo]) if todo else {}
    if judged is None:
        # Motor yoksa yarım denetim yapılmaz ve hiçbir okuma "denetlendi" sayılmaz: jar gelince denetlenir. Masrafı yoktur.
        print("Motor denetimi çalıştırılamadı (denetim.jar ya da java yok): bu tur denetim yapılmadı")
        if not dry:
            save_report(unresolved)
        return summary

    client, client_tried, calls, halted = None, False, 0, False
    for f, rec in todo:
        lid = rec["id"]
        name = f"{lid} | {rec.get('institution', '')} | {rec.get('title', '')}"
        flags = rule_flags(rec) + engine_flags(judged.get(lid))
        errors = [x for x in flags if x["level"] == ERROR]
        if rec.get("denetim_tamam"):
            # Elle bakılıp doğru bulunmuş okuma: işaretler yazılır ama sorun sayılmaz.
            errors = []
        mark = {"read_at": rec.get("read_at"), "at": okuyucu.now_iso(), "flags": [x["text"] for x in flags]}
        if not errors:
            mark["sonuc"] = WARNED if flags else CLEAN
            audit["audited"][lid] = mark
            unresolved.pop(lid, None)  # sonraki iyi okuma listeden düşürür
            if flags:
                print(f"Uyarı: {name}")
                for x in flags:
                    print(f"    [{x['code']}] {x['text']}")
            continue
        summary["flagged"] += 1
        print(f"İşaretlendi: {name}")
        for x in flags:
            print(f"    [{x['code']}{'' if x['level'] == ERROR else ', uyarı'}] {x['text']}")
        why = guard(rec, audit, reader, calls, halted)
        fixed = None
        if why is None and dry:
            calls += 1  # kuru çalıştırmada da çalıştırma sınırı sayılır: gerçekte ne olacağı görülsün
            summary["would_fix"].append(lid)
            print("    → DÜZELTİLECEKTİ (kuru çalıştırma: Claude'a gönderilmedi)")
            continue
        if why is None:
            if not client_tried:
                client, client_tried = client_factory(), True
            if client is None:
                why = "API anahtarı yok: düzeltme yapılamadı"
            else:
                calls += 1
                summary["calls"] += 1
                fixed, why = correct(client, rec, flags, audit, reader, engine, fetch, call)
                if why == "API_HATASI":
                    halted, why = True, "düzeltme çağrısı hata verdi (hak kullanıldı)"
        if dry:
            print(f"    → düzeltilmeyecekti: {why}")
            continue
        if fixed is not None:
            f.write_text(json.dumps(fixed, ensure_ascii=False, indent=1), encoding="utf-8")
            # Yeni read_at denetlenmiş olarak kaydedilir: düzeltilmiş okuma bir daha denetime de düzeltmeye de girmez.
            audit["audited"][lid] = {"read_at": fixed["read_at"], "at": okuyucu.now_iso(), "sonuc": FIXED, "flags": mark["flags"]}
            unresolved.pop(lid, None)
            summary["fixed"] += 1
            print(f"    → {why}")
        else:
            mark.update({"sonuc": UNRESOLVED, "neden": why})
            audit["audited"][lid] = mark
            if lid not in unresolved:
                summary["unresolved_new"].append(lid)
            unresolved[lid] = {
                "id": lid, "institution": rec.get("institution", ""), "title": rec.get("title", ""), "flags": [x["text"] for x in flags],
                "first_seen": unresolved.get(lid, {}).get("first_seen") or okuyucu.now_iso(), "why": why,
            }
            print(f"    → çözülemedi: {why}")
        save_audit_state(audit)

    if dry:
        print(f"Kuru çalıştırma: {summary['new']} okuma denetlendi, {summary['flagged']} işaretli, {len(summary['would_fix'])} düzeltme çağrısı yapılacaktı. Hiçbir dosya yazılmadı.")
        return summary
    save_audit_state(audit)
    if summary["fixed"]:
        okuyucu.save_state(reader)  # ai/liste.json yeni read_at'lerle yenilenir: telefonlar düzeltilmiş okumayı indirir
    save_report(unresolved)
    if summary["new"] or summary["calls"]:
        print(f"Denetim: {summary['new']} yeni okuma, {summary['flagged']} işaretli, {summary['calls']} düzeltme çağrısı, {summary['fixed']} düzeltildi, "
              f"{len(unresolved)} çözülemeyen. Denetimin bu ayki harcaması: {month_spent(audit):.2f} $ / {AUDIT_MONTHLY_LIMIT_USD:.0f} $")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true", help="1-3. adımları çalıştırır, neyin düzeltileceğini yazar; Claude'a gitmez, dosya yazmaz")
    ap.add_argument("--hepsi", action="store_true", help="yalnızca --kuru ile: durumu yok sayıp bütün okumaları denetler")
    a = ap.parse_args()
    try:
        run(dry=a.kuru, everything=a.kuru and a.hepsi)
    except Exception as e:  # denetimin hatası okuma işini (yapay_zeka.sh) durdurmaz; iletide anahtar yer almaz
        print("Denetim yarıda kaldı:", okuyucu.KEY.sub("[ANAHTAR]", f"{type(e).__name__}: {e}")[:300])


if __name__ == "__main__":
    main()
