# -*- coding: utf-8 -*-
"""Sınama (2026-12-26, kullanıcının isteği: "her gün açılan tüm ilanlar aynı şekilde okunup tertemiz şekilde ulaştırılsın").

Kural dilinde (kural.py) telefon şartı yorumlamaz, Mac'in yazdığı kuralı uygular. Burada her yeni ya da değişen okuma, telefonlara gitmeden
önce mağazadaki uygulamanın motorunda örnek kişilerle denenir. Claude'a hiçbir şey gönderilmez. Kişiler ilk okumadan, kararlar ikinci ve
bağımsız okumanın kurallarından gelir; bakılan dört şey:
  kimse     ilanın aradığı her şeyi taşıyan hiçbir aday kabul edilmiyor (çelişen ya da yanlış bağlanmış kural)
  bolum     ilk okumanın listesindeki bir bölümün mezunu öğrenim kuralıyla eleniyor
  ilgisiz   bölüm listesi olan kadroda, listeyle ilgisi olmayan bölümün mezunu "Tam Uygun" çıkıyor
  eksik     ilk okumada duran bir şartı taşımayan aday, taşıyandan farksız çıkıyor
Akademik satırda yalnız "kimse" denenir: derece, alan, ALES, dil ve yaşı telefon ilk okumanın satırından ayrıca da karşılaştırır.
Kaba hatalar içindir (bilerek bozulan kurallarda çelişki 194'te 193, silinen KPSS 104'te 103); ince yorum hatasını görmez.
Soru yalnız cevabı belli olan yerde sorulur: profilde yeri olmayan grup (eski hükümlü, şehit-gazi yakını), telefonun karşılaştıramadığı
("kontrol") ya da başka bir yolu da olan şart, adı profilde bulunmayan alan bulgu sayılmaz; doğru kural yanlış alarmla düşmesin.

Bulgusu olan kadro KURALSIZ bırakılır: telefon onu ilk okumadan, eski yolundan değerlendirir (iki okuma ayrıldığında kural.differences
da böyle yapar). Kuralları "kural_denendi" adıyla durur: telefon o adı tanımaz, sözlük geçişi (kural.Witness) tanır; kadronun kodu
(P93/P94) yerinde kalır, okuma her çalıştırmada yeniden yazılmaz. Kadro ve nedeni ai/kural/sinama.json'dadır. Aynı içerik bir kez denenir.
Motor ~/.kadrokpss/motor klasöründedir (mağazadaki sürümün çekirdeği ve soruları soran deneme sınıfları). Klasör yoksa, motor hata
verirse ya da süresi dolarsa bu iş yalnızca söyler (günlük ve ai/saglik.json "sinama"): hiçbir okuma değişmez, yayın durmaz.
SINAMA = False: deneme yapılmaz, eski bulgular da uygulanmaz."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import namedtuple
from pathlib import Path

import kalip
import kapi
import kod
import okuyucu
import sozluk

SINAMA = True
SURUM = 1           # sorular ya da motor değişince artar: bütün okumalar yeniden denenir
FILE = "sinama.json"
PER_RUN = 25        # bir çalıştırmada en çok bu kadar okuma (kural_is.BIND_PER_RUN ile aynı)
POSTS = 300         # bir çalıştırmada en çok bu kadar kadro (kadro başına 10-15 soru, soru başına 8 ms)
LINES = 4000        # motorun bir açılışına en çok bu kadar soru
SECONDS = 170       # bir açılışın en uzun süresi; tek tek denemeler de en çok bu kadar daha sürer
FAILS = 3           # motor bu içeriği bu kadar kez cevapsız bırakırsa günde bir denenir

LEVELS = ["ILKOGRETIM", "ORTAOGRETIM", "ONLISANS", "LISANS", "YUKSEK_LISANS", "DOKTORA"]
CLASSES = ["M", "A1", "A2", "A", "B1", "B", "BE", "C1", "C1E", "C", "CE", "D1", "D1E", "D", "DE", "F", "G", "E"]
USUAL = {"LISANS": ["İşletme", "Hukuk", "Gazetecilik", "Bilgisayar Mühendisliği"], "ONLISANS": ["Bilgisayar Programcılığı", "Muhasebe ve Vergi Uygulamaları", "Adalet"]}
FAR = {"LISANS": ["Seramik", "Müzik Öğretmenliği", "Arkeoloji", "Su Ürünleri Mühendisliği", "Tiyatro", "Gastronomi ve Mutfak Sanatları"],
       "LISE": ["Müzik Aletleri Yapımı", "Mikromekanik", "Kuyumculuk Teknolojisi", "Denizcilik", "Plastik Sanatlar"],
       "ONLISANS": ["Seramik ve Cam Tasarımı", "Arıcılık", "Aşçılık", "Kuyumculuk ve Takı Tasarımı", "At Antrenörlüğü", "Fotoğrafçılık ve Kameramanlık"]}
# Şartın kuraldaki başlığı ve ölçüleri (kapi.KINDS'ın adlarıyla): "eksik" sorusu, kural o şartı başka türlü kuruyorsa sorulmaz (lacking).
MEASURES = {"kpss": ("kpss",), "cinsiyet": ("cinsiyet",), "yas": ("yas", "dogum"), "ehliyet": ("ehliyet",), "deneyim": ("deneyim", "ogretim_elemani"),
            "belge": ("belge", "src", "psikoteknik"), "boy": ("boy", "kilo_farki", "bki", "kilo_tablosu"), "ikamet": ("ikamet",), "dil": ("dil",)}
DUTY = re.compile(r"yükümlü|(?:mecburi|zorunlu) hizmet|naklen|ayrılamaz|muvafakat|görev yap(?:ar|acak|mak zorunda)")       # işe girdikten sonrası: deneyim değil
WEAK = "okulu kurulamadı"       # heads: ilanın saydığı okulların hiçbiri profilde bulunamadı, adayın okulu ona uymuyor olabilir
Q = namedtuple("Q", "kind name who base heads", defaults=(None, ()))


# ---------------------------------------------------------------- kayıt

def load(folder: Path) -> dict:
    """{"ilanlar": {kimlik: {"iz", "kuralsiz": {sıra: [bulgu]}}}, "olmadi": {kimlik: [iz, kaç kez, gün]}}. Biçimi bozuk kayıt yok sayılır: o
    okuma yeniden denenir."""
    try:
        d = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = None

    def box(key, good) -> dict:
        b = d.get(key) if isinstance(d, dict) else None
        return {i: e for i, e in b.items() if good(e)} if isinstance(b, dict) else {}
    return {"ilanlar": box("ilanlar", lambda e: isinstance(e, dict) and isinstance(e.get("iz"), str) and isinstance(e.get("kuralsiz"), dict)
                           and all(i.isdigit() and isinstance(f, list) for i, f in e["kuralsiz"].items())),
            "olmadi": box("olmadi", lambda e: isinstance(e, list) and len(e) == 3 and isinstance(e[1], int))}


def academic(rec: dict) -> bool:
    return bool((rec.get("akademik") or {}).get("rows"))


def posts(rec: dict) -> list:
    return rec["akademik"]["rows"] if academic(rec) else rec["result"].get("positions") or []


def rules_of(rec: dict, post: dict) -> list:
    every = ((rec["akademik"] if academic(rec) else rec["result"]).get("kurallar") or {}).get("sartlar") or []
    return [every[k] for k in post.get("kural") or [] if k < len(every)]


def content(rec: dict) -> str:
    """Denenen her şeyin izi. read_at katılmaz: aynı içerik yeniden denenmez. Yalnız bulgusuz (kuralları tam) okumayla çağrılır."""
    box = rec["akademik"] if academic(rec) else rec["result"]
    raw = json.dumps([SURUM, posts(rec), box.get("kurallar"), rec["result"].get("general_conditions")], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def settled(rec: dict, saved: dict, untested: list) -> dict:
    """Kuralları yeni yazılmış okumanın yayına gidecek hali: bulgusu olan kadrolar kuralsız. İçeriği denenmemiş okuma untested'a eklenir."""
    if not SINAMA or not any(isinstance(p, dict) and p.get("kural") for p in posts(rec)):
        return rec
    e, mark = saved["ilanlar"].get(rec.get("id")) or {}, content(rec)
    if e.get("iz") != mark:
        untested.append((mark, rec))
        return rec
    for i in map(int, e["kuralsiz"]):
        if i < len(posts(rec)):
            p = posts(rec)[i]
            p.pop("okul", None)
            p["kural_denendi"] = p.pop("kural", None)
    return rec


