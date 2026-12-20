#!/usr/bin/env python3
"""
Mac okumalarının otomatik denetimi (2026-12-01). yapay_zeka.sh içinde okuyucu.py'den hemen sonra çalışır.

Neden: okuma hataları ancak kullanıcı fark edince bulunuyordu (HSK 8 memur: "sayılan bölümler VEYA sertifikalı her lise
mezunu" yolu yalnızca bir cümlede kalmış, sertifikalı adaylar reddedilmişti; Kültür ve Turizm: KPSS yılı tek yıl yazılmıştı).

Her (ilan, read_at) EN ÇOK BİR KEZ denetlenir (ai/denetim_durum.json):
  1. Kural denetimi (Claude yok): toplam ≠ satırların toplamı; ikiz satırı olmayan ikinci yol cümlesi ("mezun olmayanlar",
     "bölüm şartını taşımayanlar", "veya en az … sertifika"); yalnızca notlarda kalan birkaç KPSS yılı; belirsiz bölüm
     ("ilgili bölüm": yalnızca uyarı, düzeltme yapılmaz). 2026-12-15'ten beri ayrıca: portaldan 2 günden çok geç son
     başvuru (notlarda uzatma yoksa; iki aşamalı başvuru), "ve"/"birlikte" ile istenen ama ayrı yazılmış ehliyet sınıfları
     (hata); dar meslek geniş başlıkla, okunmamış kapanış saati, öğrenim düzeyi ya da bölümü olmayan kadro, portaldan erken
     son başvuru, gerçek bir gün olmayan ya da başvurudan iki yıldan uzak yaş hesabı günü (age_ref_date) (yalnızca uyarı).
     2026-12-17'den beri: "ince" okuma (lise kabul eden, öğrenim düzeyinden başka hiçbir şey okunmamış satır, genel şart da
     yok; hata). Düzeltilemezse o satırların öğrenim düzeyi boşaltılır (guard_thin, bkz. THIN_GUARD).
     Yeni kurallar yalnızca YENİ okumalara (yeni read_at) uygulanır.
  2. Motor denetimi: uygulamanın kendi motoru (kmp core, denetim.jar) her satıra uyan bir aday kurar; aday reddediliyorsa
     okuma kendi içinde çelişiyordur. 2026-12-20'den beri: adayı yalnızca satırın istediği yüksek lisans / doktora
     reddediyorsa satır o dereceyi taşıyan adayla bir kez daha sorulur (bkz. DEGREES, judge_files).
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
  - API hatası hakkı kullanılmış sayar ve o çalıştırmada başka çağrı yapılmaz. Tek istisna (2026-12-15, Neon 23):
    faturalanmayan geçici hata (bağlantı, zaman aşımı, 429, 5xx, 529; yanıt akmaya başlamadan) hakkı geri verir; okuma
    "ertelendi" olur ve SONRAKİ çalıştırmalarda yeniden denenir, okuma başına en çok MAX_TRANSIENT_RETRIES kez. Üçüncü
    geçici hata ve faturalanmış olabilecek her hata eskisi gibi hakkı kullanır.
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
# Faturalanmayan geçici API hatasından sonra bir okumanın sonraki çalıştırmalarda en çok kaç kez yeniden deneneceği
# (durumdaki "gecici" sayacı). Her deneme yukarıdaki bütün korumalardan (aylık sınırlar dahil) yeniden geçer.
MAX_TRANSIENT_RETRIES = 2
STATE_SCHEMA = 1

ERROR, WARNING = "hata", "uyari"

# Sonuç adları (denetim_durum.json "sonuc"). "ertelendi": geçici API hatası, okuma sonraki çalıştırmada yeniden denetlenir.
CLEAN, WARNED, FIXED, UNRESOLVED, CLOSED, SKIPPED = "temiz", "uyari", "duzeltildi", "cozulemedi", "kapali", "atlandi"
DEFERRED = "ertelendi"
# correct()'in özel dönüşleri ve guard()'ın "çalıştırma durdu" nedeni.
# TRANSIENT_SPENT: geçici hata ama bu okumanın yeniden deneme hakları bitti (hak kullanılır; çalıştırmanın öteki okumaları ertelenir).
API_ERROR, TRANSIENT_ERROR, TRANSIENT_SPENT = "API_HATASI", "GECICI_HATA", "GECICI_HATA_TUKENDI"
HALTED = "bu çalıştırmada bir çağrı hata verdi: başka çağrı yapılmadı"
UNTESTED = "okuma ayarı değişti, okuyucu onu henüz denemedi"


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


def tr_today() -> dt.date:
    """Türkiye'de bugün (okuyucu.today ile aynı gün)."""
    return dt.date.fromisoformat(okuyucu.today())


def portal_end_day(rec: dict):
    """Portalın tarih aralığının son günü ("14 Aralık - 18 Aralık": ilanın kimliği de ondan), yoksa None. Portal yıl yazmaz:
    okuma tarihinden en çok iki ay geride kalan gün bir sonraki yıla aittir."""
    m = re.findall(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)", rec.get("range") or "")
    if m:
        day, month = int(m[-1][0]), MONTHS.get(tr_lower(m[-1][1]))
        if month:
            try:
                read = dt.date.fromisoformat((rec.get("read_at") or "")[:10])
            except ValueError:
                read = tr_today()
            for year in (read.year, read.year + 1):
                try:
                    d = dt.date(year, month, day)
                except ValueError:
                    continue
                if d >= read - dt.timedelta(days=62):
                    return d
    return None


def apply_end_day(rec: dict):
    """Okumanın apply_end'i (belgenin yazdığı son başvuru günü), yoksa None."""
    try:
        return dt.date.fromisoformat(((rec.get("result") or {}).get("apply_end") or "")[:10])
    except (ValueError, TypeError):
        return None


def end_day(rec: dict):
    """Başvurunun son günü: portalın aralığı ya da okumanın apply_end'i, hangisi daha geçse (2026-12-15, Neon 28). İlan,
    ikisinden biri açık diyorsa açıktır: portal yalnızca ilk haftayı gösteren ilanlarda (Kaymakam adaylığı: portal 7 Aralık,
    başvuru 21 Aralık) telefon ilanı apply_end ile açık gösterirken denetim onu kapalı sayıp atlıyordu."""
    days = [d for d in (portal_end_day(rec), apply_end_day(rec)) if d is not None]
    return max(days) if days else None


def ended(rec: dict, today: dt.date, on_portal) -> bool:
    """Başvuru süresi bitmiş ya da portaldan kalkmış ilan: denetlenmez, düzeltilmez, listede tutulmaz. Belgenin son başvuru
    günü (apply_end) gelmediyse portaldan kalkmış olsa da açıktır (portal iki aşamalı ilanlarda yalnızca ilk haftayı gösterir)."""
    last = apply_end_day(rec)
    if last is not None and last >= today:
        return False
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
# Bir metnin parçaları: cümle sonu (nokta, ünlem, soru işaretinden sonra boşluk), noktalı virgül, satır sonu. "01.01.2026"
# bölünmez (noktadan sonra boşluk yok).
PIECES = re.compile(r"[;\n\r]+|(?<=[.!?])\s+")


