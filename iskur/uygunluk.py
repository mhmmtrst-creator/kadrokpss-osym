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
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OKUMA = ROOT / "ai" / "iskur" / "okuma"

UYGUNLUK = True         # açıldı 2026-12-19 (kullanıcı: "Evet, aç"). False: liste eskisi gibi yazılır, ek istek ve okuma harcaması olmaz
CELISKI = True          # 2026-12-20 (sahte ilan B3): kendi içinde çelişkili ilanın satırına "kontrol" kodu. False: liste bugünkü gibi
KURALLAR = ROOT / "ai" / "iskur" / "kural"  # kural dilinin yanıtları (yapay_zeka/kural.py; anahtarı da orada: KURAL)
MAX_READS = 12          # bir çalıştırmada en çok bu kadar yeni okuma
MAX_RULES = 4           # bir çalıştırmada en çok bu kadar kural okuması
RULE_SECONDS = 150      # bir kural okuması için kalması gereken süre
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


# Öğrenimin üst sınırı: "en fazla lise mezunu", "en çok 2 yıllık yüksekokul". Yaş, boy ve süre cümlesi ("en fazla 40 yaşında")
# öğrenim sınırı değildir: önceden öyle sanılıyor, öğrenim düzeltmeleri atlanıyordu (2026-12-21).
CEILING = re.compile(r"en\s+(?:fazla|çok)\s+(?:(?:\d+|iki|dört|beş|sekiz)\s+yıllık\s+)?(?:[^\W\d_]+\s+){0,2}?"
                     r"(?:ilk\s?okul|ilk\s?öğretim|orta\s?okul|orta\s?öğretim|lise|ön\s?lisans|lisans|yüksek\s?okul|fakülte|üniversite)")