# ---------------------------------------------------------------- kişiler

def day(*a) -> int:
    return (dt.date(*a) - dt.date(1970, 1, 1)).days


def person(today: dt.date, edu: str, dept=None, gender="KADIN", age=25, tall=0, **kw) -> dict:
    """Ehliyeti, belgesi, dil puanı ve boyu tutan aday (Profile'ın JSON hali). tall: kadronun istediği en az boy."""
    man = gender == "ERKEK"
    tall = max(178 if man else 168, int(tall) + 2)
    p = {"birthDay": day(today.year - age, 6, 15), "gender": gender, "onboarded": True, "publicJob": "NONE", "retired": False, "orgunStudent": False,
         "licenses": CLASSES, "hasDriving": True, "licenseDates": {c: day(2010, 1, 4) for c in CLASSES}, "src": ["SRC1", "SRC2", "SRC3", "SRC4"],
         "psychotechnic": True, "heightCm": tall, "weightKg": tall - (104 if man else 108), "languageScore": 95.0, "ales": 95.0}
    if man:
        p["military"] = "YAPTI"
    if edu == "ILKOGRETIM":
        p.update(basicSchool="ORTAOKUL", noKpss=True)
    elif edu == "ORTAOGRETIM":
        p.update(education=edu, **({"highSchool": "MESLEK", "highSchoolField": dept} if dept else {"highSchool": "GENEL"}))
    else:
        p.update(education=edu, departments=[dept] if dept else [], highSchool="GENEL")
    p.update(kw)
    return p