# Kapanış saati (2026-12-15, Neon 6): son başvuru gününün hemen yanında bir saat ("18 Aralık 2026 saat 16.00",
# "22/12/2026 13:00", "28 Aralık 2026 (saat 23.59)") ya da "başvuru bitiş saati 17.00". "24 saat", "mesai saatleri" sayılmaz.
TIME = r"(?:[01]?\d|2[0-3])[.:][0-5]\d"
CLOSING = re.compile(r"(?:son\s+başvuru|bitiş|kapanış)\s+saati?\s*:?\s*" + TIME)
MONTH_NAMES = {v: k for k, v in MONTHS.items()}


def beside_last_day(day: dt.date):
    """Son başvuru gününü (gün ay yıl, gg.aa.yyyy, gg/aa/yyyy) hemen ardından gelen bir saatle arayan ifade (küçük harfli metin)."""
    forms = [rf"\b0?{day.day}[./]0?{day.month}[./]{day.year}", rf"\b0?{day.day}\s+{MONTH_NAMES[day.month]}(?:\s+{day.year})?"]
    return re.compile("(?:" + "|".join(forms) + r")\W{0,12}(?:saat\w*\W{0,3})?" + TIME)


def licences_together(p: dict):
    """Birlikte istenen ehliyet sınıfları ayrı (biri yeter) yazılmış mı (2026-12-15, Neon 5; Munzur 55984f9f: "Belge: E ve G
    sınıfı sürücü belgeleri", license_classes ["E", "G"]). İki ya da daha çok tek sınıf (+'sız) ve satırın bir cümlesi onları
    "ve" / "ile" / "birlikte" ile bağlıyorsa o cümle; arada "veya" / "ya da" varsa ya da cümle yoksa None."""
    singles = sorted({c.strip().upper() for c in p.get("license_classes") or [] if isinstance(c, str) and c.strip() and "+" not in c},
                     key=len, reverse=True)
    if len(singles) < 2:
        return None
    token = re.compile(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü0-9])(?:" + "|".join(map(re.escape, singles)) + r")(?![A-Za-zÇĞİÖŞÜçğıöşü0-9+])")
    for text in [p.get("title") or ""] + list(p.get("other_conditions") or []):
        for piece in PIECES.split(text or ""):
            hits = list(token.finditer(piece))
            if len({m.group(0) for m in hits}) < 2:
                continue
            span = tr_lower(piece[hits[0].start():hits[-1].end()])
            if re.search(r"\bveya\b|\bya da\b|/", span):
                continue
            if re.search(r"\bve\b|\bile\b", span) or "birlikte" in tr_lower(piece):
                return piece.strip()
    return None


# Dar meslek, geniş başlık (2026-12-15, Neon 14; 0bba898e teknisyen: "CNC Freze Tezgâhı Operatörü …" işleri uretim ve kaynak
# yazılmış, her fabrika ya da kaynak işçisi uygun sayılıyor). Genel bir kural yanlış alarm verir: geniş başlığın kelimesi dar
# metnin içinde de geçer ("Metal İşçiliği", "Makine Operatörü") ve iki başlık doğru da olabilir (c7f59cc8: "badana, boya ve
# duvar işleri" → boya, insaat). Bu yüzden yalnızca talaşlı imalat tezgâhlarının adlarına bakılır ve yalnızca uyarıdır.
NARROW_TRADE = re.compile(r"\bcnc\b|freze|torna|tezgah|n[uü]merik")
BROAD_JOBS = {"uretim", "kaynak", "insaat", "tesisat", "elektrik", "marangoz", "oto", "bakim", "depo"}


def no_level(p: dict) -> bool:
    """Kadronun öğrenim düzeyi yok."""
    return not p.get("education")


def no_departments(p: dict) -> bool:
    """Ön lisans ya da üstünü isteyen (lise kabul etmeyen) kadroda ne bölüm listesi, ne bölüme göre puan türü, ne de "her bölüm" var."""
    edu = set(p.get("education") or [])
    return bool(edu) and "ORTAOGRETIM" not in edu and not p.get("departments") and not p.get("any_department") and not p.get("department_kpss")


# İnce okuma (2026-12-17; Ege 2afbd308: ÖSYM tablosundan yalnızca öğrenim düzeyi okunmuş lise satırları, telefonlar her lise
# mezununa "%100 Tam Uygun" dedi, motor denetimi de aynısını söylediği için işaretlemedi). Lise kabul eden bir satırda öğrenim
# düzeyinden başka hiçbir şey yok ve okumanın genel şartı da yoksa yayındaki uygulamalar onu "Tam Uygun"a çevirir. Önce
# düzeltme denenir (hata "ince"); düzeltilemezse o satırların öğrenim düzeyi boşaltılır (guard_thin): telefon "Kısmen –
# Öğrenim şartı okunamadı" der. Uygulama güncellemesi gerekmeyen tek yol budur (elle düzeltmenin B seçeneği). Puan türü ve
# en düşük puan şart sayılmaz (lise + P94 yine "Tam Uygun"dur). Ön lisans ya da üstünü isteyen ince satır zaten "Bölüm şartı
# okunamadı" alır (no_departments), ona dokunulmaz: düzeyini silmek lise mezununa lisans kadrosunu "Kısmen" gösterirdi.
# Kapatmak için THIN_GUARD = False.
THIN_GUARD = True


def thin(p: dict, general) -> bool:
    """Satırda öğrenim düzeyinden başka hiçbir şart okunmamış: bölüm / her bölüm, bölüme göre puan türü, diğer şartlar,
    cinsiyet, yaş, ehliyet, iş deneyimi yok; okumanın genel şartı da yok."""
    if not p.get("education") or general:
        return False
    return not any(p.get(k) for k in ("departments", "any_department", "department_kpss", "other_conditions", "gender", "age_years",
                                      "age_rule", "age_ref_date", "license_classes", "experience"))


def thin_rows(rec: dict) -> list:
    """Lise kabul eden ince satırların sırası (okumanın positions listesinde); korunan ya da elle onaylanmış okumada boş."""
    r = rec.get("result") if isinstance(rec, dict) else None
    if not THIN_GUARD or not isinstance(r, dict) or r.get("academic"):
        return []
    general = [g for g in r.get("general_conditions") or [] if isinstance(g, str) and g.strip()]
    return [i for i, p in enumerate(r.get("positions") or [])
            if isinstance(p, dict) and thin(p, general) and "ORTAOGRETIM" in (p.get("education") or [])]


def row_name(p: dict) -> str:
    return " ".join(x for x in (str(p.get("code") or "").strip(), str(p.get("title") or "").strip()) if x)


