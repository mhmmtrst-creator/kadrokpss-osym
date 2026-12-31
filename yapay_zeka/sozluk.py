"""Sözlük kuralı (2026-12-17): okumanın bölüm ve lise alanı adları telefonun bildiği kelimelere çevrilir.

Okuma ilanın kendi yazımını taşır ("Petrol ve Doğal Gaz Mühendisliği", "Adalet ön lisans programı"); telefonun motoru bir
listedeki adı yalnızca kendi bölüm seçicisindeki programla birebir eşler (Matcher.deptFit, listed). Tutmayan ad "ölü"dür: o
satırda adı tutmayan bölümün mezunu "Uygun Değil" görür. Bu kural, okuma yayımlanmadan önce her ilan adını şuna bakarak çevirir:

1. Telefonun sözlüğü (sozluk/telefon-sozlugu.json): motorun kendisinden üretilir (kmp core SozlukDiagTest), elle yazılmaz.
   Ad, düzeyinin sözlüğünde motorun kuralıyla (listed_name) aynen varsa yazıldığı gibi kalır.
2. Eş anlamlar (sozluk/es-anlam.json, elle düzenlenir): ilan yazımı → telefon kelimeleri ("karsilik"), "oldugu_gibi" (motor bu
   yazımı kendi kuralıyla anlıyor: fakülte adı, lise alanı …), "karsilik_yazim" (yalnızca fakülte olabilen ad → motorun fakülte
   yoluyla kabul ettiği yazım; telefon sözlüğünün parmak izine bağlı) ya da "belirsiz" (bilerek çevrilmedi). Her girdinin kaynağı
   ve elle yazılanın gerekçesi ("not") var.
3. Hiçbiri tutmuyorsa ad çevrilemez: o SATIR telefonun "Kısmen – … kontrol edin" dediği biçime düşer, hiçbir ad uydurulmaz ve
   satırın bir kısmı bırakılmaz (yarım liste uygun kişiyi "Uygun Değil" yapar):
   - lise kabul etmeyen satır: bölüm listesi ve bölüme göre puan türü boşalır, düzey kalır → "Bölüm şartı okunamadı" (%85);
   - lise kabul eden satır: öğrenim düzeyi de boşalır (yalnız bölümü boşaltmak lise mezununa "Tam Uygun" derdi) →
     "Öğrenim şartı okunamadı" (%85).
   İlanın kendi yazımı "*_ilan" alanlarında kalır (eski uygulamalar bilmediği alanı okumaz); denetim ilanı bir kez e-postayla
   bildirir (denetim.rule_flags "sozluk"). Sözlüğe girdi eklenince bir sonraki turda okuma ilan yazımından yeniden çevrilir.

Çeviri her zaman ilanın kendi yazımından (varsa "*_ilan", yoksa okumanın kendisi) başlar: aynı sözlükle ikinci tur hiçbir şey
değiştirmez. Akademik okumalara dokunulmaz. Korunan (korunsun) ve elle onaylanmış (denetim_tamam) okumalarda yalnızca adı
sözlükle çevrilen satır değişir (2026-12-18: TPAO'nun korunan beş okumasında "Kimya/Kimya Teknolojisi" çevrilmediği için ön lisans
Kimya mezunu "Uygun Değil" görüyordu): geri dönüş yapılmaz, belge cümlesi eklenmez, çevrilemeyen satıra işaret konmaz; çevrilecek
ad yoksa okuma hiç yazılmaz. Değişen okuma yeni read_at
alır (telefonlar yeniden indirir); ai/liste.json'u çağıran yazar (okuyucu.save_state). Kapatmak için SOZLUK = False.

Kalıp çevirisi (kalip.py, 2026-12-19) aynı turda, sözlükten sonra çalışır: telefonun serbest cümleden okuduğu dört şart
(ikamet, üst öğrenim yasağı, KPSS'siz kadro, adı bilinmeyen sertifika) telefonun tanıdığı kalıba çevrilir; "… alanı
(herhangi bir dalı)" diye yazılmış lise alanı da ad çözümünde telefonun alan adına iner. Değişen kadronun ilandaki cümleleri
other_conditions_ilan'da, genel şartların ilandaki hali okumanın işaretinde (genel_ilan) kalır. Kapatmak için kalip.KALIP = False.
"""
import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kalip  # noqa: E402
import okuyucu  # noqa: E402

SOZLUK = True
# Çevrilemeyen satırı "Kısmen – kontrol edin" biçimine düşürme (fallen_post). 2026-12-18'de, kurulumdan bir saat sonra
# KAPATILDI: cihazda görüldü ki (1) boşalan ön lisans/lise satırı, düzeyi daha yüksek olan herkese bölümü ne olursa olsun
# "%90 Kısmen – üst öğrenimle başvuru" diyor (petrol mühendisine "Sağlık Teknikeri"), (2) düşen 83 satırın 75'inde telefonun
# tanıdığı adlar da vardı: o bölümlerin mezunları kesin eşleşmeyi kaybedip "Kısmen"e iniyordu. Kapalıyken çevrilemeyen satır
# ilanda yazdığı gibi kalır ve işaretlenir ("yapilamadi": "kapali"); bütün adları çözülen satırlar çevrilmeye devam eder.
GERI_DONUS = False
DIR = Path(__file__).resolve().parent / "sozluk"
VOCAB_FILE = DIR / "telefon-sozlugu.json"
TWIN_FILE = VOCAB_FILE.with_name("ikiz-adlar.json")  # aynı programın telefondaki iki yazılışı (with_twins)
DICT_FILE = DIR / "es-anlam.json"