def scores(post: dict, edu: str, today: dt.date, points: float = 99.0) -> list:
    if edu == "ILKOGRETIM":
        return []
    top = "LISANS" if edu in ("YUKSEK_LISANS", "DOKTORA") else edu
    asked = list(post.get("kpss_types") or []) + [t for x in post.get("department_kpss") or [] if isinstance(x, dict) for t in x.get("kpss_types") or []]
    kinds = [t for t in dict.fromkeys(asked) if kalip.TYPE_LEVEL.get(t, "LISANS") == top] or [{"ORTAOGRETIM": "P94", "ONLISANS": "P93"}.get(top, "P3")]
    return [{"type": t, "score": points, "year": y} for t in kinds for y in (today.year - 1, today.year)]


def measures(rules: list, *names) -> list:
    return [m for r in rules for w in r.get("yollar") or [] for m in w if m.get("alan") in names]


def values(ms: list, key: str = "degerler") -> list:
    return [v for m in ms for v in m.get(key) or [] if isinstance(v, str)]


def always(rules: list, alan: str, test=lambda m: True) -> bool:
    """Bir şartın bütün yollarında bu ölçü var: o şart başka türlü sağlanamaz."""
    return any(r.get("yollar") and all(any(m.get("alan") == alan and test(m) for m in w) for w in r["yollar"]) for r in rules)


def tall(rules: list, gender: str) -> float:
    """Kadronun bu cinsiyetten istediği en az boy."""
    ways = [w for r in rules for w in r.get("yollar") or [] if not any(m.get("alan") == "cinsiyet" and gender not in (m.get("degerler") or []) for m in w)]
    return max([m.get("en_az") or 0 for w in ways for m in w if m.get("alan") == "boy"], default=0)


def real(d, pool: str, names) -> list:
    """İlandaki adların profilde seçilebilen halleri ("... Alanı ve Dalları" düşer); telefonun listesinde olmayan ad atlanır."""
    index, out = d.vocab.index[pool], []
    for n in map(sozluk.listed_name, names):
        out += sorted(index.get(n) or index.get(re.sub(r"(?: (?:alani|dallari|dali|bolumu|programi))+$", "", n)) or ())[:1]
    return list(dict.fromkeys(out))


def stems(s: str) -> set:
    return {w[:5] for w in re.findall(r"[^\W\d_]{4,}", kalip.lower(s))}


def jobs_of(post: dict, rules: list, today: dt.date) -> list:
    """Kadronun saydığı işlerde otuz yılı aşkın deneyim: kamuda ve özelde, geçen ay sonunda bitmiş."""
    exp = post.get("experience") or {}
    jobs = [(j, exp.get("job_text") or "") for j in exp.get("jobs") or []]
    jobs += [(j, " ".join(values([m]))) for m in measures(rules, "deneyim") for j in m.get("isler") or []]
    jobs = list(dict.fromkeys(("diger" if j == "herhangi" else j, t[:200]) for j, t in jobs))[:6] or [("diger", "")]
    end = today.replace(day=1) - dt.timedelta(days=1)
    code = (list(exp.get("sgk_codes") or []) + values(measures(rules, "deneyim"), "kodlar") + [None])[0]
    return [dict(job=j, other=t, startYear=1995, startMonth=1, endYear=end.year, endMonth=end.month, publicSector=public, **({"sgkCode": code} if code else {}))
            for j, t in jobs for public in (True, False)]


# ---------------------------------------------------------------- sorular
#
# Q: tür, ad, profil; "eksik"te ayrıca dayanağı (sorular içindeki sırası) ve şartın telefondaki başlıkları. "tam": ilanın aradığı her şeyi
# taşıyan aday. "eksik": dayanağının bir şartı bozuk hali; telefon o şartı görüyorsa başlıklardan birinde eksik der ya da yüzde düşer.