def guard_thin(f, rec: dict):
    """Düzeltilemeyen ince okuma: lise kabul eden ince satırların öğrenim düzeyi boşaltılır, notlara ve "ince_korundu"ya
    (eski düzeyleriyle, geri alınabilsin diye) yazılır, yeni read_at ile kaydedilir (telefonlar yeniden indirir). Korunan
    (korunsun) ve elle onaylanmış (denetim_tamam) okumaya dokunulmaz. Yazılan kayıt ya da None."""
    rows = thin_rows(rec)
    if not rows or rec.get("korunsun") or rec.get("denetim_tamam"):
        return None
    new = copy.deepcopy(rec)
    res = new["result"]
    kept = []
    for i in rows:
        p = res["positions"][i]
        kept.append({"satir": i, "code": p.get("code"), "title": p.get("title"), "education": list(p.get("education") or [])})
        p["education"] = []
    names = ", ".join(row_name(res["positions"][i]) for i in rows[:6]) + (f" ve {len(rows) - 6} satır daha" if len(rows) > 6 else "")
    note = (f"Denetim ({okuyucu.today()}): {len(rows)} lise kadrosunda ilandan yalnızca öğrenim düzeyi okunabildi (bölüm, şart ve"
            f" genel şart yok); öğrenim düzeyleri boşaltıldı, uygulama \"Tam Uygun\" demesin: {names}.")
    res["notes"] = f"{res.get('notes') or ''} {note}".strip()
    new["read_at"] = okuyucu.now_iso()
    new["ince_korundu"] = kept
    okuyucu.write_atomic(f, json.dumps(new, ensure_ascii=False, indent=1))
    return new




# Yaşın sayıldığı gün (age_ref_date) başvuru tarihlerinden bu kadar günden uzaksa uyarı (iki yıl).
AGE_DAY_SPAN = 731


def reading_day(value):
    """Okumadaki "YYYY-MM-DD" gün; gerçek bir gün değilse None (okuyucu.day ile aynı ölçü)."""
    v = okuyucu.day(value)
    return dt.date.fromisoformat(v) if v else None


def ends_early(rec: dict) -> bool:
    """Okumanın son başvuru günü portalın son gününden en az bir gün önce."""
    portal_end, last = portal_end_day(rec), apply_end_day(rec)
    return bool(portal_end and last and (portal_end - last).days >= 1)


def flag(code: str, level: str, text: str) -> dict:
    return {"code": code, "level": level, "text": text}


def kpss_years(sentences) -> set:
    """Aynı cümlede birlikte kabul edilen KPSS yılları (uygulamanın AiReading.severalKpssYears'ı gibi). Her metin cümlelere,
    noktalı virgüllere ve satırlara bölünür; iki yıl ancak KPSS'yi anan TEK bir parçadaysa sayılır (2026-12-15, Neon 24:
    "Başvuru tarihleri belgede 2027 olarak yazılmıştır …; KPSS yılı 2026 olarak belirtilmiştir." yanlış "yil" hatası veriyordu)."""
    out = set()
    for s in sentences:
        for piece in PIECES.split(s or ""):
            low = tr_lower(piece)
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
    # e) Son başvuru portaldan geç (2026-12-15): iki aşamalı başvuruda (ön başvuru, nihai başvuru) apply_end ilk aşamanın
    #    sonudur; telefon ilanı apply_end'e kadar açık gösterir (Kaymakam adayı 879efe17: portal 7 Aralık, okuma 21 Aralık).
    #    Notlar bir süre uzatımı söylüyorsa doğrudur.
    portal_end, last = portal_end_day(rec), apply_end_day(rec)
    if portal_end and last and (last - portal_end).days > 2 and not okuyucu.names_extension(r.get("notes") or ""):
        out.append(flag("tarih", ERROR, f"Son başvuru portaldan geç: okumada {last:%d.%m.%Y}, portalda son gün {portal_end:%d.%m.%Y};"
                                        " notlarda süre uzatımı yok."))
    # f) Birlikte istenen ehliyetler ayrı yazılmış: telefon birini taşıyan adayı uygun sayar (bkz. licences_together).
    for p in posts:
        joined = licences_together(p)
        if joined:
            out.append(flag("ehliyet", ERROR, f"\"{p.get('title')}\" kadrosunda ehliyet sınıfları birlikte isteniyor ama ayrı yazılmış "
                                              f"({', '.join(p.get('license_classes') or [])}; biri yeter sayılıyor): \"{joined[:160]}\""))
    # h) Dar meslek geniş başlıkla (bkz. NARROW_TRADE).
    for p in posts:
        e = p.get("experience")
        if isinstance(e, dict) and not e.get("sgk_codes") and BROAD_JOBS & set(e.get("jobs") or []) \
                and NARROW_TRADE.search(tr_lower(e.get("job_text") or "").replace("â", "a")):
            out.append(flag("meslek", WARNING, f"\"{p.get('title')}\" kadrosunda dar bir meslek geniş başlıkla yazılmış ({', '.join(e.get('jobs') or [])}),"
                                              f" SGK kodu da yok: \"{(e.get('job_text') or '')[:120]}\""))
    # i) Okuma boşlukları (2026-12-15), yalnızca uyarı: ilan öyle yazıyor olabilir (bölümleri yönetmeliğe gönderen bilişim
    #    ilanları, öğrenim şartı yazmayan pilot ilanı), düzeltme çağrısı yapılmaz.
    for p in posts:
        mark = p.get("sozluk") if isinstance(p.get("sozluk"), dict) else {}
        back, stuck = mark.get("geri"), mark.get("yapilamadi")
        if back or stuck:
            # Sözlük kuralı (sozluk.py, 2026-12-17): ilan adı telefonun sözlüğüne çevrilemedi. Satır ya bilerek boşaltıldı
            # (telefon "Kısmen – kontrol edin" der) ya da boşaltmak güvenli olmadığı için olduğu gibi kaldı.
            dead = [str(x) for x in mark.get("olu") or []]
            names = f"({'; '.join(d[:80] for d in dead[:5])}{' …' if len(dead) > 5 else ''})"
            if back:
                what = "öğrenim düzeyi ve bölüm listesi" if back == "ogrenim" else "bölüm listesi"
                text = f"{what} boşaltıldı, uygulama \"Kısmen – kontrol edin\" der."
            else:
                why = "tek kadrolu okuma: telefon ilanın genel cümlelerinden bölüm okur" if stuck == "tek-kadro" else \
                    "geri dönüş kapalı (sozluk.GERI_DONUS)" if stuck == "kapali" else \
                    "okumada düzeyi kalan başka kadro yok: telefon ilanın genel cümlelerinden düzey okur"
                text = (f"güvenli geri dönüş yok ({why}), okuma olduğu gibi bırakıldı: adı listede tutmayan bölümün mezunu \"Uygun Değil\""
                        " görebilir. Elle düzeltin ya da")
            out.append(flag("sozluk", WARNING, f"\"{p.get('title')}\" kadrosunda ilandaki {len(dead)} ad telefonun sözlüğünde yok {names}: {text}"
                                               " yapay_zeka/sozluk/es-anlam.json'a girdi ekleyin."[:600]))
        if back:
            pass
        elif no_level(p):
            out.append(flag("egitim", WARNING, f"\"{p.get('title')}\" kadrosunda öğrenim düzeyi yok: uygulama öğrenim şartını değerlendiremez."))
        elif no_departments(p):
            out.append(flag("bolum", WARNING, f"\"{p.get('title')}\" kadrosu ön lisans ya da üstünü istiyor ama ne bölüm listesi ne de"
                                              " \"her bölüm\" (any_department) var: uygulama bölüm şartını değerlendiremez."))
    # k) İnce okuma (2026-12-17, bkz. THIN_GUARD): hata, önce düzeltme denenir; düzeltilemezse run() guard_thin'i uygular.
    try:
        rows = thin_rows(rec)
        names = ", ".join(row_name(r["positions"][i]) for i in rows[:6])
    except Exception as e:  # noqa: BLE001 - yeni kuralın hatası denetimin geri kalanını durdurmaz
        print(f"İnce okuma kuralı çalışmadı: {type(e).__name__}: {e}"[:200])
        rows = []
    if rows:
        out.append(flag("ince", ERROR, f"{len(rows)} lise kadrosunda öğrenim düzeyinden başka hiçbir şey okunmadı (bölüm, şart ve genel"
                                       f" şart yok): uygulama her lise mezununa \"Tam Uygun\" der: {names}."[:600]))
    if ends_early(rec):
        out.append(flag("erken", WARNING, f"Son başvuru portaldan erken: okumada {last:%d.%m.%Y}, portalda son gün {portal_end:%d.%m.%Y}."))
    # g) Kapanış saati okunmamış: son gün bir saatle yazılmış ama apply_end_hour boş. Yalnızca uyarı (telefon saati henüz
    #    kullanmıyor; yeni okumalar talimatın 17b kuralıyla yazar).
    if last and not r.get("apply_end_hour"):
        near = beside_last_day(last)
        texts = [r.get("notes") or ""] + list(r.get("general_conditions") or []) + [c for p in posts for c in (p.get("other_conditions") or [])]
        piece = next((x for t in texts for x in PIECES.split(t or "") if near.search(tr_lower(x)) or CLOSING.search(tr_lower(x))), None)
        if piece:
            out.append(flag("saat", WARNING, f"Son başvurunun kapanış saati yazılmış ama okumada yok (apply_end_hour): \"{piece.strip()[:160]}\""))
    # j) Yaşın sayıldığı gün (age_ref_date, 2026-12-15; talimatın 12a kuralı), yalnızca uyarı: gerçek bir gün değilse telefon
    #    onu yok sayar; başvuru tarihlerinden iki yıldan uzaksa yılı büyük olasılıkla yanlıştır (doğum tarihi sınırı ya da
    #    yazım hatası). Okumanın genelindeki gün ve her satırınki ayrı ayrı bakılır.
    around = [d for d in (reading_day(str(r.get("apply_start") or "")[:10]), last) if d] or ([portal_end] if portal_end else [])
    for where, d in [("", r)] + [(f"\"{p.get('title')}\" kadrosunda ", p) for p in posts]:
        value = d.get("age_ref_date")
        if value is None:
            continue
        ref = reading_day(value)
        if ref is None:
            text = f"{where}yaş hesabı günü (age_ref_date) gerçek bir tarih değil: \"{str(value)[:40]}\"; uygulama onu yok sayar."
        elif around and min(abs((ref - x).days) for x in around) > AGE_DAY_SPAN:
            text = (f"{where}yaş hesabı günü (age_ref_date) {ref:%d.%m.%Y}, başvuru tarihlerinden "
                    f"({', '.join(f'{x:%d.%m.%Y}' for x in around)}) iki yıldan uzak: yılı yanlış olabilir.")
        else:
            continue
        out.append(flag("yas", WARNING, text if where else text[0].upper() + text[1:]))
    # Aynı kadro birkaç satırda yazılıysa aynı işaret bir kez.
    return list({x["text"]: x for x in out}.values())