# Okumanın öğrenim düzeyi → telefon sözlüğünün bölümü (yüksek lisans ve doktora lisans programlarıyla seçilir).
GROUP = {"ORTAOGRETIM": "LISE", "ONLISANS": "ONLISANS", "LISANS": "LISANS", "YUKSEK_LISANS": "LISANS", "DOKTORA": "LISANS"}
GROUPS = ("LISE", "ONLISANS", "LISANS")
# Lise alanı/dalı kalemi (EligibilityAnalyzer.liseAlan): lise kabul eden satırda telefon onu yalnızca lise mezununa uygular.
LISE_ITEM = re.compile(r"ALANI|DALI|DAL YOK")
# Yayındaki motorun lise satırı okuması (EligibilityAnalyzer.forPosition highSchoolLines, HighSchools.lines): birden çok kalemli
# listede ayraçlı ya da ALANI/DALI/DAL YOK yazılı kalem varsa lise şartı YALNIZCA onlardır (öbür kalemler liseye sayılmaz); tek
# kalemli satırda kalem, satır yalnızca lise ise ya da adında lise sözcüğü geçiyorsa lise şartıdır; "herhangi bir alan" sayılmaz.
LISE_LIKE = re.compile(r"ALANI|DALI|DAL YOK|\(")
LISE_MARKER = re.compile(r"(?<![a-z])lise|ortaogretim|mesleki ve teknik|cok programli|mesleki egitim merkez|meslek egitim merkez|"
                         r"ciraklik egitim merkez|(?<![a-z])mesem(?![a-z])")
ANY_FIELD = re.compile(r"herhangi bir|tum (alan|bolum|dal)|alan (sarti )?aranmaz|bolum (sarti )?aranmaz")
# Telefonun tanımadığı ve uyarı da vermediği belge cümlesinin yerine eklenen cümle: yayındaki motor onu "uygulamanın bilmediği
# belge" sayar (ExtractionAudit.unknownDocumentPhrase) ve satırı "Bu kadro belge istiyor" (Kısmen) diye işaretler.
BELGE_GERI = "Belge: İlanın istediği belge (adı uygulamanın listesinde yok), resmî ilandan kontrol edin"
# Telefon tek kalemli bölüm şartını virgülden, "veya"dan böler (DocumentRequirementParser.departmentItems).
SPLITS = re.compile(r",|;|\s+veya\s+|\s+ya\s+da\s+", re.I)
_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_BRACKET = re.compile(r"\([^)]*\)")
_NONWORD = re.compile(r"[^a-z0-9]+")


def fold(s: str) -> str:
    """TrText.fold: Türkçe küçük harf, sonra çğıöşüâîû → cgiosuaiu."""
    return (s or "").replace("İ", "i").replace("I", "ı").lower().translate(_FOLD)


def lise_lines(items, levels) -> set:
    """Satırın lise şartı sayılan kalemleri (yayındaki motorun kuralıyla; bkz. LISE_LIKE)."""
    items = [x for x in items or [] if isinstance(x, str) and x.strip()]
    if "ORTAOGRETIM" not in (levels or []) or not items:
        return set()
    if len(items) >= 2:
        cand = [x for x in items if LISE_LIKE.search(x)] or items
        return {x for x in cand if not ANY_FIELD.search(fold(x))}
    x = items[0]
    only = all(lv == "ORTAOGRETIM" for lv in levels)
    return {x} if not ANY_FIELD.search(fold(x)) and (only or LISE_MARKER.search(fold(x))) else set()


def listed_name(s: str) -> str:
    """Matcher.listedName: katlanır, ayraç içi ve noktalama düşer, "ve" sayılmaz."""
    return " ".join(w for w in _NONWORD.split(fold(_BRACKET.sub(" ", s or ""))) if w and w != "ve")


def key(s: str) -> str:
    """Eş anlam sözlüğünün anahtarı: katlanmış sözcükler (ayraç içi ve "ve" kalır: lise dalı ayraçta yazılır)."""
    return " ".join(w for w in _NONWORD.split(fold(s)) if w)


FACULTY = re.compile(r"^[^,;/()]*\w\s+fak[üu]lte(?:si|leri)(?:nin)?\s+(\S.*?)(?:\s+(?:b[öo]l[üu]m[üu]|program[ıi]))?$", re.IGNORECASE)


def after_faculty(name: str) -> str:
    """"Mühendislik Fakültesi Makina Mühendisliği" → "Makina Mühendisliği" (TİKA, 2026-12-31). Fakültenin adı yoksa ("Fakültelerin ilgili bölümü")
    ya da yalnız fakülte yazıyorsa boş."""
    m = FACULTY.match(" ".join((name or "").split()))
    return m[1] if m else ""