def exam_questions(rec: dict, post: dict, today: dt.date, d) -> list:
    rules, every, out = rules_of(rec, post), posts(rec), []
    if always(rules, "grup", lambda m: "ENGELLI" not in (m.get("degerler") or [])):
        return []       # eski hükümlü, şehit-gazi yakını, terörle mücadele: profilde yeri yok, telefon haklı olarak herkesi reddeder
    schools = [m for m in measures(rules, "egitim") if not m.get("haric")]
    given = [e for e in LEVELS if e in (post.get("education") or values(schools)) or e == LEVELS[0] and e in values(schools)]
    listed = [x for x in post.get("departments") or [] if isinstance(x, str)]
    homes, births = values(measures(rules, "ikamet")), sorted(values(measures(rules, "dogum")))
    if any(m.get("ek") == "isyeri" for m in measures(rules, "ikamet")):     # işyerinin ilinde oturan aday
        where = [post.get("place"), *(x.get("place") for x in post.get("places") or [] if isinstance(x, dict)), rec.get("institution")]
        homes += [c for w in where if isinstance(w, str) for c in kod.provinces(w)][:1]
    base = dict(certs=[b["id"] for b in d.vocab.certs if b.get("id")], work=jobs_of(post, rules, today), homeCity=homes[0] if homes else "Ankara")
    if "ENGELLI" in values(measures(rules, "grup")):
        base["ekpss"] = {"group": "ORTOPEDIK", "rate": "R40_59", "route": "PUAN", "score": 95.0}
    top, low = post.get("age_years") or 99, post.get("age_at_least") or 0
    ages = [max(low + 1, min(25, top - 2))] + [a for a in (19, 22, 30, 40) if low < a < top - 1] + [today.year - int(b[:4]) - k for b in births for k in (-1, 1)]
    ages = [a for a in dict.fromkeys(ages) if 17 < a < 66]
    genders = [post["gender"]] if post.get("gender") in ("ERKEK", "KADIN") else ["KADIN", "ERKEK"]
    # Başka kadronun adını anan genel şart bu kadronun şartı değildir (kapi.judge ile aynı).
    named = {s: kalip.named_posts(s, every) for s in rec["result"].get("general_conditions") or [] if isinstance(s, str)}
    general = [s for s, who in named.items() if not who or any(every[k] == post for k in who)]
    for e in given:
        school = e in ("ILKOGRETIM", "ORTAOGRETIM")
        pool = "LISE" if school else "ONLISANS" if e == "ONLISANS" else "LISANS"
        ruled, elsewhere = (real(d, pool, values([m for m in schools if (e in (m.get("degerler") or [])) is here], "bolum")) for here in (True, False))
        mine = real(d, pool, listed)
        if e == "ILKOGRETIM":
            mine, ruled = [], []
        depts = mine[:3] + ruled[:3] + ([None] if school else []) or real(d, pool, USUAL[pool])
        if school and not ruled and e != "ILKOGRETIM":
            depts.append("Büro Yönetimi")       # "herhangi bir meslek lisesi"
        weak = (WEAK,) if e != "ILKOGRETIM" and not mine + ruled and (listed and not post.get("any_department") or values(schools, "bolum")) else ()
        first = len(out)
        for n, x in enumerate(dict.fromkeys(depts)):
            out += [Q("tam", f"{e} · {x or 'bölümsüz'} · {g} · {a} yaş", person(today, e, x, g, a, tall(rules, g), scores=scores(post, e, today), **base), None, weak)
                    for g in genders for a in (ages[:1] if n else ages)]

        def graduate(x):
            return dict(out[first].who, **(dict(highSchool="MESLEK" if x else "GENEL", highSchoolField=x) if school else dict(departments=[x])))
        # Kural bölümü yalnız başka bir düzeyde sayıyorsa ("lisansta Maliye, ön lisansta Muhasebe") bu düzeyde elenmesi doğrudur.
        out += [Q("bolum", x, graduate(x)) for x in mine[:15] if x in ruled or x not in elsewhere]
        # Düzeylerden biri her bölüme açık, öteki listeliyse ("her lisans; ön lisansta yalnız Özel Güvenlik") açık düzeyde ilgisiz bölüm yoktur.
        wide = any(e in (m.get("degerler") or []) and not m.get("bolum") for m in schools) and any(m.get("bolum") for m in schools)
        near = set().union(*(stems(x) for x in listed + ruled))
        far = [x for x in real(d, pool, FAR[pool]) if not stems(x) & near][:3] if (mine if school or len(given) > 1 else listed) and not post.get("any_department") and not wide else []
        out += [Q("ilgisiz", x or "genel lise", graduate(x)) for x in ([None] if far and school else []) + far]
        out += [Q("eksik", f"{e}: {name}", dict(out[first].who, **change), first, heads) for name, change, heads in lacking(post, rules, general, out[first].who, e, today, homes)]
    return out