def low(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def with_limit(rec: dict, j: dict) -> dict:
    """e-Şube'nin 'en çok öğrenim' alanı metinde cümle olarak geçmiyorsa cümlesi eklenir (üst öğrenim mezunu başvuramaz)."""
    hi = LEVEL.get(j.get("maxEducation") or "")
    posts = (rec.get("result") or {}).get("positions") or []
    if hi not in NAME or len(posts) != 1:
        return rec
    said = any(CEILING.search(low(s)) for s in posts[0].get("other_conditions") or [] if isinstance(s, str))
    if not said:
        posts[0]["other_conditions"] = [f"En fazla {NAME[hi]} mezunu olmak; daha üst öğrenim mezunları başvuramaz."] + \
            list(posts[0].get("other_conditions") or [])
    return rec


FLOOR = re.compile(r"(?:en\s+az|asgari|en\s+düşük)\s+(?:(?:beş|5|sekiz|8)\s+yıllık\s+)?(?:ilk\s?okul|ilk\s?öğretim|orta\s?okul|okur\s*-?\s*yazar)"
                   r"|(?:ilk\s?okul|ilk\s?öğretim|orta\s?okul)\w*\s+(?:mezun\w*\s+)?ve\s+(?:üzeri|üstü)|öğrenim\s+şartı\s+aranma")


def with_floor(rec: dict, j: dict) -> dict:
    """'En az ilkokul / ilköğretim / ortaokul mezunu' (Sağlık Bakanlığı temizlik görevlisi, 2026-12-21): şemada ilköğretim yok,
    okuyucu öğrenimi boş bırakıyor, telefon herkese 'öğrenim okunamadı' diyordu. Üst sınır yoksa (e-Şube'nin 'en çok öğrenim'i
    ya da 'en fazla' cümlesi) lise, ön lisans ve lisans mezunları başvurabilir; bölüm aranmaz."""
    posts = (rec.get("result") or {}).get("positions") or []
    if len(posts) != 1 or posts[0].get("education"):
        return rec
    said = [s for s in posts[0].get("other_conditions") or [] if isinstance(s, str)] + [j.get("specialTerms") or ""]
    texts = [low(s) for s in said]
    # Metin öğrenimden hiç söz etmiyorsa e-Şube'nin "en az öğrenim: İlköğretim" alanı yeter.
    field = j.get("minEducation") == "İlköğretim" and not any("mezun" in s or "öğrenim" in s for s in texts)
    if not (field or any(FLOOR.search(s) for s in texts)) or any(CEILING.search(s) for s in texts):
        return rec
    hi = LEVEL.get(j.get("maxEducation") or "", 3)
    levels = [e for e, lv in (("ORTAOGRETIM", 1), ("ONLISANS", 2), ("LISANS", 3)) if lv <= hi]
    if levels:
        posts[0]["education"] = levels
        posts[0]["any_department"] = True
        # Okuyucunun kendine notu ("…; ilköğretim düzeyi olduğundan öğrenim düzeyi alanı boş bırakıldı") adayın göreceği cümlede kalmasın.
        posts[0]["other_conditions"] = [re.sub(r"\s*[;,]\s*[^;.]*boş\s+bırakıl[^;.]*", "", s) if isinstance(s, str) else s
                                         for s in posts[0].get("other_conditions") or []]
    return rec


KPSS_OF = {"ORTAOGRETIM": "P94", "ONLISANS": "P93", "LISANS": "P3", "YUKSEK_LISANS": "P3", "DOKTORA": "P3"}


def with_kpss(rec: dict, j: dict) -> dict:
    """KPSS sıralamasıyla alımda e-Şube puan türünü yazmıyorsa: işçi alım yönetmeliği gereği ortaöğretim P94, ön lisans P93,
    lisans P3. Öğrenim düzeyi okunamadıysa dokunulmaz (telefon 'kontrol edin' der). Saklanan okuma değişmez: kopyası döner.
    Engelli alımının puanı EKPSS'dir: tür boş kalır. Telefon "EKPSSP2"yi KPSS P2 sayıp EKPSS puanı olan adayı eliyor, tür boşken EKPSS
    puanını kendisi karşılaştırıyor (Kayseri Karayolları 9942580, 2026-12-25)."""
    posts = (rec.get("result") or {}).get("positions") or []
    if len(posts) == 1 and "ekpss" in low(" ".join(s for s in [*(posts[0].get("other_conditions") or []), *(rec["result"].get("general_conditions") or [])] if isinstance(s, str))) \
            and (j.get("kind") == "DISABLED" or any("EKPSS" in str(t) for t in posts[0].get("kpss_types") or [])):
        if posts[0].get("kpss_types"):
            rec = json.loads(json.dumps(rec))
            rec["result"]["positions"][0]["kpss_types"] = []
        return rec
    if j.get("method") != "KPSS" or len(posts) != 1 or posts[0].get("kpss_types"):
        return rec
    levels = posts[0].get("education") or []
    if not levels or any(e not in KPSS_OF for e in levels):
        return rec
    types = list(dict.fromkeys(KPSS_OF[e] for e in levels))
    rec = json.loads(json.dumps(rec))
    p = rec["result"]["positions"][0]
    p["kpss_types"] = types
    # Türü ilan değil öğrenim düzeyi söylüyor. e-Şube "en az ortaöğretim" deyip üst sınır koymuyorsa kadro üst mezuna açıktır:
    # cümlesi yazılmazsa yalnız P94 isteyen kadro sayılıp kapanırdı (kalip.closed_to_higher).
    lo = LEVEL.get(j.get("minEducation") or "")
    if lo in (1, 2) and not j.get("maxEducation") and not any("en az" in low(s) for s in p.get("other_conditions") or [] if isinstance(s, str)):
        p["other_conditions"] = [f"En az {NAME[lo]} mezunu olmak."] + list(p.get("other_conditions") or [])
    return rec


# ---------------------------------------------------------------- kendi içinde çelişkili ilan (2026-12-20, sahte ilan B3)
# e-Şube "önlisans-lisans" der, özel şartlar "Ön lisans ve lisans mezunları başvuramaz" der: okuyucu ikisini de yazar, telefon
# ön lisanslıya Tam Uygun diyordu. Böyle satıra "kontrol" kodu eklenir (kimse Tam Uygun olmaz, telefon "İlandan kontrol edin").

RANK = {**LEVEL, "Yüksek Lisans": 4, "Doktora": 5}     # e-Şube'nin öğrenim adları; bilinmeyen ad sayılmaz
LEVEL_WORD = {0: "ilköğretim", 1: "ortaöğretim (lise)", 2: "ön lisans", 3: "lisans", 4: "yüksek lisans", 5: "doktora"}
# Cümlenin öznesindeki öğrenim adları sırayla "§n" olur ("ön lisans" "lisans"tan, "meslek lisesi" "lise"den önce).
_TOKENS = ((r"yüksek\s*-?\s*lisans\w*", "§4"), (r"(?:ön\s*-?\s*lisans|meslek\s+yüksek\s*okul)\w*", "§2"), (r"doktora\w*", "§5"),
           (r"lisans\w*", "§3"), (r"(?:ortaöğretim|meslek\s+lise|lise)\w*", "§1"), (r"(?:ilköğretim|ilkokul|ortaokul)\w*", "§0"),
           (r"(?:üniversite|yükseköğretim|yükseköğrenim|yüksek\s+öğretim|yüksek\s+öğrenim)\w*", "§u"))
_UP = re.compile(r"§([0-5])\s+(?:mezun\w*\s+)?(?:ve|veya|ya\s+da)\s+(?:daha\s+)?(?:üzeri|üstü|yukarı\w*)")
# "… mezunları başvuramaz" ve aynı anlamdakiler; arada yalnızca bu sözcükler olabilir ("olmayanlar", "dışındakiler" değil).
_BARS = re.compile(r"mezun(?:u|ları|lar|ların|larının|unun)?\s+(?:(?:olan|olanlar|olanların|adaylar|adayların|kişiler|kişilerin|bu|"
                   r"ilana|ilanımıza|alıma|da|de)\s+){0,3}(?:başvuramaz|başvuramayacak\w*|başvur\w*\s+(?:yapamaz|yapamayacak\w*|"
                   r"bulunamaz|bulunamayacak\w*|kabul\s+edilme\w*|geçersiz\w*)|müracaat\w*\s+(?:edemez|edemeyecek\w*|kabul\s+edilme\w*)|"
                   r"alınmaz|alınmayacak\w*)|mezunu?\s+olmamak")
# Öznenin başı: cümle başı, noktalama, önceki şartın fiili, önceki "mezun…" ya da "öğrenci" sözcüğü ("lisans programında
# kayıtlı öğrenci ve yükseköğretim mezunu olmamak": öznede yalnızca "yükseköğretim").
_HEAD = re.compile(r".*(?:[.;:!?]|(?<!\w)(?:olmak|olup|olması|mezun\w*|öğrenci\w*|ancak|fakat|ise)(?!\w))", re.S)
# Okuyucunun notunda "sayfa kendi içinde çelişkili" sözü; olumsuzu ("çelişki yok", "çelişmiyor") sayılmaz.
_CLASH = re.compile(r"(?<!\w)(?:çeliş(?!m(?:iyor|ez|eme|eye|edi))\w*|tutarsız\w*|uyuşm(?:uyor|az|ayan|amakta)\w*|uyumsuz\w*|"
                    r"bağdaşm(?:ıyor|az|ayan|amakta)\w*|örtüşm(?:üyor|ez|eyen|emekte)\w*)")
_NOT = re.compile(r"^\s*(?:\w+\s+){0,2}?(?:yok|yoktur|bulunm\w*|görülm\w*|değil\w*|olmadı\w*|olmayan\w*|tespit\s+edilme\w*|"
                  r"saptanma\w*|rastlanma\w*|olmadan|içerm(?:ez|iyor|emekte)\w*)(?!\w)")
# Çelişkinin bir şart üstüne olduğu: aynı cümlede bu sözcüklerden biri ("belge" sayılmaz: notlarda "belgede" = metinde).
_ABOUT = re.compile(r"(?<!\w)(?:öğrenim|eğitim|mezun|düzey|ortaöğretim|lise|lisans|ön\s*lisans|önlisans|bölüm|program|alan|yaş|"
                    r"cinsiyet|kadın|erkek|deneyim|tecrübe|ehliyet|sürücü|sertifika|kpss|puan|şart|koşul|nitelik|başvur|aran)")
CHECK_NOTE = ("İlanın şartları kendi içinde çelişkili görünüyor; hangisinin geçerli olduğunu ilanın kendisinden ya da "
              "İŞKUR'dan kontrol edin.")


def _low(s: str) -> str:
    return (s or "").replace("I", "ı").replace("İ", "i").lower()


def barred_levels(sentence: str) -> set:
    """Cümlenin "… mezunları başvuramaz" (ya da aynı anlamda) diyerek dışladığı öğrenim düzeyleri (0 ilköğretim … 5 doktora).
    Yalnızca adıyla anılan düzeyler: "daha üst öğrenim mezunları başvuramaz" hiçbir düzey vermez (üst sınır ayrıca kodlanır)."""
    t = _low(sentence)
    for pattern, mark in _TOKENS:
        t = re.sub(rf"(?<!\w){pattern}", f" {mark} ", t)
    out: set = set()
    for m in _BARS.finditer(t):
        head = _HEAD.match(t[:m.start()])
        subject = t[head.end() if head else 0:m.start()]
        for lv in re.findall(r"§([0-5u])", subject):
            out |= {2, 3, 4, 5} if lv == "u" else {int(lv)}
        for lv in _UP.findall(subject):
            out |= set(range(int(lv), 6))
    return out


def asked_levels(j: dict) -> set:
    """e-Şube'nin bu ilan için aradığı öğrenim düzeyleri: en az – en çok aralığı (biri yoksa bilineni) ve bölüm tablosunun
    düzeyleri. Yalnızca okuma metnine (document) giren alanlar: aynı okumayı paylaşan ilanların hepsinde aynıdır."""
    lo, hi = RANK.get(j.get("minEducation") or ""), RANK.get(j.get("maxEducation") or "")
    out = set(range(lo, hi + 1)) if lo is not None and hi is not None else {x for x in (lo, hi) if x is not None}
    for p in j.get("programs") or []:
        if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"].strip() and isinstance(p.get("level"), str):
            if p["level"].strip() in RANK:
                out.add(RANK[p["level"].strip()])
    return out


def clash_note(notes) -> bool:
    """Okuyucunun notu sayfanın bir şart üstünde kendi içinde çeliştiğini söylüyor mu (aynı cümlede şart sözcüğüyle)."""
    for s in re.split(r"(?<=[.!?])\s+", _low(notes if isinstance(notes, str) else "")):
        for m in _CLASH.finditer(s):
            # Okuyucunun kendi şemasından söz eden notu ("ilköğretim şemayla uyuşmuyor") ilanın çelişkisi değildir.
            if not _NOT.match(s[m.end():]) and _ABOUT.search(s) and not re.search(r"şema|other_conditions|education", s):
                return True
    return False


def clash(rec: dict, j: dict) -> str | None:
    """Kendi içinde çelişkili ilanın "kontrol" cümlesi, yoksa None. (b) Özel şartlardaki "… mezunları başvuramaz" cümlesi
    e-Şube'nin aradığı bir düzeyi dışlıyor; (a) okuyucunun notu sayfanın bir şart üstünde çeliştiğini söylüyor."""
    asked = asked_levels(j)
    if asked:
        terms = " ".join((j.get("specialTerms") or "").split())          # okuma metnindeki gibi
        for s in re.split(r"(?<=[.;])\s+", terms):
            if barred_levels(s) & asked:
                lo, hi = min(asked), max(asked)
                span = LEVEL_WORD[lo] if lo == hi else f"{LEVEL_WORD[lo]}–{LEVEL_WORD[hi]}"
                quote = re.sub(r"^\(?[0-9]+\s*[-.)]+\s*", "", s).strip()
                quote = quote if len(quote) <= 120 else quote[:119].rstrip() + "…"
                return (f"İlan kendi içinde çelişkili: e-Şube'deki öğrenim alanı {span} diyor, özel şartlarda ise “{quote}” "
                        f"yazıyor. Hangisinin geçerli olduğunu İŞKUR'dan ya da işverenden öğrenin.")[:300]
    if clash_note((rec.get("result") or {}).get("notes")):
        return CHECK_NOTE
    return None


def with_check(rec: dict, j: dict) -> dict:
    """Kendi içinde çelişkili ilanın tek satırına "kontrol" kodu (kapının kontrol koduyla aynı biçim: {"tur", "metin"}).
    Saklanan okuma değişmez: kopyası döner. CELISKI kapalıyken okuma olduğu gibi döner."""
    posts = (rec.get("result") or {}).get("positions") or []
    if not CELISKI or len(posts) != 1 or not isinstance(posts[0], dict):
        return rec
    why = clash(rec, j)
    entry = {"tur": "kontrol", "metin": why}
    if not why or entry in (posts[0].get("kod") or []):
        return rec
    rec = json.loads(json.dumps(rec))
    p = rec["result"]["positions"][0]
    p["kod"] = list(p.get("kod") or []) + [entry]
    return rec


def with_later_rules(rec: dict, answer: dict) -> dict:
    """Kuralları bağlanan okumaya, onları okumayan telefonlar için iki kalıp kuralı (kalip.py 12 ve 13, 2026-12-25): olağan askerlik
    şartı "Yapmadım" diyen erkeği düşürmez; yalnız P94 / P93 isteyen kadro üst öğrenim mezununa kapalıdır (kod dili; tür ancak
    with_kpss'ten sonra bellidir). İkisi de yalnızca kural okuması (answer) aynı şeyi söylüyorsa çalışır."""
    _, kod, _, sozluk = _tools()
    import kural
    kalip, seen = sozluk.kalip, kural.witness(rec, answer)
    if not seen:
        return rec
    out = json.loads(json.dumps(rec))
    if kalip.KALIP and seen.usual_service(kalip.asks_service(out["result"])):
        kalip.service_rule(out["result"])
    for i, p in enumerate(out["result"]["positions"]):
        taken, entries = kod.with_level(p, p.get("kodlu") or [], p.get("kod") or [], i, seen)
        if taken != (p.get("kodlu") or []):
            p["kodlu"], p["kod"] = taken, entries
    return out if out != rec else rec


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


class RuleReader:
    """Kural dilinin İŞKUR okuması (2026-12-23, kullanıcının isteği: "işkur akademi memur hepsi için"): aynı ilan metni kural.py'nin
    talimatıyla ikinci kez okunur. Harcama kural işinin kendi aylık sınırındadır (kural_is.py)."""

    def __init__(self):
        _tools()
        import kural, kural_is, okuyucu  # noqa: E401
        self.k, self.s, self.o, self.client = kural, kural_is, okuyucu, None

    def __call__(self, j: dict, rec: dict) -> dict:
        state = self.s.load_state()
        month = self.o.month()
        if state["spent"].get(month, 0.0) >= self.s.MONTHLY_LIMIT_USD:
            raise Budget("kural işinin bu ayki harcama sınırı doldu")
        if self.client is None:
            import anthropic
            m = self.o.KEY.search((Path.home() / ".kadrokpss" / "anthropic_api_key.txt").read_text(encoding="utf-8", errors="replace"))
            if not m:
                raise IOError("anahtar okunamadı")
            self.client = anthropic.Anthropic(api_key=m.group(0), max_retries=1, timeout=RULE_SECONDS - 10.0)
        p = self.k.request_params(rec, [{"type": "text", "text": document(j)}])
        p["max_tokens"] = 16000
        msg = self.client.messages.create(**p)
        paid = self.s.cost(msg.model, msg.usage) / self.o.BATCH_DISCOUNT  # toplu iş değil: tam fiyat
        state = self.s.load_state()
        state["spent"][month] = round(state["spent"].get(month, 0.0) + paid, 4)
        self.s.save_state(state)
        if msg.stop_reason != "end_turn":
            raise ValueError(f"yanıt yarım: {msg.stop_reason}")
        return {"imza": self.k.fingerprint(rec), "model": msg.model, "okundu": self.o.now_iso(), "maliyet": round(paid, 4),
                "yanit": json.loads(next(x.text for x in msg.content if x.type == "text"))}


def ruled(rec: dict, answer: dict | None) -> dict:
    """Okumanın kurallı kopyası; yanıt yoksa, başka bir kadro satırı içinse ya da ilk okumadan ayrılıyorsa okumanın kendisi."""
    _tools()
    import kural, kural_is, sozluk  # noqa: E401
    d, _why = sozluk.load()
    return kural_is.bound(rec, answer, d, sozluk.twins())[0]


def with_answer(rec: dict, k: str, store: Path | None = None) -> dict:
    """Okumaya ai/iskur/kural'daki yanıtı bağlar: ek.py'nin elle denetlenmiş okumaları listeye apply'dan sonra girer. Hiçbir şey
    okutmaz; kapalıysa, yanıt yoksa ya da bağlanamazsa okumanın kendisi döner."""
    _tools()
    import kural
    path = (store or KURALLAR) / f"{k}.json"
    if not kural.KURAL or not path.exists():
        return rec
    try:
        a = json.loads(path.read_text(encoding="utf-8"))
        return with_later_rules(ruled(rec, a), a) if a.get("yanit") else rec
    except Exception as e:  # noqa: BLE001 - kuralı yazılamayan ilan bugünkü gibi yayımlanır
        if type(e).__name__ == "TimeUp":  # oku.py'nin süre alarmı: çalıştırma biter
            raise
        return rec


def with_rules(doc: dict, *, left=lambda: 1e9, reader=None, store: Path | None = None, log=print) -> int:
    """doc["readings"] okumalarına kuralları bağlar; kuralı olmayanı MAX_RULES kadar okutur. Kapalıyken hiçbir şey yapmaz.
    Yayındaki listeyi hiçbir hata durdurmaz: kuralı yazılamayan ilan bugünkü gibi okunur."""
    _tools()
    import kural
    if not kural.KURAL:
        return 0
    store = store or KURALLAR
    import ek
    held = ek.load(dt.datetime.now(dt.timezone.utc))["ustun"]   # ekin şartlarıyla yayımlanan ilanın kendi okuması listede görünmez
    first: dict = {}
    for j in sorted(doc["jobs"], key=lambda x: (x.get("deadline") or "9999", x["id"])):
        # Engelli ilanı EKPSS ile eski yolundan okunur (telefon da öyle yapar).
        if j.get("reading") in doc["readings"] and j.get("kind") != "DISABLED" and j["id"] not in held:
            first.setdefault(j["reading"], j)
    made = 0
    for k, j in first.items():
        rec = doc["readings"][k]
        if clash(rec, j):       # çelişkili ilan "kontrol" koduyla eski yolundan okunur
            continue
        path = store / f"{k}.json"
        try:
            a = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            if a is None or a.get("imza") != kural.fingerprint(rec):
                if made >= MAX_RULES or left() < RULE_SECONDS:
                    continue
                made += 1
                reader = reader or RuleReader()
                store.mkdir(parents=True, exist_ok=True)
                try:
                    a = reader(j, rec)
                except ValueError as e:     # yanıt geldi (parası ödendi) ama kullanılamıyor: her çalıştırmada yeniden sorulmaz
                    a = {"imza": kural.fingerprint(rec), "okunamadi": str(e)[:120]}
                path.write_text(json.dumps(a, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            if a.get("yanit"):
                doc["readings"][k] = with_later_rules(ruled(rec, a), a)
        except Budget as e:
            log(f"uygunluk: {e}")
            made = MAX_RULES
        except Exception as e:  # noqa: BLE001 - kural yazılamadıysa ilan kuralsız kalır, sonraki çalıştırmada yeniden denenir
            if type(e).__name__ == "TimeUp":  # oku.py'nin süre alarmı: çalıştırma biter
                raise
            log(f"uygunluk: {k} kuralı yazılamadı ({type(e).__name__})")
    return made


def finish(rec: dict, j: dict, today: dt.date, gate=None) -> dict | None:
    """Ham okumadan yayımlanacak okuma: tek kadro değilse None. Sözlük + kalıp + kod çevirisi (İŞKUR okumalarını yalnızca kodları
    bilen sürümler okur: kodlar hep yazılır); kapının gördüğü eksik 'kontrol' koduna dönüşür (kimse Tam Uygun olmaz)."""
    kapi, kod, _, sozluk = _tools()
    posts = (rec.get("result") or {}).get("positions")
    if not isinstance(posts, list) or len(posts) != 1 or (rec.get("result") or {}).get("academic"):
        return None
    rec = with_limit(with_floor(json.loads(json.dumps(rec)), j), j)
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
                if type(e).__name__ == "TimeUp":  # oku.py'nin süre alarmı: çalıştırma biter
                    raise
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
        readings[k] = with_check(with_kpss(rec, j), j)
        j["reading"] = k
    doc["readings"] = readings
    with_rules(doc, left=left, log=log)
    return {"okunan": made, "bekleyen": waiting, "tur": sum(1 for j in doc["jobs"] if j.get("kind"))}


def strip(doc: dict) -> None:
    """Kapalıyken: ilanlarda ek anahtar kalmaz."""
    for j in doc["jobs"]:
        for k in EXTRA:
            j[k] = None
    doc.pop("readings", None)