class Vocab:
    """Telefonun kelimeleri: düzey başına bölüm seçicisinin programları, lise alanları ve dalları."""

    def __init__(self, data: dict):
        self.fingerprint = data.get("parmak_izi") or None
        self.names = {g: set() for g in GROUPS}
        self.index = {g: {} for g in GROUPS}
        progs = data.get("bolumler") or {}
        for g in ("ONLISANS", "LISANS"):
            for p in progs.get(g) or []:
                self.names[g].add(p)
                # Profildeki "İşletme / İşletmecilik" iki addır (deptFit " / "den böler): ikisi de aynı programı karşılar.
                for alt in (a.strip() for a in p.split(" / ")):
                    if listed_name(alt):
                        self.index[g].setdefault(listed_name(alt), set()).add(p)
        lise = list(data.get("lise_alanlari") or []) + [d for ds in (data.get("lise_dallari") or {}).values() for d in ds]
        for n in lise:
            self.names["LISE"].add(n)
            if listed_name(n):
                self.index["LISE"].setdefault(listed_name(n), set()).add(n)
        # Kalıp çevirisi için: lise alanlarının sade adı → telefondaki yazımı; telefonun adıyla tanıdığı belgelerin anahtarları.
        self.fields = {listed_name(a): a for a in data.get("lise_alanlari") or [] if isinstance(a, str) and listed_name(a)}
        self.cert_keys = [kalip.lower(k) for b in data.get("belgeler") or [] if isinstance(b, dict)
                          for k in b.get("anahtar") or [] if isinstance(k, str) and k.strip()]
        # Kod dili için (kod.py): telefonun belge listesi, kimlikleriyle.
        self.certs = [b for b in data.get("belgeler") or [] if isinstance(b, dict)]

    def exact(self, name: str, group: str) -> bool:
        return bool(listed_name(name)) and listed_name(name) in self.index[group]