def lacking(post: dict, rules: list, general: list, p: dict, e: str, today: dt.date, homes: list) -> list:
    """[(ad, değişiklik, başlıklar)]: ilk okumada duran her şart için onu taşımayan aday."""
    out, warning, least, man = [], kapi.warning_sentence(), post.get("min_score"), post.get("gender") == "KADIN"
    own = [s for s in post.get("other_conditions") or [] if isinstance(s, str)]

    def ask(kind: str) -> bool:
        """İkinci okuma şartı telefonun karşılaştıramadığı biçimde yazdıysa ("kontrol": herkese "ilandan kontrol edin") ya da onsuz bir yol da
        bıraktıysa ("belge ya da o bölümün mezunu olmak"), şartı taşımayanın farksız çıkması doğrudur."""
        for r in rules:
            has = [any(m.get("alan") in MEASURES[kind] for m in w) for w in r.get("yollar") or []]
            if any(has) and not all(has):
                return False
            if r.get("sinif") == "kontrol" and (str(r.get("baslik")).split("_")[0] == kind or kind in kapi.KINDS and kapi.found(kind, dict(other_conditions=[r.get("metin") or ""]), [], warning)):
                return False
        if kind not in kapi.KINDS:
            return True
        texts = [[s for s in b if kind != "deneyim" or not DUTY.search(kalip.lower(s))] for b in (own, general)]
        return bool(kapi.found(kind, dict(post, other_conditions=texts[0]), texts[1], warning))
    if least and p.get("scores") and ask("kpss"):
        least = min([float(least)] + [m["en_az"] for m in measures(rules, "kpss") if m.get("en_az")])
        out += [(f"KPSS {least:g} altı", dict(scores=[dict(s, score=least - 1) for s in p["scores"]]), ("KPSS",)),
                ("KPSS puanının süresi geçmiş", dict(scores=[dict(s, year=today.year - 4) for s in p["scores"]]), ("KPSS",))]
    if post.get("gender") in ("ERKEK", "KADIN") and ask("cinsiyet"):
        out.append(("öteki cinsiyet", dict(gender="ERKEK" if man else "KADIN", military="YAPTI" if man else None), ("GENDER",)))
    if post.get("age_years") and ask("yas"):
        born = [today.year - int(min(m["degerler"])[:4]) for m in measures(rules, "dogum") if m.get("ek") != "ve_once" and m.get("degerler")]
        top = int(max([post["age_years"]] + [m["en_cok"] for m in measures(rules, "yas") if m.get("en_cok")] + born))      # düzeylerin en genişi
        out.append((f"{top} yaş sınırının üstünde", dict(birthDay=day(today.year - top - 3, 1, 5)), ("AGE",)))
    if ask("ehliyet"):
        out.append(("ehliyeti yok", dict(licenses=[], hasDriving=False, licenseNone=True, licenseDates={}), ("LICENSE",)))
    if ask("deneyim") and not (post.get("experience") or {}).get("instead"):
        out.append(("deneyimi yok", dict(work=[], neverWorked=True), ("EXPERIENCE", "SPECIAL")))
    if ask("belge"):
        out.append(("belgesi yok", dict(certs=[]), ("CERTIFICATE", "SPECIAL", "EXPERIENCE")))
    if ask("boy"):
        out.append(("boyu kısa", dict(heightCm=145, weightKg=45), ("BODY",)))
    if ask("ikamet"):
        near = homes + [p.get("homeCity")] + kod.provinces(" ".join([str(post.get("place") or ""), *own, *general]))
        out.append(("başka ilde oturuyor", dict(homeCity=next((c for c in kod.ILLER if c not in near), "Kilis")), ("RESIDENCE",)))
    if ask("dil"):
        out.append(("yabancı dil puanı yok", dict(languageScore=None), ("LANGUAGE", "CERTIFICATE")))
    lowest = min((LEVELS.index(x) for x in post.get("education") or [] if x in LEVELS), default=0)
    if LEVELS.index(e) == lowest and 2 <= lowest <= 3:      # ilk okuma "en az ilköğretim"i de ORTAOGRETIM yazar: lisenin altı denenmez
        lower = person(today, LEVELS[lowest - 1], USUAL["ONLISANS"][0] if lowest == 3 else None)
        out.append(("bir alt öğrenim", dict({k: lower.get(k) for k in ("education", "departments", "highSchool")}, scores=scores({}, LEVELS[lowest - 1], today)), ("EDUCATION", "KPSS")))
    return out