SOZLUK_WHY = ("sözlük: ilandaki bölüm ya da alan adı telefonun sözlüğünde yok, satır \"Kısmen – kontrol edin\" biçiminde yayımlandı;"
              " yapay_zeka/sozluk/es-anlam.json'a girdi ekleyin (karşılık, olduğu gibi ya da belirsiz)")


KAPI_WHY = ("kapı: ilanda duran bir şartı telefon görmüyor (şartı taşımayan aday olduğundan iyi çıkıyor); yapay_zeka/kalip.py'ye"
            " kural ya da sözlüğe girdi ekleyin, sonra `python yapay_zeka/kapi.py` ile yeniden bakın")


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


def marked(rec: dict) -> bool:
    """Sözlük kuralının çevirdiği ya da geri döndürdüğü okuma."""
    return bool(rec.get("sozluk")) or any(isinstance(p, dict) and p.get("sozluk") for p in (rec.get("result") or {}).get("positions") or [])


def as_read(rec: dict) -> dict:
    if not marked(rec):
        return rec
    import sozluk
    return sozluk.restored(rec)


def judge_as_read(engine, todo: list):
    """Motor denetimi okuyucunun OKUDUĞUNU denetler (2026-12-17): sözlük kuralının çevirdiği ya da geri döndürdüğü okuma
    motora ilandaki yazımıyla (sozluk.restored) gider. Geri dönüşle boşalan satır motorun adayını şaşırtıp (düzeysiz satıra
    "Lisans" adayı) yersiz düzeltme çağrısı açtırmaz; sözlüğün kendi uyarısı rule_flags'tedir. Dosya adı (kimlik) aynı kalır."""
    tmp = None
    files = []
    try:
        for f, rec in todo:
            if marked(rec):
                tmp = tmp or Path(tempfile.mkdtemp(prefix="denetim-ilan-"))
                g = tmp / Path(f).name
                g.write_text(json.dumps(as_read(rec), ensure_ascii=False), encoding="utf-8")
                files.append(g)
            else:
                files.append(f)
        return judge_files(engine, files)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# Üst derece şartı (2026-12-20). Motor 64'ten beri telefon, satırın kendi cümlesinin ya da genel şartın istediği yüksek
# lisansı / doktorayı da arar ("Klinik Psikoloji alanında yüksek lisans yapmış olmak", Atatürk 21726aea: lisans psikoloğu
# artık "Uygun Değil"; motor 60 "Tam Uygun %100" diyordu). denetim.jar'ın adayı ise satırın öğrenim düzeyinden (LISANS)
# kurulur, o cümleyi taşımaz: doğru okuma şüpheli sayılıyor, ücretli düzeltme ve e-posta açılıyordu. Böyle reddedilen satır
# motora bir kez daha sorulur: kadronun öğrenim düzeyi istenen dereceye çıkarılmış bir kopyasıyla (aday o derecede kurulur,
# bölümü, puanı, yaşı … aynı). Satırın kararı o sorunun kararıdır: dereceyi taşıyan aday da reddediliyorsa satır yine
# şüphelidir. Kopya kurulamazsa ya da motor ikinci kez çalışmazsa ilk karar kalır (bugünkü gibi). Motor 60 bu reddi hiç
# vermez: onunla hiçbir şey değişmez. Ret, motorun şart satırının kısa nedeninden tanınır (EligibilityAnalyzer: "<düzey> şartı").
DEGREES = {"Yüksek lisans şartı": "YUKSEK_LISANS", "Doktora şartı": "DOKTORA"}
DEGREE_RANK = {"YUKSEK_LISANS": 4, "DOKTORA": 5}