class Dictionary:
    """es-anlam.json: girdiler listesi. Telefonun sözlüğünde olmayan karşılığı olan girdi hiç kullanılmaz (problems).

    karsilik_yazim (2. tur): hedef bir telefon kelimesi değil, motorun kendi kuralıyla (fakülte yolu) kabul ettiği bir YAZIMDIR
    ("İktisadi ve İdari Bilimler" → "İktisadi ve İdari Bilimler Fakültesi"). Motorun kabulü SozlukDiagTest'le o telefon sözlüğünde
    sınandığı için girdi o sözlüğün parmak izini taşır; parmak izi tutmazsa (uygulama kataloğu değişti) ya da hedef yazım aynı
    düzeyde "olduğu gibi" girdisi ya da telefon kelimesi değilse girdi kullanılmaz: satır yeniden sınanana dek geri düşer."""

    def __init__(self, data: dict, vocab: Vocab):
        self.vocab = vocab
        self.entries = {}
        self.documents = set()
        self.problems = []
        wordings = []
        for e in (data or {}).get("girdiler") or []:
            g, ilan = e.get("grup"), e.get("ilan")
            if g == "BELGE" and isinstance(ilan, str) and key(ilan):
                if e.get("geri"):
                    self.documents.add(key(ilan))
                continue
            if g not in GROUPS or not isinstance(ilan, str) or not key(ilan):
                self.problems.append(f"grup ya da ilan yazımı yok: {str(e)[:120]}")
                continue
            if e.get("belirsiz"):
                kind, names = "belirsiz", []
            elif e.get("oldugu_gibi"):
                kind, names = "oldugu_gibi", []
            elif e.get("karsilik_yazim"):
                wordings.append(e)  # hedefleri bütün girdiler okununca sınanır
                continue
            else:
                names = [n for n in e.get("karsilik") or [] if isinstance(n, str)]
                unknown = [n for n in names if n not in vocab.names[g]]
                if not names or unknown:
                    self.problems.append(f"{g} \"{ilan}\": karşılık telefonun sözlüğünde yok: {', '.join(unknown) or '(boş)'}")
                    continue
                kind = "karsilik"
            self.entries[(g, key(ilan))] = (kind, names)
        for e in wordings:
            g, ilan = e["grup"], e["ilan"]
            names = [n for n in e.get("karsilik_yazim") or [] if isinstance(n, str) and n.strip()]
            if not vocab.fingerprint or e.get("parmak_izi") != vocab.fingerprint:
                self.problems.append(f"{g} \"{ilan}\": yazım karşılığı başka bir telefon sözlüğünde sınanmış (parmak izi "
                                     f"{str(e.get('parmak_izi'))[:12]}, telefonun {str(vocab.fingerprint)[:12]}): yeniden sınayın")
                continue
            unproven = [n for n in names if self.entries.get((g, key(n)), (None,))[0] != "oldugu_gibi" and not vocab.exact(n, g)]
            if not names or unproven:
                self.problems.append(f"{g} \"{ilan}\": yazım karşılığını motorun kabul ettiği görülmedi: {', '.join(unproven) or '(boş)'}")
                continue
            self.entries[(g, key(ilan))] = ("karsilik_yazim", names)

    def document(self, sentence: str) -> bool:
        """Belge cümlesi sözlükte "geri" diye işaretli mi (telefon tanımıyor, uyarı da vermiyor)."""
        return key(sentence) in self.documents

    def resolve(self, name: str, levels, lise_line: bool = None) -> tuple:
        """("yazildigi_gibi", []), ("cevir", telefon adları) ya da ("olu", []). Satırın her düzeyine bakılır; düzeylerden
        birinin sözlüğünde karşılanan ad karşılanmıştır, çevirisi olan düzeylerin çevirileri birleşir. lise_line: ad satırda
        lise şartı sayılıyor mu (lise_lines; None: bilinmiyor, sayılır). ALANI/DALI/DAL YOK yazılı kalemi telefon ön lisans ve
        üstü mezununa uygulamaz: o ad yalnızca lise sözlüğünde aranır."""
        groups = list(dict.fromkeys(GROUP[lv] for lv in levels if lv in GROUP))
        if LISE_ITEM.search(name):
            groups = [g for g in groups if g == "LISE"]
        as_is, out = False, []
        for g in groups:
            kind, names = self.entries.get((g, key(name)), (None, []))
            if kind is None and g == "LISE" and kalip.KALIP:
                # Kalıp çevirisi, 5. kural: "… alanı (herhangi bir dalı)" yazımı telefonun bildiği alan adına iner.
                plain = kalip.lise_plain(name)
                field = self.vocab.fields.get(listed_name(plain)) if plain else None
                if field and field != name.strip():
                    kind, names = "karsilik", [field]
            if kind is None and g == "LISANS" and not self.vocab.exact(name, g):
                # Bölümün önüne fakültesi yazılmış: bölümün kendi adı aranır; o da bilinmiyorsa ad yazıldığı gibi kalır.
                inner = after_faculty(name)
                if inner and self.vocab.exact(inner, g):
                    kind, names = "karsilik", [inner]
                elif inner and self.entries.get((g, key(inner)), (None,))[0] in ("karsilik", "karsilik_yazim"):
                    kind, names = self.entries[(g, key(inner))]
            if kind in ("karsilik", "karsilik_yazim"):
                out += [n for n in names if n not in out]  # çıktının satırda tuttuğuna resolve_post ayrıca bakar
            elif g == "LISE" and lise_line is False:
                continue  # satırda lise şartı sayılmayan ad olduğu gibi kalırsa liseye hiçbir şey demez
            elif kind == "oldugu_gibi" or (kind is None and self.vocab.exact(name, g)):
                as_is = True
        if out:
            # Bir düzeyde olduğu gibi tutan ad kalır, öteki düzeyin karşılıkları yanına yazılır.
            return "cevir", ([name] if as_is and name not in out else []) + out
        return ("yazildigi_gibi", []) if as_is else ("olu", [])