def staff_questions(rec: dict, post: dict, today: dt.date, d) -> list:
    """Akademik satır: bütün alanlarını, puanlarını ve deneyimini taşıyan aday, beş dereceyle."""
    rules, age = rules_of(rec, post), min(30, (post.get("age_limit") or 99) - 2)
    names = list(post.get("fields") or []) + values(measures(rules, "akademik_alan"))[:6] + values(measures(rules, "egitim"), "bolum")[:6]
    fields = [f for f in dict.fromkeys(names) if isinstance(f, str)]
    base = dict(certs=[b["id"] for b in d.vocab.certs if b.get("id")], homeCity="Ankara", scores=scores({}, "LISANS", today),
                work=jobs_of({"experience": {"jobs": ["diger"], "job_text": "öğretim görevlisi"}}, rules, today))
    return [Q("tam", f"{x} · bütün alanlar", person(today, e, fields[0] if fields else None, age=age, academic=dict(degree=x, fields=fields, alesSay=95.0, alesSoz=95.0, alesEa=95.0, gpa=95.0), **base))
            for x, e in (("DOCENT", "DOKTORA"), ("DOKTORA", "DOKTORA"), ("DR_OGRENCI", "YUKSEK_LISANS"), ("YL", "YUKSEK_LISANS"), ("YL_OGRENCI", "LISANS"))]


# ---------------------------------------------------------------- motor

def motor_dir() -> Path:
    return Path(os.environ.get("KADRO_MOTOR") or Path.home() / ".kadrokpss" / "motor")