def degree_asked(row: dict):
    """Şüpheli satırın adayını üst derece şartı reddediyorsa istenen düzey ("YUKSEK_LISANS" ya da "DOKTORA"), yoksa None."""
    if not row.get("flagged"):
        return None
    asked = [DEGREES.get(b.get("reason")) for b in row.get("blockers") or [] if b.get("key") == "EDUCATION"]
    asked = [a for a in asked if a]
    return max(asked, key=DEGREE_RANK.get) if asked else None


def post_title(s) -> str:
    return " ".join(str(s or "").replace("–", "-").split())


def same_post(p: dict, row: dict) -> bool:
    """Okumanın p kadrosu motorun bu satırını mı verdi: motorun başlığı kadronun adıdır ya da onunla başlar (" – yer",
    bölüme göre puanla bölünmüş satırda " (bölümler)"); kadronun kodu varsa satırınki de odur."""
    t, rt = post_title(p.get("title")), post_title(row.get("title"))
    if not t or not (rt == t or rt.startswith(t + " - ") or rt.startswith(t + " (")):
        return False
    code = str(p.get("code") or "").strip()
    return not code or code == str(row.get("code") or "").strip()


def judge_files(engine, files: list):
    """engine(files) ve üst derece şartıyla reddedilen satırların yeniden sorusu (bkz. DEGREES). {kimlik: sonuç} ya da None."""
    got = engine(files)
    if not got:
        return got
    plan = []  # (kimlik, satır sırası, düzey)
    variants = {}  # kimlik → dereceye çıkarılmış kopya
    try:
        for f in files:
            stem = Path(f).stem
            rows = (got.get(stem) or {}).get("rows") or []
            for k, row in enumerate(rows):
                level = degree_asked(row)
                if not level:
                    continue
                key = (row.get("code"), row.get("title"))
                rec = variants.get(stem) or json.loads(Path(f).read_text(encoding="utf-8"))
                posts = [p for p in (rec.get("result") or {}).get("positions") or [] if isinstance(p, dict) and same_post(p, row)]
                # Birkaç kadro tutarsa en uzun adlılar ("MÜHENDİS (MAKİNE)", "MÜHENDİS"in değil).
                longest = max((len(post_title(p.get("title"))) for p in posts), default=0)
                posts = [p for p in posts if len(post_title(p.get("title"))) == longest]
                if not posts or sum((r.get("code"), r.get("title")) == key for r in rows) != 1:
                    print(f"Üst derece: {stem} \"{row.get('title')}\" yeniden sorulamadı (kadro okumada bulunamadı); ilk karar kalır"[:300])
                    continue
                for p in posts:
                    p["education"] = [level]
                variants[stem] = rec
                plan.append((stem, k, level))
    except (OSError, ValueError, TypeError, AttributeError) as e:
        print(f"Üst derece: yeniden sorulamadı ({type(e).__name__}: {e}); ilk karar kalır"[:300])
        return got
    if not plan:
        return got
    tmp = Path(tempfile.mkdtemp(prefix="denetim-derece-"))
    try:
        files2 = []
        for stem, rec in variants.items():
            g = tmp / f"{stem}.json"
            g.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            files2.append(g)
        again = engine(files2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if again is None:
        print("Üst derece: motor ikinci kez çalışmadı; ilk karar kalır")
        return got
    out = dict(got)
    for stem, k, level in plan:
        row = got[stem]["rows"][k]
        key = (row.get("code"), row.get("title"))
        twins = [r for r in (again.get(stem) or {}).get("rows") or [] if (r.get("code"), r.get("title")) == key]
        if len(twins) != 1:
            print(f"Üst derece: {stem} \"{row.get('title')}\" yeniden sorulamadı (motorun yanıtında yok); ilk karar kalır"[:300])
            continue
        new = dict(twins[0], ust_derece={"duzey": level, "ilk_aday": row.get("candidate"), "ilk_sonuc": row.get("tier"),
                                         "sart": next((b.get("required") for b in row.get("blockers") or [] if DEGREES.get(b.get("reason"))), None)})
        item = out[stem] = dict(out[stem])
        item["rows"] = list(item["rows"])
        item["rows"][k] = new
        item["suspicious"] = any(r.get("flagged") for r in item["rows"])
        then = "da reddediliyor: satır şüpheli kalır" if new.get("flagged") else "uygun: bulgu değil (okuma da telefon da doğru)"
        print(f"Üst derece: {stem} \"{row.get('title')}\": {row.get('candidate')} adayını \"{new['ust_derece']['sart'] or level}\" şartı"
              f" reddediyor; şartı taşıyan aday ({new.get('candidate')}, \"{new.get('tier')}\") {then}"[:400])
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
        # Üst derece şartıyla yeniden sorulmuş satır (judge_files): aday satırın istediği derecededir.
        ust = r.get("ust_derece") or {}
        asked = f"; satırın istediği \"{ust.get('sart') or ust.get('duzey')}\" ile" if ust else ""
        out.append(flag("motor", ERROR, f"\"{r.get('title')}\" satırına uyan aday ({r.get('candidate')}{asked}) uygulamada \"{r.get('tier')}\" çıkıyor: {why}"[:600]))
    if len(rows) > 8:
        out.append(flag("motor", ERROR, f"… ve aynı durumda {len(rows) - 8} satır daha."))
    return out


def gate_flags(todo: list, today) -> dict:
    """Kapı (kapi.py, 2026-12-19): telefonun görmediği şartlar, {kimlik: [işaret]}. Okumanın YAYIMLANAN hali denenir
    (sözlük ve kalıp çevirisinden geçmiş: telefona giden odur). Uyarıdır: düzeltme çağrısı açmaz (okuma doğrudur, eksik
    olan telefonun kalıbıdır), ilan çözülemeyenler listesine girer. Kapının hatası denetimi durdurmaz."""
    try:
        import kapi
        got = kapi.judge([rec for _, rec in todo], today)
        if got is None:
            return {}
        return {lid: [flag("kapi", WARNING, t) for t in kapi.texts(v)] for lid, v in got.items()}
    except Exception as e:  # noqa: BLE001
        print(f"Kapı çalışmadı: {type(e).__name__}: {e}"[:300])
        return {}


# ---------------------------------------------------------------- durum

def load_audit_state() -> dict:
    """Denetimin durumu. Okunamıyorsa okuyucu.BozukDurum (2026-12-15): boş bir durumla devam edilmez, yoksa her okumanın
    düzeltme hakkı ve aylık harcama sıfırlanır, aynı ilanlar yeniden ücretli düzeltilirdi (bkz. stop_broken). Git'ten geri
    konan durumda kaybolan, bozuk dosyayı yazan turun kayıtlarıdır: o turda yapılıp kabul edilmemiş bir düzeltme (en çok
    MAX_CORRECTIONS_PER_RUN çağrı) bir kez daha denenebilir; kabul edilen düzeltme "denetlendi" okumadır, yeniden düzeltilmez."""
    s = okuyucu.read_state_file(state_path(), {})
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
        okuyucu.write_atomic(p, text)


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
    okuyucu.write_atomic(p, dump({"schema": 1, "checked_at": okuyucu.now_iso(), "unresolved": rows}))
    return True


# ---------------------------------------------------------------- 3. düzeltme (Claude'un tek kullanımı)

HINTS = {
    "yol": "A post with a second way in must be two entries (rules 2c and 2d): the bölüm route without the certificate, then the same title with \", SERTİFİKA İLE\" (or \", KPSS'SİZ BELGE İLE\"), count null, departments empty, any_department true, and the document as a \"Belge:\" line. Remove the alternative-route sentence from the first entry.",
    "toplam": "Re-count the table: every row and every place of every page; the rows must add up to the total the announcement states, unless the document itself does not add up (then say so in notes).",
    "yil": "The schema holds one kpss_year. When the announcement accepts several years, also write one general_conditions sentence that names all of them (for example \"2025 veya 2026 yılı KPSS'den en az 70 puan almış olmak\").",
    "tarih": "apply_start and apply_end are the dates of the first stage every candidate must complete (the ön başvuru when there is one); write each later stage (nihai başvuru, geç başvuru) with its dates in notes. Only an extension of the application period (süre uzatımı) moves apply_end past the portal's dates; then say so in notes.",
    "ehliyet": "When the document asks for several licence classes together (\"E ve G sınıfı\", \"birlikte\"), write them as one item joined with + (\"E+G\"), as rule 13 says; list classes separately only when any one of them is enough (\"veya\").",
    "motor": "For each flagged post check its education levels, KPSS types, score, departments, gender, age and licence fields against the document: a candidate who meets what the row itself says must not be refused by those same fields (for example an ön lisans post must carry P93, not P3; a post must carry its own education level).",
    "ince": "These posts carry nothing but an education level, and the reading has no general conditions. Read the document and its annexes again for every condition of these posts (the alan or bölüm asked, gender, age, licences, certificates, experience, KPSS type) and for the announcement's general conditions, and write them in their fields. Never invent a condition; when the document states none, keep the posts as they are and say so in notes.",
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
    """Tek doğrudan çağrı (toplu iş değil). 128 bin tokenlik yanıt sınırı akışla istenir; yanıtın tamamı döner.
    Yanıt akmaya başladıktan sonraki hata faturalanmış olabilir: "akis_basladi" ile işaretlenir (unbilled)."""
    with client.messages.stream(**params) as stream:
        try:
            return stream.get_final_message()
        except Exception as e:
            e.akis_basladi = True
            raise


def unbilled(e) -> bool:
    """Faturalanmayan geçici API hatası mı (2026-12-15, Neon 23): bağlantı kurulamadı ya da zaman aşımı, 429 (hız sınırı),
    5xx ve 529 (aşırı yük), hepsi yanıt akmaya başlamadan. 400 (istek hatası) ve öteki hatalar eskisi gibi hakkı kullanır."""
    if getattr(e, "akis_basladi", False):
        return False
    status = getattr(e, "status_code", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    names = {c.__name__ for c in type(e).__mro__}
    return bool(names & {"APIConnectionError", "APITimeoutError", "ConnectionError", "TimeoutError"})


def direct_cost(usage) -> float:
    """Doğrudan çağrı tam fiyattır: okuyucu.cost_of toplu işin yarı fiyatını hesaplar."""
    return okuyucu.cost_of(usage) / okuyucu.BATCH_DISCOUNT


def month_spent(d: dict) -> float:
    return float(d.get("spent", {}).get(okuyucu.month(), 0.0))


def attempt_key(rec: dict) -> str:
    """Düzeltme hakkının anahtarı: (ilan, okuyucunun read_at'i). Sözlük kuralının çevirisi yeni read_at yazar ama okuma aynı
    okumadır (okuyucu_read_at, sozluk.translate): hak yenilenmez."""
    return f"{rec['id']}|{rec.get('okuyucu_read_at') or rec.get('read_at', '')}"


def guard(rec: dict, audit: dict, reader: dict, calls: int, halted: bool):
    """Düzeltmeyi durduran ilk koruma (metni), yoksa None. Hiçbiri Claude'a gitmez."""
    lid, key = rec["id"], attempt_key(rec)
    if rec.get("korunsun"):
        return "korunan okuma (korunsun): kendiliğinden düzeltilmez, elle bakılmalı"
    if rec.get("denetlendi"):
        return "bu okuma zaten bir düzeltmenin sonucu: ikinci kez düzeltilmez"
    if key in audit["attempts"]:
        return "bu okuma için düzeltme hakkı kullanıldı"
    if audit["by_id"].get(lid, 0) >= MAX_CORRECTIONS_PER_ID:
        return f"bu ilan {MAX_CORRECTIONS_PER_ID} kez düzeltildi: daha fazlası denenmez"
    if halted:
        return HALTED
    if calls >= MAX_CORRECTIONS_PER_RUN:
        return f"bir çalıştırmada en çok {MAX_CORRECTIONS_PER_RUN} düzeltme yapılır"
    if month_spent(audit) + RESERVE_USD > AUDIT_MONTHLY_LIMIT_USD:
        return f"denetimin aylık sınırı ({AUDIT_MONTHLY_LIMIT_USD:.0f} $) doldu ya da bir çağrıya yer kalmadı ({month_spent(audit):.2f} $ harcandı)"
    if month_spent(reader) >= okuyucu.MONTHLY_LIMIT_USD or month_spent(reader) + RESERVE_USD > okuyucu.MONTHLY_LIMIT_USD:
        return f"okuyucunun aylık sınırı ({okuyucu.MONTHLY_LIMIT_USD:.0f} $) doldu ya da bir çağrıya yer kalmadı"
    return None


def correct(client, rec: dict, flags: list, audit: dict, reader: dict, engine, fetch, call):
    """Bir düzeltme denemesi. (yeni kayıt ya da None, neden). Hak çağrıdan önce yazılır; harcama iki sayaca da eklenir."""
    lid, key = rec["id"], attempt_key(rec)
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
        text = okuyucu.KEY.sub("[ANAHTAR]", f"{type(e).__name__}: {e}")[:300]
        print("  Düzeltme çağrısı hata verdi:", text)
        retry = audit.setdefault("gecici", {}).get(key, {}).get("sayi", 0)
        if unbilled(e) and retry < MAX_TRANSIENT_RETRIES:
            # Faturalanmadı: hak geri verilir, okuma sonraki çalıştırmada yeniden denenir (run: "ertelendi").
            audit["attempts"].pop(key, None)
            audit["by_id"][lid] = audit["by_id"].get(lid, 1) - 1
            if audit["by_id"][lid] <= 0:
                audit["by_id"].pop(lid)
            audit["gecici"][key] = {"sayi": retry + 1, "at": okuyucu.now_iso(), "hata": okuyucu.clean(text)[:200]}
            save_audit_state(audit)
            return None, TRANSIENT_ERROR
        audit["attempts"][key]["sonuc"] = "api_hatasi"
        save_audit_state(audit)
        return None, TRANSIENT_SPENT if unbilled(e) else API_ERROR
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
    new.pop("okuyucu_read_at", None)  # düzeltme yeni bir okumadır
    new.update({"result": result, "read_at": okuyucu.now_iso(), "model": msg.model, "reading": okuyucu.READING_VERSION,
                "schema": okuyucu.SCHEMA_VERSION, "denetlendi": True, "duzeltilen": [f["text"] for f in flags if f["level"] == ERROR]})
    # Yeni okuma da aynı iki denetimden geçmeli; geçemezse bir daha düzeltilmez, eskisi kalır. İnce satırlar (2026-12-17)
    # kabulü engellemez: ilan şart yazmıyorsa düzeltme de yazamaz; kabul edilen okumanın ince satırlarını run() korur.
    left = [f for f in rule_flags(new) if f["level"] == ERROR and f["code"] != "ince"]
    if left:
        return refuse("kural denetiminden geçmedi: " + left[0]["text"][:200])
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / f"{lid}.json"
        okuyucu.write_atomic(f, json.dumps(new, ensure_ascii=False))
        judged = judge_files(engine, [f])  # üst derece şartı da ilk denetimdeki gibi (bkz. DEGREES)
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


def run(dry: bool = False, everything: bool = False, today=None, engine=run_engine, fetch=fetch_documents, client_factory=make_client, call=call_claude,
        gate=None) -> dict:
    """Bir denetim turu. Deneme için motor, indirme, Claude ve kapı dışarıdan verilebilir. Özet sözlüğü döner.
    gate: (todo, today) → {kimlik: [işaret]}; verilmezse gerçek motorla çalışan turda kapi.py, sahte motorlu denemede boş."""
    today = today or tr_today()
    audit = load_audit_state()
    reader = okuyucu.load_state()
    on_portal = portal_ids()
    all_recs = readings()
    by_id = {rec["id"]: rec for _, rec in all_recs}
    unresolved = load_report()
    summary = {"new": 0, "flagged": 0, "calls": 0, "fixed": 0, "unresolved_new": [], "would_fix": [], "deferred": [], "guarded": []}

    def protect(f, rec: dict):
        """İnce okumanın korunması (guard_thin); hatası denetimi durdurmaz. Yazılan kayıt ya da None."""
        try:
            return guard_thin(f, rec)
        except Exception as e:  # noqa: BLE001 - yeni kuralın hatası öteki okumaları ve yüklemeyi durdurmaz
            print(f"    → ince okuma koruması yapılamadı: {type(e).__name__}: {e}"[:300])
            return None

    # Çözülemeyenler listesinden düşenler: okuması silinmiş ya da başvurusu bitmiş ilanlar.
    for lid in list(unresolved):
        if lid not in by_id or ended(by_id[lid], today, on_portal):
            unresolved.pop(lid)
    # Okuması kalmamış ilanların durum kaydı da silinir (dosya büyümesin). Harcama ve hak sayaçları kalır.
    for lid in [x for x in audit["audited"] if x not in by_id]:
        audit["audited"].pop(lid)

    def due(rec: dict) -> bool:
        done = audit["audited"].get(rec["id"], {})
        return done.get("read_at") != rec.get("read_at") or done.get("sonuc") == DEFERRED

    new = [(f, rec) for f, rec in all_recs if everything or due(rec)]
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
    judged = judge_as_read(engine, todo) if todo else {}
    if judged is None:
        # Motor yoksa yarım denetim yapılmaz ve hiçbir okuma "denetlendi" sayılmaz: jar gelince denetlenir. Masrafı yoktur.
        print("Motor denetimi çalıştırılamadı (denetim.jar ya da java yok): bu tur denetim yapılmadı")
        if not dry:
            # İnce okuma motor olmadan da telefona olduğu gibi gitmez (kural denetimi Claude'suz ve motorsuzdur). Okuma
            # "denetlendi" sayılmaz: motor gelince korunmuş hali denetlenir.
            for f, rec in todo:
                guarded = protect(f, rec)
                if guarded:
                    summary["guarded"].append(rec["id"])
                    print(f"İnce okuma korundu (motor yok): {rec['id']} | {rec.get('institution', '')} | {rec.get('title', '')}")
            if summary["guarded"]:
                okuyucu.save_state(reader)  # ai/liste.json yeni read_at'lerle
            save_report(unresolved)
        return summary

    if gate is None:
        gate = gate_flags if engine is run_engine else (lambda todo, today: {})
    gated = gate(todo, today) if todo else {}

    client, client_tried, calls, halted, transient = None, False, 0, False, False
    # Düzeltme okuyucunun modeli, talimatı ve şemasıyla gider. Okuyucu bu ayarı deneme isteğiyle (canary) henüz denemediyse
    # (yeni sürüm yeni kurulmuş) çağrı yapılmaz, okuma ertelenir: 11 Aralık'ta 3f77ce94'ün hakkı, okuyucunun kendi şeması
    # API'nin sınırını aştığı sırada yandı (2026-12-15).
    untested = reader.get("config") != okuyucu.config_key()
    for f, rec in todo:
        lid = rec["id"]
        name = f"{lid} | {rec.get('institution', '')} | {rec.get('title', '')}"
        flags = rule_flags(rec) + engine_flags(judged.get(lid)) + gated.get(lid, [])
        errors = [x for x in flags if x["level"] == ERROR]
        if rec.get("denetim_tamam"):
            # Elle bakılıp doğru bulunmuş okuma: işaretler yazılır ama sorun sayılmaz.
            errors = []
        mark = {"read_at": rec.get("read_at"), "at": okuyucu.now_iso(), "flags": [x["text"] for x in flags]}
        if not errors:
            mark["sonuc"] = WARNED if flags else CLEAN
            audit["audited"][lid] = mark
            whys = [w for code, w in (("sozluk", SOZLUK_WHY), ("kapi", KAPI_WHY)) if any(x["code"] == code for x in flags)]
            if whys:
                # Sözlükte karşılığı olmayan ad ya da telefonun görmediği şart (kapı): düzeltme çağrısı yapılmaz (Claude ilanın
                # yazımını değiştiremez), ilan çözülemeyenler listesine girer (bir kez e-posta); sözlük ya da kalıp büyüyüp
                # okuma çevrilince sonraki tur düşürür.
                if lid not in unresolved:
                    summary["unresolved_new"].append(lid)
                unresolved[lid] = {
                    "id": lid, "institution": rec.get("institution", ""), "title": rec.get("title", ""), "flags": [x["text"] for x in flags],
                    "first_seen": unresolved.get(lid, {}).get("first_seen") or okuyucu.now_iso(), "why": "; ".join(whys),
                }
            else:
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
        if why is None and untested:
            why = UNTESTED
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
                # Düzeltme de okuyucunun okuduğundan başlar (sözlük izleri olmadan); sonraki sözlük turu düzeltilmişi yeniden çevirir.
                fixed, why = correct(client, as_read(rec), flags, audit, reader, engine, fetch, call)
                if why == API_ERROR:
                    halted, why = True, "düzeltme çağrısı hata verdi (hak kullanıldı)"
                elif why == TRANSIENT_SPENT:
                    halted, transient = True, True
                    why = f"düzeltme çağrısı {MAX_TRANSIENT_RETRIES + 1}. kez geçici API hatası verdi (hak kullanıldı)"
                elif why == TRANSIENT_ERROR:
                    halted, transient = True, True
        if dry:
            print(f"    → düzeltilmeyecekti: {why}")
            if not rec.get("korunsun") and thin_rows(rec):
                print(f"    → {len(thin_rows(rec))} ince lise satırının öğrenim düzeyi boşaltılacaktı (kuru çalıştırma: yazılmadı)")
            continue
        if fixed is not None:
            okuyucu.write_atomic(f, json.dumps(fixed, ensure_ascii=False, indent=1))
            # Yeni read_at denetlenmiş olarak kaydedilir: düzeltilmiş okuma bir daha denetime de düzeltmeye de girmez.
            audit["audited"][lid] = {"read_at": fixed["read_at"], "at": okuyucu.now_iso(), "sonuc": FIXED, "flags": mark["flags"]}
            unresolved.pop(lid, None)
            summary["fixed"] += 1
            print(f"    → {why}")
        elif why == UNTESTED or (transient and why in (TRANSIENT_ERROR, HALTED)):
            # Geçici API hatası (bu okumada ya da bu çalıştırmada) ya da denenmemiş okuma ayarı: hak yanmadı, sonraki
            # çalıştırmada yeniden denetlenir. Çözülemeyenler listesine girmez (e-posta yok); denemeleri tükenirse eskisi gibi girer.
            later = why if why == UNTESTED else "geçici API hatası, hak yanmadı"
            mark.update({"sonuc": DEFERRED, "neden": f"{later}: sonraki çalıştırmada yeniden denenecek"})
            audit["audited"][lid] = mark
            summary["deferred"].append(lid)
            print(f"    → ertelendi: {later}; sonraki çalıştırmada yeniden denenecek")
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
        # Düzeltmeden sonra da (çözülemedi, ertelendi ya da düzeltilmiş ama hâlâ ince) ince okuma telefona olduğu gibi
        # gitmez: lise satırlarının öğrenim düzeyi boşaltılır (guard_thin). Korunmuş hal denetlenmiş sayılır (yeni read_at),
        # çözülemeyenler listesine girer (bir kez e-posta); ertelenmiş düzeltme bu okuma için bir daha denenmez (hakkı da
        # yanmamıştır).
        guarded = protect(f, fixed if fixed is not None else rec)
        if guarded:
            text = (f"ince okuma: {len(guarded['ince_korundu'])} lise kadrosunun öğrenim düzeyi boşaltıldı (yalnızca öğrenim düzeyi"
                    " okunmuştu); telefon \"Kısmen – Öğrenim şartı okunamadı\" der")
            reason = f"{why}; {text}" if why else text
            audit["audited"][lid] = {"read_at": guarded["read_at"], "at": okuyucu.now_iso(), "sonuc": UNRESOLVED, "flags": mark["flags"], "neden": reason}
            if lid in summary["deferred"]:
                summary["deferred"].remove(lid)
            if lid not in unresolved and lid not in summary["unresolved_new"]:
                summary["unresolved_new"].append(lid)
            unresolved[lid] = {
                "id": lid, "institution": rec.get("institution", ""), "title": rec.get("title", ""), "flags": mark["flags"],
                "first_seen": unresolved.get(lid, {}).get("first_seen") or okuyucu.now_iso(), "why": reason,
            }
            summary["guarded"].append(lid)
            print(f"    → {text}")
        save_audit_state(audit)

    if dry:
        print(f"Kuru çalıştırma: {summary['new']} okuma denetlendi, {summary['flagged']} işaretli, {len(summary['would_fix'])} düzeltme çağrısı yapılacaktı. Hiçbir dosya yazılmadı.")
        return summary
    save_audit_state(audit)
    if summary["fixed"] or summary["guarded"]:
        okuyucu.save_state(reader)  # ai/liste.json yeni read_at'lerle yenilenir: telefonlar düzeltilmiş okumayı indirir
    save_report(unresolved)
    if summary["new"] or summary["calls"]:
        later = f", {len(summary['deferred'])} ertelendi" if summary["deferred"] else ""
        print(f"Denetim: {summary['new']} yeni okuma, {summary['flagged']} işaretli, {summary['calls']} düzeltme çağrısı, {summary['fixed']} düzeltildi{later}, "
              f"{len(unresolved)} çözülemeyen. Denetimin bu ayki harcaması: {month_spent(audit):.2f} $ / {AUDIT_MONTHLY_LIMIT_USD:.0f} $")
    return summary


def dictionary_pass(dry: bool) -> list:
    """Sözlük kuralının turu (bkz. okuyucu.dictionary_pass); kuru çalıştırmada yalnızca söyler. Hatası denetimi durdurmaz."""
    try:
        import sozluk
        changed = sozluk.sweep(dry=dry)
        if changed and not dry:
            okuyucu.save_state(okuyucu.load_state())  # ai/liste.json yeni read_at'lerle
        if changed:
            print(f"Sözlük: {len(changed)} okuma {'çevrilecekti (kuru çalıştırma)' if dry else 'telefonun kelimelerine çevrildi'}")
        return changed
    except okuyucu.BozukDurum:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"Sözlük kuralı çalışmadı: {type(e).__name__}: {e}"[:200])
        return []


def stop_broken(e, live: bool) -> None:
    """Okunamayan durum dosyası (2026-12-15). Denetimin kendi dosyasıysa (ai/denetim_durum.json) canlı çalıştırmada
    okuyucununkiyle aynı yolla git'teki son sürümüyle onarılır (okuyucu.restore_state), ai/saglik.json'a "denetim" alanı
    yazılır ve bu tur durur; sonraki tur geri konan dosyayla sürer ve alanı siler (main). Onarılamazsa denetim, dosya elle
    düzeltilene kadar her turda açık bir hatayla durur. Okuyucunun dosyasıysa (ai/durum.json) onu okuyucu onarır ve
    sağlığını kendisi yazar: burada hiçbir şeye dokunulmaz, yalnızca söylenir. Okuyucu dosyayı bu çalıştırmada geri koyduysa
    denetim geri konan dosyayla çalışır (sarmalayıcı denetimi okuyucunun çıkış kodundan bağımsız başlatır)."""
    msg = str(e)
    own = e.path == state_path()
    if live and own:
        _, msg = okuyucu.restore_state(e)
    print("Denetim durduruldu:", msg)
    if live and own:
        okuyucu.note_health("denetim", f"Denetim durdu: {msg}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true", help="1-3. adımları çalıştırır, neyin düzeltileceğini yazar; Claude'a gitmez, dosya yazmaz")
    ap.add_argument("--hepsi", action="store_true", help="yalnızca --kuru ile: durumu yok sayıp bütün okumaları denetler")
    a = ap.parse_args()
    try:
        # Sözlük kuralı (sozluk.py): okumalar denetimden önce ve düzeltmelerden sonra telefonun kelimelerine çevrilir.
        dictionary_pass(a.kuru)
        run(dry=a.kuru, everything=a.kuru and a.hepsi)
        if not a.kuru:
            dictionary_pass(False)
            okuyucu.note_health("denetim", "")  # denetim yeniden çalışıyor: eski "durdu" kaydı silinir
    except okuyucu.BozukDurum as e:
        stop_broken(e, live=not a.kuru)
    except Exception as e:  # denetimin hatası okuma işini (yapay_zeka.sh) durdurmaz; iletide anahtar yer almaz
        print("Denetim yarıda kaldı:", okuyucu.KEY.sub("[ANAHTAR]", f"{type(e).__name__}: {e}")[:300])


if __name__ == "__main__":
    main()