def load():
    """(Dictionary, None) ya da (None, neden): dosyalardan biri yoksa ya da okunamıyorsa kural hiçbir şey yapmaz."""
    try:
        vocab = Vocab(json.loads(VOCAB_FILE.read_text(encoding="utf-8")))
        data = json.loads(DICT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"sözlük dosyası okunamadı: {type(e).__name__}: {e}"[:200]
    return Dictionary(data, vocab), None


def phone_names(name: str) -> list:
    """Bir telefon adının listeye yazılacak halleri: "İşletme / İşletmecilik" iki ayrı kalemdir (bütünü motorda tutmaz)."""
    return [a.strip() for a in name.split(" / ") if a.strip()] or [name]


def _merge(xs: list, ys: list) -> list:
    out = list(xs)
    for y in ys:
        if y not in out:
            out.append(y)
    return out


def restore(p: dict) -> dict:
    """Satırın ilandaki hali: önceki çevirinin izleri silinir (çeviri her zaman ilan yazımından başlar). Girdi değişmez."""
    q = copy.deepcopy(p)
    for f in ("departments", "department_kpss", "education", "kpss_types", "other_conditions", "age_rule"):
        if f + "_ilan" in q:
            q[f] = q.pop(f + "_ilan")
    q.pop("sozluk", None)
    # Kod dili (kod.py): kodlar her çeviride cümlelerden yeniden yazılır; elle yazılan "kod_el" / "kodlu_el" kalır.
    q.pop("kod", None)
    q.pop("kodlu", None)
    return q


def restored(rec: dict) -> dict:
    """Okumanın okuyucunun yazdığı hali: bütün satırlar ilandaki yazımıyla, sözlük izleri olmadan (denetimin motoru için)."""
    out = copy.deepcopy(rec)
    r = out.get("result")
    if isinstance(r, dict):
        general = general_as_read(out)
        if general is not None:
            r["general_conditions"] = general
        if isinstance(r.get("positions"), list):
            r["positions"] = [restore(p) if isinstance(p, dict) else p for p in r["positions"]]
    out.pop("sozluk", None)
    return out


def trace(general) -> str:
    """Genel şart listesinin izi: saklanan ilan yazımı yalnızca okumadaki liste hâlâ bizim yazdığımız listeyse geri konur
    (denetimin düzeltmesi genel şartları yeniden yazmışsa eski yedek kullanılmaz)."""
    return hashlib.sha1(json.dumps(general, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def general_as_read(rec: dict):
    """Kalıp çevirisinin değiştirdiği genel şartların ilandaki hali; değiştirilmemişse ya da yedek artık geçerli değilse None."""
    m = rec.get("sozluk") if isinstance(rec.get("sozluk"), dict) else {}
    r = rec.get("result") if isinstance(rec.get("result"), dict) else {}
    if isinstance(m.get("genel_ilan"), list) and m.get("genel_iz") == trace(r.get("general_conditions")):
        return copy.deepcopy(m["genel_ilan"])
    return None


def names_of(q: dict) -> list:
    return list(dict.fromkeys([x for x in q.get("departments") or [] if isinstance(x, str)] +
                              [e.get("department") for e in q.get("department_kpss") or [] if isinstance(e, dict) and isinstance(e.get("department"), str)]))


def resolve_post(q: dict, d: Dictionary) -> tuple:
    """(çözümler {ad: (tür, telefon adları)}, ölü adlar). "Her bölüm" satırının adlarına bakılmaz."""
    if q.get("any_department"):
        return {}, []
    levels = q.get("education") or []
    lines = lise_lines(q.get("departments") or [], levels)
    seen = {n: d.resolve(n, levels, n in lines) for n in names_of(q)}
    dead = [n for n, (kind, _) in seen.items() if kind == "olu"]
    if not dead and any(kind == "cevir" for kind, _ in seen.values()):
        # Çevrilmiş liste kendi başına da tutmalı: bir çeviri (ör. ayraçlı lise dalı) öbür kalemlerin lise şartı sayılmasını
        # değiştirebilir. Çıktısında hiçbir kalemi tutmayan ad ölü sayılır.
        out = translated_post(q, seen)
        new_lines = lise_lines(out.get("departments") or [], levels)
        for n, (kind, phone) in seen.items():
            outs = [x for t in phone for x in (phone_names(t) if t != n else [t])] if kind == "cevir" else [n]
            if not any(d.resolve(x, levels, x in new_lines)[0] == "yazildigi_gibi" for x in outs):
                dead.append(n)
    return seen, dead


def translated_post(q: dict, seen: dict) -> dict:
    """Bütün adları çözülmüş satırın telefon kelimeleriyle yazılmış hali (q ilandaki haliyle)."""
    done = [{"ilan": n, "telefon": phone} for n, (kind, phone) in seen.items() if kind == "cevir"]
    if not done:
        return q
    q = copy.deepcopy(q)
    orig_deps, orig_dk = list(q.get("departments") or []), copy.deepcopy(q.get("department_kpss") or [])

    def out(n):
        kind, phone = seen[n]
        return [x for t in phone for x in (phone_names(t) if t != n else [t])] if kind == "cevir" else [n]

    deps = []
    for n in orig_deps:
        deps = _merge(deps, out(n) if isinstance(n, str) else [n])
    if len(deps) == 1 and SPLITS.search(deps[0]) and deps != orig_deps:
        deps = deps * 2  # tek kalem virgülden bölünmesin: iki kalemli liste bölünmez
    dk = []
    for e in orig_dk:
        if isinstance(e, dict) and isinstance(e.get("department"), str):
            for n in out(e["department"]):
                item = dict(e, department=n)
                if item not in dk:
                    dk.append(item)
        else:
            dk.append(e)
    if deps != orig_deps:
        q["departments"], q["departments_ilan"] = deps, orig_deps
    if dk != orig_dk:
        q["department_kpss"], q["department_kpss_ilan"] = dk, orig_dk
    q["sozluk"] = {"cevrildi": done}
    return q


def twins() -> dict:
    """ikiz-adlar.json: {(grup, listed_name(ad)): aynı programın telefondaki öbür yazılışları}. Dosya yoksa ya da bozuksa boş."""
    try:
        data = json.loads(TWIN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for g in GROUPS:
        for pair in data.get(g) or []:
            for n in pair:
                out[(g, listed_name(n))] = [m for m in pair if m != n]
    return out


def with_twins(q: dict, table: dict) -> dict:
    """Satırda bir programın bir yazılışı varsa telefonun listesindeki öbür yazılışı da eklenir: profilinde onu seçmiş aday
    da eşleşsin. Yalnızca ekler; ilandaki liste departments_ilan'da kalır."""
    if not table or q.get("any_department"):
        return q
    groups = list(dict.fromkeys(GROUP[lv] for lv in q.get("education") or [] if lv in GROUP))

    def more(name, known):
        return [m for g in groups for m in table.get((g, listed_name(name)), []) if m not in known] if isinstance(name, str) else []

    deps, rows = list(q.get("departments") or []), list(q.get("department_kpss") or [])
    added = list(dict.fromkeys(m for n in deps for m in more(n, deps)))
    known = [e.get("department") for e in rows if isinstance(e, dict)]
    extra = [dict(e, department=m) for e in rows if isinstance(e, dict) for m in more(e.get("department"), known)]
    if not added and not extra:
        return q
    q = copy.deepcopy(q)
    if added:
        q.setdefault("departments_ilan", deps)
        q["departments"] = deps + added
    if extra:
        q.setdefault("department_kpss_ilan", rows)
        q["department_kpss"] = rows + extra
    q["sozluk"] = dict(q.get("sozluk") or {}, ikiz=list(dict.fromkeys(added + [e["department"] for e in extra])))
    return q


def partial_post(q: dict, seen: dict, d: Dictionary) -> dict:
    """Ölü adı da olan satırın, çözülen adları çevrilmiş hali (ölüler yazıldığı gibi kalır). Çeviri kendi başına tutmuyorsa
    (çevrilen bir ad yeni listede telefon kelimesi sayılmıyorsa: lise şartı kalemleri değişmiş olabilir) satıra dokunulmaz."""
    if not any(kind == "cevir" for kind, _ in seen.values()):
        return copy.deepcopy(q)
    out = translated_post(q, seen)
    levels = q.get("education") or []
    new_lines = lise_lines(out.get("departments") or [], levels)
    for n, (kind, phone) in seen.items():
        if kind != "cevir":
            continue
        outs = [x for t in phone for x in (phone_names(t) if t != n else [t])]
        if not any(d.resolve(x, levels, x in new_lines)[0] == "yazildigi_gibi" for x in outs):
            return copy.deepcopy(q)
    return out


def fallen_post(q: dict, dead: list) -> dict:
    """Çevrilemeyen satırın telefonun "Kısmen – … kontrol edin" dediği biçimi (q ilandaki haliyle; güvenli olduğu translate'te
    bakılmıştır). Lise kabul etmeyen: bölüm listesi boşalır. Lise kabul eden: öğrenim düzeyi de boşalır."""
    q = copy.deepcopy(q)
    orig_deps, orig_dk = list(q.get("departments") or []), copy.deepcopy(q.get("department_kpss") or [])
    orig_edu, orig_types = list(q.get("education") or []), list(q.get("kpss_types") or [])
    lise = "ORTAOGRETIM" in orig_edu
    q["departments"], q["department_kpss"], q["any_department"] = [], [], False
    q["departments_ilan"] = orig_deps
    if orig_dk:
        q["department_kpss_ilan"] = orig_dk
        # Bölüme göre puan türleri satırın türlerine katılır: boşalan liste bir türü yasaklamasın (en çok "Kısmen").
        types = _merge(orig_types, [t for e in orig_dk if isinstance(e, dict) for t in (e.get("kpss_types") or [])])
        if types != orig_types:
            q["kpss_types"], q["kpss_types_ilan"] = types, orig_types
    if lise:
        q["education"], q["education_ilan"] = [], orig_edu
    q["sozluk"] = {"geri": "ogrenim" if lise else "bolum", "olu": dead}
    return q


def with_documents(q: dict, d: Dictionary) -> dict:
    """Sözlükte "geri" diye işaretlenmiş belge cümlesi (telefon tanımıyor ve uyarı da vermiyor) olan satıra telefonun "Bu kadro
    belge istiyor" dediği cümle eklenir; ilandaki cümleler other_conditions_ilan'da kalır."""
    orig = list(q.get("other_conditions") or [])
    hit = [c for c in orig if isinstance(c, str) and d.document(c)]
    if not hit:
        return q
    q = copy.deepcopy(q)
    q["other_conditions"], q["other_conditions_ilan"] = orig + [BELGE_GERI], orig
    q["sozluk"] = dict(q.get("sozluk") or {}, belge=hit)
    return q


def skipped(rec) -> bool:
    r = rec.get("result") if isinstance(rec, dict) else None
    return not SOZLUK or not isinstance(r, dict) or r.get("academic") or not isinstance(r.get("positions"), list)


def protected(rec) -> bool:
    """Elle yazılmış ya da elle onaylanmış okuma: yalnızca adları çevrilir (translate)."""
    return bool(isinstance(rec, dict) and (rec.get("korunsun") or rec.get("denetim_tamam")))


def post_key(i: int, p: dict) -> tuple:
    """Telefonun bir kadroyu tanıdığı anahtar (EligibilityAnalyzer.forPosition: kod ve başlık; kodsuz satır sırasıyla)."""
    title = " ".join(str(p.get("title") or "").split()).split(" – ")[0]
    return (str(p.get("code") or "").strip() or f"#{i}", title.upper())


def levels_of(p: dict) -> list:
    return [e for e in p.get("education") or [] if e in GROUP]


def translate(rec: dict, d: Dictionary, now: str = None, day: str = None):
    """Okumanın çevrilmiş hali; değişecek bir şey yoksa ya da okumaya dokunulmayacaksa None.

    Geri dönüş yalnızca telefonun kesinlikle "Kısmen" dediği yerde yapılır (EligibilityAnalyzer.forPosition, yayındaki motorla
    ölçüldü): bölüm listesi boşalan satır, okumada başka bir kadro varken "Bölüm şartı okunamadı" der (tek kadrolu okumada
    telefon ilanın genel cümlelerinden bölüm okur); öğrenim düzeyi boşalan satır, başka bir kadronun düzeyi varken "Öğrenim
    şartı okunamadı" der (yoksa telefon ilanın genel cümlelerinden düzey okur). Bu koşullar tutmuyorsa satır OLDUĞU GİBİ kalır,
    işaretlenir ("yapilamadi") ve denetim ilanı bildirir."""
    if skipped(rec):
        return None
    keep = protected(rec)
    new = copy.deepcopy(rec)
    general = general_as_read(rec)
    if general is not None:
        new["result"]["general_conditions"] = general
    posts = new["result"]["positions"]
    base = [restore(p) if isinstance(p, dict) else p for p in posts]
    plans = [resolve_post(q, d) if isinstance(q, dict) else ({}, []) for q in base]
    keys = {post_key(i, q) for i, q in enumerate(base) if isinstance(q, dict) and str(q.get("title") or "").strip()}
    falls_b = {i for i, q in enumerate(base) if isinstance(q, dict) and plans[i][1] and "ORTAOGRETIM" in (q.get("education") or [])}
    for i, q in enumerate(base):
        if not isinstance(q, dict):
            continue
        seen, dead = plans[i]
        if keep:
            # Korunan okuma: çözülen adlar çevrilir, gerisi elle yazıldığı gibi kalır (işaret, geri dönüş, belge cümlesi yok).
            posts[i] = translated_post(q, seen) if not dead else partial_post(q, seen, d)
            continue
        if not dead:
            out = translated_post(q, seen)
        elif not GERI_DONUS:
            # Çözülen adlar yine çevrilir, ölü adlar yazıldığı gibi kalır (2026-12-18): ölü ad zaten kimseyle eşleşmiyor,
            # yanındaki adın çevrilmesi yalnızca o programın mezununa doğru kararı verir ("diğer mühendislik bölümleri").
            part = partial_post(q, seen, d)
            out = dict(part, sozluk=dict(part.get("sozluk") or {}, yapilamadi="kapali", olu=dead))
        elif "ORTAOGRETIM" in (q.get("education") or []):
            safe = any(levels_of(o) for j, o in enumerate(base) if j != i and j not in falls_b and isinstance(o, dict))
            out = fallen_post(q, dead) if safe else dict(copy.deepcopy(q), sozluk={"yapilamadi": "duzeysiz", "olu": dead})
        else:
            out = fallen_post(q, dead) if len(keys) >= 2 else dict(copy.deepcopy(q), sozluk={"yapilamadi": "tek-kadro", "olu": dead})
        posts[i] = with_documents(out, d)
    # Aynı programın iki yazılışı (ikiz-adlar.json): korunan okumada da eklenir, hiçbir ad silinmez.
    table = twins()
    for i, p in enumerate(posts):
        if isinstance(p, dict):
            posts[i] = with_twins(p, table)
    # Kalıp çevirisi (kalip.py): sözlükten geçmiş satırların ve genel şartların cümleleri. Korunan okumanın cümlelerine
    # dokunulmaz, yalnızca olağan askerlik şartının genel cümlesi eklenir (12. kural).
    general_read = copy.deepcopy(new["result"].get("general_conditions"))
    import kural  # burada: kural.py bu dosyayı içe aktarır
    seen_twice = kural.witness(rec)
    rules = kalip.apply_protected(new["result"], seen_twice) if keep else kalip.apply(new["result"], d.vocab.cert_keys, BELGE_GERI, seen_twice)
    for i in sorted({x["satir"] for x in rules if x["satir"] is not None}):
        posts[i]["sozluk"] = dict(posts[i].get("sozluk") or {}, kalip=sorted({x["kural"] for x in rules if x["satir"] == i}))
    # Kod dili (kod.py): kadroların şartları telefonun karşılaştıracağı kodlarla da yazılır (kod.KOD kapalıyken yalnızca üst
    # öğrenim kodu, kod.UST_OGRENIM; korunan okumada da: kod hiçbir cümleyi değiştirmez). Mağazadaki eski sürümler bu alanları atlar.
    import kod  # burada: kod.py bu dosyayı içe aktarır
    kod.apply(new["result"], d.vocab.certs, BELGE_GERI, seen_twice)
    general_rules = sorted({x["kural"] for x in rules if x["satir"] is None})
    marked = [p.get("sozluk") for p in posts if isinstance(p, dict) and p.get("sozluk")]
    new.pop("sozluk", None)
    if marked or general_rules:
        dead = []
        for m in marked:
            dead = _merge(dead, m.get("olu") or [])
        new["sozluk"] = {"tarih": (rec.get("sozluk") or {}).get("tarih") or day or okuyucu.today(),
                         "cevrilen_satir": sum(1 for m in marked if "cevrildi" in m),
                         "geri_donulen": [i for i, p in enumerate(posts) if isinstance(p, dict) and (p.get("sozluk") or {}).get("geri")],
                         "olu": dead}
        waiting = [i for i, p in enumerate(posts) if isinstance(p, dict) and (p.get("sozluk") or {}).get("yapilamadi")]
        if waiting:
            new["sozluk"]["yapilamadi"] = waiting
        papers = [i for i, p in enumerate(posts) if isinstance(p, dict) and (p.get("sozluk") or {}).get("belge")]
        if papers:
            new["sozluk"]["belge"] = papers
        shaped = [i for i, p in enumerate(posts) if isinstance(p, dict) and (p.get("sozluk") or {}).get("kalip")]
        if shaped:
            new["sozluk"]["kalip"] = shaped
        if general_rules:
            # Genel şartı hiç olmayan okumada yedek boş listedir: yedeksiz kalırsa ikinci tur eklenen cümleyi ilanın sanır.
            new["sozluk"].update(genel=general_rules, genel_ilan=general_read if isinstance(general_read, list) else [],
                                 genel_iz=trace(new["result"].get("general_conditions")))
    same = new["result"]["positions"] == rec["result"]["positions"] and \
        new["result"].get("general_conditions") == rec["result"].get("general_conditions") and \
        {k: v for k, v in (new.get("sozluk") or {}).items() if k != "tarih"} == {k: v for k, v in (rec.get("sozluk") or {}).items() if k != "tarih"}
    if same:
        return None
    if new.get("sozluk"):
        new["sozluk"]["tarih"] = day or okuyucu.today()
    # Okuyucunun (ya da düzeltmenin) verdiği read_at saklanır: denetimin düzeltme hakkı onunla sayılır, çeviri hakkı yenilemez.
    new["okuyucu_read_at"] = rec.get("okuyucu_read_at") or rec.get("read_at")
    new["read_at"] = now or okuyucu.now_iso()
    return new


def fallback_rows(rec) -> list:
    """Geri dönülen ya da geri dönülemeyen (yapilamadi) satırlar: (sıra, satır) listesi."""
    r = rec.get("result") if isinstance(rec, dict) else None
    if not isinstance(r, dict):
        return []
    return [(i, p) for i, p in enumerate(r.get("positions") or []) if isinstance(p, dict) and ((p.get("sozluk") or {}).get("geri") or (p.get("sozluk") or {}).get("yapilamadi"))]


def sweep(dry: bool = False) -> list:
    """ai/ilan'daki bütün okumalar: değişenler yazılır (dry: yazılmaz), kimlikleri döner. Hatalar okumayı durdurmaz."""
    d, why = load()
    if d is None:
        print(f"Sözlük kuralı çalışmadı: {why}")
        return []
    for p in d.problems[:5]:
        print(f"Sözlük girdisi kullanılmadı: {p}")
    changed, failed = [], []
    for f in sorted(okuyucu.RESULTS.glob("*.json")) if okuyucu.RESULTS.exists() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            new = translate(rec, d) if isinstance(rec, dict) else None
            if new is None:
                continue
            changed.append(f.stem)
            if not dry:
                okuyucu.write_atomic(f, json.dumps(new, ensure_ascii=False, indent=1))
            m = new.get("sozluk") or {}
            shaped = sorted({k for p in new["result"]["positions"] if isinstance(p, dict) for k in (p.get("sozluk") or {}).get("kalip") or []} | set(m.get("genel") or []))
            if shaped:
                print(f"Kalıp: {f.stem} | {new.get('institution', '')} | {', '.join(shaped)}")
            back, stuck = len(m.get("geri_donulen") or []), len(m.get("yapilamadi") or [])
            if back or stuck:
                what = "; ".join(x for x in (f"{back} satır \"Kısmen – kontrol edin\" biçimine düştü" if back else "",
                                             f"{stuck} satır güvenli geri dönüş olmadığı için olduğu gibi kaldı" if stuck else "") if x)
                print(f"Sözlük: {f.stem} | {new.get('institution', '')} | {what} (çevrilemeyen: {', '.join(m.get('olu', [])[:4])})")
        except Exception as e:  # noqa: BLE001 - bir okumanın hatası ötekileri ve yüklemeyi durdurmaz
            failed.append(f"{f.stem}: {type(e).__name__}: {e}"[:160])
    if failed:
        print(f"Sözlük kuralı {len(failed)} okumada çalışmadı: {failed[0]}")
    return changed


def main() -> None:
    ap = argparse.ArgumentParser(description="Okumaların bölüm adlarını telefonun sözlüğüne çevirir (ai/ilan).")
    ap.add_argument("--kuru", action="store_true", help="yazmadan, neyin değişeceğini söyler")
    a = ap.parse_args()
    changed = sweep(dry=a.kuru)
    if changed and not a.kuru:
        okuyucu.save_state(okuyucu.load_state())  # ai/liste.json yeni read_at'lerle
    print(f"Sözlük: {len(changed)} okuma {'değişecekti' if a.kuru else 'değişti'}")


if __name__ == "__main__":
    main()