def ask(recs: list, lines: list, today: dt.date, academics: bool) -> dict | None:
    """lines: [(soru no, okumanın kimliği, akademikte sıra, profil)] → {soru no: (karar, yüzde, [şart satırları])}; motor çalışmadıysa None."""
    home = motor_dir()
    tmp = Path(tempfile.mkdtemp(prefix="sinama-"))
    try:
        (tmp / "okumalar" / "ilan").mkdir(parents=True)
        for r in recs:
            (tmp / "okumalar" / "ilan" / f"{r['id']}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        (tmp / "okumalar" / "portal.json").write_text(json.dumps({"ilanlar": [{k: r.get(k) for k in ("id", "institution", "title", "range")} for r in recs]}, ensure_ascii=False), encoding="utf-8")
        text = [f"{i}\t{row}\tS{n}\t{p}" if academics else f"memur|{i}|\tS{n}\t{p}" for n, i, row, p in ((n, i, row, json.dumps(p, ensure_ascii=False)) for n, i, row, p in lines)]
        (tmp / "sor.tsv").write_text("\n".join(text) + "\n", encoding="utf-8")
        name = "app.kadro.AkademikKarsilastirmaDiagTest" if academics else "app.kadro.SecenekTaramasiDiagTest"
        env = dict(os.environ, KADRO_SECENEK=str(tmp), KADRO_CIKTI="cikti", KADRO_SOR=str(tmp / "sor.tsv"), KADRO_KURAL="1", KADRO_TODAY=today.isoformat())
        java = shutil.which("java") or "/usr/bin/java"
        wait = min(SECONDS, 30 + len(lines) // 15)      # soru başına 8 ms: takılan motor boşuna beklenmesin
        r = subprocess.run(["/usr/bin/nice", "-n", "5", java, "-Xmx700m", "-cp", f"{home}/*{os.pathsep}{home}/siniflar", "Tek", name, "ask"], cwd=tmp, env=env, capture_output=True, timeout=wait)
        f = tmp / "cikti" / ("akademik-sor.txt" if academics else "sor.txt")
        if not f.is_file():
            print("Sınama yapılmadı: motor çalışmadı:", (r.stdout + r.stderr).decode("utf-8", "replace")[-300:].strip().replace("\n", " | "))
            return None
        return parsed(f.read_text(encoding="utf-8"), academics)
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        print(f"Sınama yapılmadı: {type(e).__name__}: {e}"[:200])
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def parsed(text: str, academics: bool) -> dict:
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"\S+ \[\d+\] S(\d+) \| KURAL (\S+) (\d+) \| ?(.*)" if academics else r"S(\d+) \| .* \| (\S+) (\d+)$", line)
        if m:
            cur = (m[2], int(m[3]), [m[4]] if academics and m[4] else [])
            out.setdefault(int(m[1]), cur)      # aynı kadronun birkaç yeri: ilki yeter
            cur = out[int(m[1])] if out[int(m[1])] is cur else None
        elif cur and not academics and line.startswith("      "):
            cur[2].append(line.strip())
    return out


# ---------------------------------------------------------------- karar

def reacts(why: list, heads: tuple) -> bool:
    return any(re.match(rf"(?:{'|'.join(heads)}) (?:FAIL|WARN)", w) for w in why)


def findings(asked: dict, got: dict) -> list:
    """[[tür, ad, açıklama]]: bir kadronun soruları ({soru no: Q}, dayanak da soru no) ve motorun cevapları."""
    full = [n for n, q in asked.items() if q.kind == "tam" and n in got]
    if full and all(got[n][0] == "BLOCKED" for n in full):
        if all(WEAK in asked[n].heads and got[n][2] and all(w.startswith("EDUCATION") for w in got[n][2] if " FAIL" in w) for n in full):
            return []       # kimsenin okulu uymadı ama uyan okul da kurulamadı: kural yanlış denemez
        return [["kimse", asked[full[0]].name, "; ".join(w for w in got[full[0]][2] if " FAIL" in w)[:300]]]
    out = []
    for n, q in asked.items():
        tier, percent, why = got.get(n) or ("", 0, [])
        if q.kind == "bolum" and tier == "BLOCKED" and any(w.startswith("EDUCATION FAIL") for w in why):
            out.append([q.kind, q.name, next(w for w in why if w.startswith("EDUCATION FAIL"))[:300]])
        elif q.kind == "ilgisiz" and tier == "FULL":
            out.append([q.kind, q.name, "Tam Uygun çıkıyor"])
        elif q.kind == "eksik" and tier not in ("", "BLOCKED") and got.get(q.base, ("BLOCKED",))[0] != "BLOCKED" and percent >= got[q.base][1] and not reacts(why, q.heads):
            out.append([q.kind, q.name, f"%{percent}, şartı taşıyan adayla aynı"])
    return out


def same_posts(rec: dict) -> list:
    """[(ilk sıra, o kadroyla aynı şartları taşıyan bütün sıralar)]: yeri ya da sayısı farklı kadrolar bir kez denenir."""
    groups = {}
    for i, p in enumerate(posts(rec)):
        if isinstance(p, dict) and p.get("kural"):
            k = json.dumps({a: b for a, b in p.items() if a not in ("place", "places", "count", "code", "no", "title", "sozluk", "kod", "kodlu", "faculty", "grade")}, ensure_ascii=False, sort_keys=True)
            groups.setdefault(k, []).append(i)
    return [(v[0], v) for v in groups.values()]


def single(rec: dict, i: int) -> dict:
    """Okumanın tek kadroluk kopyası (motorun cevabı hangi kadronun, belli olsun), yalnız o kadronun kurallarıyla."""
    p, res = posts(rec)[i], dict(rec["result"], declared_total=None)
    res["positions"] = [dict(p, kural=list(range(len(rules_of(rec, p))))) if p.get("kural") else p]
    if res.get("kurallar"):
        res["kurallar"] = dict(res["kurallar"], sartlar=rules_of(rec, p))
    return dict(rec, id=f"{rec['id'][:16]}{i:04d}", result=res)


def test(todo: list, d, today: dt.date, engine=ask) -> dict:
    """todo: [(iz, okuma)] → {kimlik: {"iz", "kuralsiz": {sıra: [bulgu]}}}; sonuç alınamayan okuma yazılmaz."""
    recs, lines, plan, n = {False: [], True: []}, {False: [], True: []}, {}, 0
    for mark, rec in todo:
        staff, mine = academic(rec), []
        try:
            for i, same in same_posts(rec):
                one = rec if staff else single(rec, i)
                mine.append((same, one, i if staff else 0, (staff_questions if staff else exam_questions)(rec, posts(rec)[i], today, d)))
        except Exception as e:  # noqa: BLE001 - beklenmedik yazılmış bir okuma ötekilerin denenmesini durdurmaz
            print(f"Sınama: {rec['id'][:8]} denenemedi: {type(e).__name__}: {e}"[:200])
            continue
        plan[rec["id"]] = mark, []
        recs[staff] += [rec] if staff else [one for _, one, _, _ in mine]
        for same, one, row, qs in mine:
            plan[rec["id"]][1].append((same, {n + k: q._replace(base=None if q.base is None else n + q.base) for k, q in enumerate(qs)}))
            lines[staff] += [(n + k, one["id"], row, q.who) for k, q in enumerate(qs)]
            n += len(qs)
    got = {}
    for staff, every in lines.items():
        for k in range(0, len(every), LINES):       # büyük ilan parça parça sorulur: motorun belleği 500 kadroya yetmiyor
            part = every[k:k + LINES]
            ids = {i for _, i, _, _ in part}
            got.update(engine([r for r in recs[staff] if r["id"] in ids], part, today, staff) or {})
    return {lid: {"iz": mark, "kuralsiz": {str(j): f for same, asked in mine for f in [findings(asked, got)] if f for j in same}}
            for lid, (mark, mine) in plan.items() if all(not asked or any(k in got for k in asked) for _, asked in mine)}      # motorun bulamadığı kadro denenmiş sayılmaz


def alive(today: dt.date, engine) -> bool:
    """Motor bilinen küçük bir soruyu cevaplıyor mu? Cevaplamıyorsa hata okumada değil motordadır, hiçbir okumaya yazılmaz."""
    post = {"title": "MEMUR", "count": 1, "education": ["LISANS"], "kpss_types": ["P3"], "min_score": 60, "departments": [], "any_department": True}
    one = {"schema": 2, "id": "0" * 20, "institution": "DENEME", "title": "1 MEMUR", "range": "", "read_at": "2026-01-01T00:00:00Z", "result": {"positions": [post], "general_conditions": []}}
    return bool(engine([one], [(0, one["id"], 0, person(today, "LISANS", "İşletme", scores=scores(post, "LISANS", today)))], today, False))


def trouble(saved: dict) -> str:
    """Denemenin kapalı kaldığı durum (ai/saglik.json "sinama"); yoksa boş."""
    if not SINAMA:
        return ""
    if not (motor_dir() / "core-jvm.jar").is_file():
        return "motor klasörü yok, yeni okumalar denenmeden yayınlanıyor"
    left = sorted(i[:8] for i, e in saved["olmadi"].items() if e[1] >= FAILS)
    return f"denenemeyen okuma: {', '.join(left)}"[:300] if left else ""


def step(folder: Path, untested: list, saved: dict, d, today: dt.date = None, engine=None) -> bool:
    """Denenmemiş okumaları dener, kararları yazar. Kuralsız bırakılacak kadro çıktıysa True: okumalar yeniden bağlanmalı. Hata yükseltmez."""
    if not SINAMA or not untested:
        return False
    if engine is None and not (motor_dir() / "core-jvm.jar").is_file():
        print("Sınama yapılmadı: motor yok (~/.kadrokpss/motor)")
        return False
    try:
        today, engine = today or okuyucu.tr_now().date(), engine or ask
        old, failed, fresh, again, size = saved["ilanlar"], saved["olmadi"], [], [], 0
        # Bulgusu bilinen okuma öne: içeriği değişince bozuk kuralı sırasını beklerken yayına dönmesin.
        for mark, rec in sorted(untested, key=lambda x: not (old.get(x[1]["id"]) or {}).get("kuralsiz")):
            days, was = okuyucu.round_days(rec.get("range") or "", today), failed.get(rec["id"]) or ["", 0, ""]
            if days and days[1] < today:
                continue
            if was[0] == mark:      # sonuç alınamamış okuma tek başına yeniden denenir: ötekileri tutmasın
                again += [(mark, rec)] if was[1] < FAILS or was[2] != today.isoformat() else []
            elif len(fresh) < PER_RUN and (not fresh or size + len(same_posts(rec)) <= POSTS):
                fresh.append((mark, rec))
                size += len(same_posts(rec))
        queue, got, done, until = [fresh] * bool(fresh) + [[x] for x in again], {}, 0, time.monotonic() + 2 * SECONDS
        while queue and time.monotonic() < until:
            group = queue.pop(0)
            new = test(group, d, today, engine)
            got.update(new)
            left = [x for x in group if x[1]["id"] not in new]
            if left and not new and not alive(today, engine):
                print("Sınama yapılmadı: motor en küçük soruyu da cevaplamıyor")
                break
            if len(group) > 1:
                queue = [[x] for x in left] + queue     # hangisinin cevapsız bıraktığı tek tek denenince belli olur
            else:
                for mark, rec in left:
                    was = failed.get(rec["id"]) or ["", 0, ""]
                    failed[rec["id"]], done = [mark, was[1] + 1 if was[0] == mark else 1, today.isoformat()], done + 1
        for lid, e in got.items():
            old[lid] = e
            failed.pop(lid, None)
        for box in (old, failed):
            for lid in [x for x in box if not (okuyucu.RESULTS / f"{x}.json").exists()]:
                box.pop(lid)
        if got or done:
            okuyucu.write_atomic(folder / FILE, json.dumps(saved, ensure_ascii=False, indent=1, sort_keys=True))
        bad = {i: e["kuralsiz"] for i, e in got.items() if e["kuralsiz"]}
        print(f"Sınama: {len(got)} okuma örnek kişilerle denendi, {len(bad)} okumada kuralsız bırakılan kadro var" + (f", {done} okuma cevapsız kaldı" if done else ""))
        for i, rows in bad.items():
            for r, f in list(rows.items())[:5]:
                print(f"    {i[:8]} kadro {r}: {' | '.join(f[0])}"[:300])
        return bool(bad)
    except Exception as e:  # noqa: BLE001 - sınamanın hatası okumayı ve yüklemeyi durdurmaz
        print(f"Sınama yarıda kaldı: {type(e).__name__}: {e}"[:200])
        return False
