# -*- coding: utf-8 -*-
"""Kapı (2026-12-19): her okuma, telefonların onu NASIL anladığına bakılarak denenir. Yapay zekâ çağrısı yapmaz.

Neden: okuyucu ilanı doğru okuyor, ama bazı şartlar okumada serbest cümle olarak duruyor ve telefon o cümleyi kendi
kalıplarıyla yeniden okuyor. Cümle telefonun beklemediği bir sözle yazılmışsa telefon şartı HİÇ görmüyor: belgesi olmayan
adaya "Tam Uygun" çıkıyor. Bunu bugüne kadar kullanıcılar fark ediyordu.

Nasıl: okumanın her kadrosu tek başına bir okuma yapılır (bölüm şartı kapatılır: o, motor denetiminin ve sözlüğün işidir).
Kadroda gerçek bir şart cümlesi ya da alanı varsa (sertifika, ikamet, deneyim, sürücü belgesi, yabancı dil puanı, boy,
üst öğrenim yasağı, "KPSS aranmaz") aynı kadro o şart ÇIKARILMIŞ haliyle bir kez daha yazılır. İkisi de telefonun motoruna
(denetim.jar; kapi/Kapi.java onu çağırır) o şartı TAŞIMAYAN hazır adaylarla sorulur: belgesi, deneyimi, ehliyeti, dil puanı
ve boy bilgisi olmayan, başka ilde oturan adaylar; üst öğrenim yasağı için kadronun düzeyinden yüksek mezun; "KPSS
aranmaz" için KPSS'ye girmemiş aday. Şart çıkarılınca hiçbir adayın sonucu değişmiyorsa telefon o şartı görmüyordur:
kadro işaretlenir (kod "kapi"). Sonuç yalnızca bilgi satırında değişiyorsa (karar ve yüzde aynı) yine işaretlenir.

Kapı okumayı DEĞİŞTİRMEZ ve yayını durdurmaz (mağazadaki sürümlerde uzaktan askıya alma yok): işaret denetimin
çözülemeyenler listesine girer (bir kez e-posta, ai/denetim_rapor.json). Çaresi çoğu kez yapay_zeka/kalip.py'ye bir kural
ya da sözlüğe bir girdidir; adı bilinmeyen sertifikada kalıp çevirisi zaten kendiliğinden "belge istiyor" cümlesini ekler.
Motor ya da derleyici yoksa kapı çalışmaz, söyler ve hiçbir şeyi işaretlemez (denetimin geri kalanı sürer).
KAPI = False: kapı kapalı.
"""
import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import kalip

KAPI = True
SOURCE = Path(__file__).resolve().parent / "kapi" / "Kapi.java"
LEVELS = {"ILKOGRETIM": 0, "ORTAOGRETIM": 1, "ONLISANS": 2, "LISANS": 3, "YUKSEK_LISANS": 4, "DOKTORA": 5}
EDUS = ("ORTAOGRETIM", "ONLISANS", "LISANS")
# Adayın oturduğu il: kadronun cümlelerinde adı geçmeyen ilki (ikamet şartını taşımasın).
CITIES = ("Bartın", "Kilis", "Ardahan", "Tunceli", "Bayburt")
CHUNK = 120

lower = kalip.lower

TERCIH = re.compile(r"tercih(?:en|\s+sebeb|\s+neden|\s+edil)|avantaj|öncelik")
EXP = re.compile(r"(?:en\s+az|asgari|en\s+azından)[^.;]{0,60}?(?:yıl|ay|gün)\w*[^.;]{0,160}?(?:deneyim|tecrübe|çalışmış|çalışıyor|görev\s+yap|hizmet\w*\s+(?:bulun|ol|süre))"
                 r"|(?:deneyim|tecrübe)\w*\s+(?:sahibi|sahip)\s+ol|(?:deneyim|tecrübe)\w*\s+(?:şart|zorunlu|gerek)")
# "Deneyim şartı yoktur" bir şart değildir; "halen sözleşmeli er olanlar için en az üç yıl …" yalnızca o gruba yazılmıştır.
NONE = re.compile(r"şart\w*\s+(?:yok|aranma|bulunmama|değil)|gerekme[zm]|zorunlu\s+değil")
SOME = re.compile(r"^[^.:;]{0,90}?(?:olan|bulunan|aday|başvuran|personel|mezun)\w*\s+için(?:\s|:|,)")
DRIVE = re.compile(r"sınıf\w*\s+(?:sürücü\s+belge|ehliyet)|(?:sürücü\s+belge|ehliyet)\w*(?:['’]\w+)?\s+(?:sahibi|sahip|olmak|bulun|almış)|"
                   r"(?:sürücü\s+belge|ehliyet)\w*\s+(?:şart|zorunlu|gerek)")
LANG = re.compile(r"(?:\byds\b|yökdil|e-yds|toefl|ielts|yabancı\s+dil\w*\s+(?:sınav|puan))[^.;]{0,140}?en\s+az[^.;]{0,60}?(?:puan|düzey|seviye)[^.;]{0,60}?"
                  r"(?:almış|sahip|olmak|belgele|ibraz|şart)")
HEIGHT = re.compile(r"\bboy\w*[^.;]{0,80}?(?:\d{3}\s*(?:cm|santim)|\d[.,]\d{2}\s*(?:m\b|metre))|(?:\d{3}\s*(?:cm|santim)|\d[.,]\d{2}\s*(?:m\b|metre))[^.;]{0,60}?\bboy")


def epoch(d: dt.date) -> int:
    return (d - dt.date(1970, 1, 1)).days


def warning_sentence() -> str:
    import sozluk
    return sozluk.BELGE_GERI


# ---------------------------------------------------------------- şart türleri (Mac'in gördüğü)

def is_certificate(s: str, warning: str) -> bool:
    """Sahip olunacak bir sertifika / yetki belgesi / ruhsat isteyen cümle (evrak ve "tercihen" değil)."""
    l = lower(s).strip()
    if l == lower(warning):
        return True
    if not kalip.DOC_CERT.search(l) or kalip.DOC_PAPER.search(l) or kalip.P_DOC_SOME.search(l):
        return False
    bare = re.sub(r"\([^()]*\)", " ", l)
    if kalip.P_DOC_REFUSE.search(bare):
        return False
    # Öğrenim cümlesi; belge sözü yalnızca parantez içinde ("… başarı belgesine sahip olanlar dahil", kod.MEZUN ile aynı kural).
    if "mezun" in bare and not kalip.DOC_CERT.search(bare):
        return False
    return l.startswith("belge:") or bool(kalip.DOC_HOLD.search(l))


def is_residence(s: str) -> bool:
    l = lower(s)
    if "ikamet" not in l or kalip.P_RES_NEG.search(l) or kalip.P_RES_NOT.search(l):
        return False
    return bool(kalip.RES_TAIL.search(l)) or kalip.phone_residence(s)


def is_experience(s: str) -> bool:
    l = lower(s)
    return bool(EXP.search(l)) and not TERCIH.search(l) and not NONE.search(l) and not SOME.search(l)


def is_driving(s: str) -> bool:
    l = lower(kalip.no_legal_licence(s))  # "medeni hakları kullanma ehliyeti" sürücü belgesi değildir
    return bool(DRIVE.search(l)) and not TERCIH.search(l) and not re.search(r"fotokopi|aslı\s+ve|sureti", l)


def is_language(s: str) -> bool:
    l = lower(s)
    return bool(LANG.search(l)) and not TERCIH.search(l)


def is_height(s: str) -> bool:
    return bool(HEIGHT.search(lower(s)))


def is_higher_ban(s: str) -> bool:
    return kalip.bars_higher(s) or bool(kalip.P_UST.search(lower(s)))


def is_kpss_free(s: str) -> bool:
    l = lower(s)
    return bool(kalip.P_KPSS.search(l) or kalip.KPSS_SAYS.search(l))


# tür → (cümle sınayıcı, kadronun boşaltılacak alanları, Türkçe adı)
KINDS = {
    "belge": (None, (), "sertifika / yetki belgesi"),
    "ikamet": (is_residence, (), "ikamet"),
    "deneyim": (is_experience, ("experience",), "deneyim"),
    "ehliyet": (is_driving, ("license_classes",), "sürücü belgesi"),
    "dil": (is_language, (), "yabancı dil puanı"),
    "boy": (is_height, (), "boy"),
    "ust-ogrenim": (is_higher_ban, (), "üst öğrenim yasağı"),
    "kpss-siz": (is_kpss_free, (), "KPSS aranmaz"),
}


# Telefonun bu türe tepki verdiği şart başlıkları (CondKey); şartı taşımayan adayda biri FAIL / WARN ise şart görülmüştür.
REACTS = {
    "belge": {"CERTIFICATE"}, "ikamet": {"RESIDENCE"}, "deneyim": {"EXPERIENCE", "SPECIAL"}, "ehliyet": {"LICENSE"},
    "dil": {"LANGUAGE", "CERTIFICATE"}, "boy": {"BODY"},
}
BAD = ("FAIL", "WARN")
# Telefonun ancak bu motor sürümünden sonra anladığı türler. Daha eski motorla (denetim.jar = mağazadaki sürüm) denenmez:
# her kadro işaretlenirdi ve Mac'te yapılacak bir şey yoktur. Üst öğrenim yasağı: mağazadaki motor (60) Mac okumasındaki
# yasağı hiç uygulamıyor (2026-12-14 denetimi, 3. bulgu); 61'de düzeltildi, güncellemeyle gelir.
SINCE = {"ust-ogrenim": 61}


def sentences(items) -> list:
    return [s for s in items if isinstance(s, str) and s.strip()] if isinstance(items, list) else []


def test_of(kind: str, warning: str):
    return (lambda s: is_certificate(s, warning)) if kind == "belge" else KINDS[kind][0]


def found(kind: str, post: dict, general, warning: str) -> list:
    """Kadroda bu türden duran şartlar: cümleler ve dolu alanlar («alan adı» diye)."""
    test = test_of(kind, warning)
    if kind == "kpss-siz" and (post.get("kpss_types") or post.get("min_score") is not None):
        return []
    out = [s for s in sentences(post.get("other_conditions")) + sentences(general) if test(s)]
    out += [f"«{f}» {json.dumps(post[f], ensure_ascii=False)[:120]}" for f in KINDS[kind][1] if post.get(f)]
    return out


# Kapının türü → kod dilindeki tür (kod.py). Sürücü belgesinin kodu da "belge"dir, kimliği yalnızca "ehliyet" olandır.
CODE_OF = {"belge": "belge", "ehliyet": "belge", "ikamet": "ikamet", "ust-ogrenim": "ust_ogrenim_yok", "kpss-siz": "kpss_yok"}


def code_kind(c) -> str:
    """Bir kodun kapıdaki türü; kapının denemediği kod ("kontrol" gibi) için boş."""
    t = c.get("tur") if isinstance(c, dict) else None
    if t == "belge":
        return "ehliyet" if c.get("kimlik") == ["ehliyet"] else "belge"
    return next((k for k, v in CODE_OF.items() if v == t), "")


def strip(kinds, post: dict, general, warning: str):
    """(kadro, genel şartlar): verilen türlerin cümleleri, alanları ve kodları çıkarılmış. Kod kalsaydı şart çıkarılmış
    kadroda da görünürdü: kapı "telefon şartı görmüyor" sanıp okumaya "kontrol" kodu ekliyordu (2026-12-21, İŞKUR'da en çok
    öğrenimi olan ilanlarda kimse Tam Uygun olamıyordu)."""
    tests = [test_of(k, warning) for k in kinds]
    fields = [f for k in kinds for f in KINDS[k][1]]

    def keep(s):
        return not (isinstance(s, str) and any(t(s) for t in tests))
    p = dict(post)
    if isinstance(p.get("other_conditions"), list):
        p["other_conditions"] = [s for s in p["other_conditions"] if keep(s)]
    for f in fields:
        p[f] = [] if isinstance(p.get(f), list) else None
    if isinstance(p.get("kod"), list):
        p["kod"] = [c for c in p["kod"] if code_kind(c) not in kinds]
    g = [s for s in general if keep(s)] if isinstance(general, list) else general
    return p, g


# ---------------------------------------------------------------- adaylar

def profile(today: dt.date, city: str, edu: str, gender: str, **kw) -> dict:
    p = {"birthDay": epoch(dt.date(today.year - 25, 6, 1)), "gender": gender, "education": edu, "onboarded": True, "publicJob": "NONE",
         "retired": False, "orgunStudent": False, "homeCity": city, "licenseNone": True, "neverWorked": True,
         "scores": [{"type": t, "score": 95.0, "year": y} for t in ("P3", "P93", "P94") for y in (today.year - 2, today.year - 1, today.year)]}
    if gender == "ERKEK":
        p["military"] = "YAPTI"
    if edu == "ORTAOGRETIM":
        p["highSchool"] = "GENEL"
    else:
        p["departments"] = ["İşletme / İşletmecilik"]
    p.update(kw)
    return p


def candidates(today: dt.date, city: str) -> list:
    """[(ad, tür kümesi ya da None = yalın aday, düzey, profil)]. Yalın aday: okulu, puanı, yaşı tutar; belgesi, deneyimi,
    ehliyeti, dil puanı, boy bilgisi yoktur, başka ilde oturur. Üçüncü düzeyin adayı alt düzeyin puan türlerini de taşır
    (üst öğrenim yasağı ancak böyle denenir)."""
    out = [(f"yalın {e} {g}", None, e, profile(today, city, e, g)) for e in EDUS for g in ("ERKEK", "KADIN")]
    out += [(f"KPSS'siz {e}", {"kpss-siz"}, e, profile(today, city, e, "ERKEK", scores=[], noKpss=True)) for e in EDUS]
    # Boy şartı: boyunu yazmamış adaya telefon yalnızca "boyunuzu ekleyin" der; şartı okuyup okumadığı kısa adayla anlaşılır.
    out += [(f"kısa {e} {g}", {"boy"}, e, profile(today, city, e, g, heightCm=150, weightKg=45)) for e in EDUS for g in ("ERKEK", "KADIN")]
    return out


def relevant(kind: str, post: dict, people: list) -> list:
    """Bu türü deneyecek adayların adları."""
    if kind in ("kpss-siz", "boy"):
        return [n for n, kinds, _, _ in people if kinds and kind in kinds]
    bare = [(n, e) for n, kinds, e, _ in people if kinds is None]
    if kind == "ust-ogrenim":
        levels = [LEVELS[x] for x in post.get("education") or [] if x in LEVELS]
        top = max(levels) if levels else None
        return [n for n, e in bare if top is not None and LEVELS[e] > top]
    return [n for n, _ in bare]


# ---------------------------------------------------------------- motor

def jar_path():
    for p in (os.environ.get("KADRO_DENETIM_JAR"), Path.home() / ".kadrokpss" / "denetim.jar"):
        if p and Path(p).is_file():
            return Path(p)
    return None


def classes_dir() -> Path:
    return Path(os.environ.get("KADRO_KAPI_SINIF") or Path.home() / ".kadrokpss" / "kapi-siniflar")


def compiled(jar: Path):
    """Kapi.class'ın klasörü; kaynak ya da jar daha yeniyse yeniden derlenir. Derlenemiyorsa None (nedeni yazılır)."""
    out = classes_dir()
    cls = out / "Kapi.class"
    try:
        if cls.is_file() and cls.stat().st_mtime >= max(SOURCE.stat().st_mtime, jar.stat().st_mtime):
            return out
        out.mkdir(parents=True, exist_ok=True)
        javac = shutil.which("javac") or "/usr/bin/javac"
        p = subprocess.run([javac, "-cp", str(jar), "-d", str(out), str(SOURCE)], capture_output=True, timeout=300)
        if p.returncode != 0 or not cls.is_file():
            print("Kapı derlenemedi:", p.stderr.decode("utf-8", "replace")[:300])
            return None
        return out
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"Kapı derlenemedi: {type(e).__name__}: {e}"[:300])
        return None


def probe(files: list, people: list, today: dt.date):
    """{dosya adı: {aday adı: karar}}; motor çalıştırılamıyorsa None."""
    jar = jar_path()
    cls = compiled(jar) if jar else None
    if not cls:
        if not jar:
            print("Kapı çalışmadı: denetim.jar yok")
        return None
    java = shutil.which("java") or "/usr/bin/java"
    out = {}
    if not files:
        return out
    who = Path(files[0]).parent / "adaylar.json"
    who.write_text(json.dumps([{"ad": n, "profil": p} for n, _, _, p in people], ensure_ascii=False), encoding="utf-8")
    for i in range(0, len(files), CHUNK):
        try:
            p = subprocess.run([java, "-cp", f"{jar}{os.pathsep}{cls}", "Kapi", "--adaylar", str(who), "--bugun", today.isoformat()]
                               + [str(f) for f in files[i:i + CHUNK]], capture_output=True, timeout=600)
            if p.returncode != 0:
                print("Kapı çalışmadı:", p.stderr.decode("utf-8", "replace")[:300])
                return None
            for item in json.loads(p.stdout.decode("utf-8")):
                out[Path(item["file"]).name] = item
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
            print(f"Kapı çalışmadı: {type(e).__name__}: {e}"[:300])
            return None
    return out


# ---------------------------------------------------------------- karar

def weight(v: dict):
    """Kararı etkileyen kısım: sonuç, yüzde ve tutmayan şartlar (tutanlar ve bilgi satırları sayılmaz)."""
    return v.get("tier"), v.get("percent"), sorted((c.get("key"), c.get("check"), c.get("summary")) for c in v.get("conds") or []
                                                   if c.get("check") not in ("OK", "INFO"))


def shown(v: dict):
    return sorted((c.get("key"), c.get("check"), c.get("summary")) for c in v.get("conds") or [])


def reacts(kind: str, v: dict) -> bool:
    """Telefon bu türün şartını bu adayda eksik saydı mı."""
    return any(c.get("key") in REACTS[kind] and c.get("check") in BAD for c in v.get("conds") or [])


def asks_kpss(v: dict) -> bool:
    return any(c.get("key") == "KPSS" and c.get("check") in BAD for c in v.get("conds") or [])


def single(rec: dict, post: dict, general, today: dt.date) -> dict:
    """Okumanın tek kadroluk hali: bölüm şartı kapalı, başvuru açık."""
    q = dict(post)
    q["any_department"], q["departments"], q["department_kpss"] = True, [], []
    x = dict(rec["result"])
    x["positions"], x["general_conditions"], x["declared_total"] = [q], general, None
    x["apply_start"], x["apply_end"] = (today - dt.timedelta(days=3)).isoformat(), (today + dt.timedelta(days=10)).isoformat()
    out = dict(rec)
    out["result"] = x
    return out


def judge(recs: list, today=None, engine=probe, coder=None) -> dict:
    """{ilan kimliği: [işaret]}; işaret: {"satir", "kadro", "tur", "nasil" ("gormuyor" | "yalniz-bilgi"), "sartlar": [...]}.
    Kapı çalıştırılamadıysa None. Akademik ve kadrosuz okumalar atlanır.
    coder: verilirse denenen her tek kadroluk okumanın sonucuna uygulanır (kod.coder: kod.py'nin kodlarını yazar; çağrı
    coder(tek kadroluk sonuç, okumanın bütün sonucu, kadronun sırası)): kod dilini anlayan motorla, şartın KOD olarak da görülüp
    görülmediği böyle denenir."""
    if not KAPI:
        return {}
    today = today or dt.date.today()
    warning = warning_sentence()
    tmp = Path(tempfile.mkdtemp(prefix="kapi-"))
    try:
        plan, files = [], []
        text = " ".join(lower(json.dumps(rec.get("result") or {}, ensure_ascii=False)) for rec in recs)
        city = next((c for c in CITIES if lower(c) not in text), CITIES[0])
        people = candidates(today, city)
        for n, rec in enumerate(recs):
            x = rec.get("result") or {}
            if x.get("academic") or not isinstance(x.get("positions"), list):
                continue
            everyone = x.get("general_conditions") if isinstance(x.get("general_conditions"), list) else []
            named = {k: kalip.named_posts(s, x["positions"]) for k, s in enumerate(everyone) if isinstance(s, str)} if all(isinstance(q, dict) for q in x["positions"]) else {}
            for i, post in enumerate(x["positions"]):
                if not isinstance(post, dict):
                    continue
                # Başka kadronun adını anan genel şart bu kadronun şartı değildir ("Temizlik görevlisi için yalnızca … başvurabilir").
                general = [s for k, s in enumerate(everyone) if not named.get(k) or i in named[k]]
                kinds = {k: found(k, post, general, warning) for k in KINDS}
                kinds = {k: v for k, v in kinds.items() if v and relevant(k, post, people)}
                if not kinds:
                    continue
                # Yalın kadro: bütün bu şartlar çıkarılmış. Her tür için bir de yalnızca o türün şartını taşıyan kadro yazılır:
                # başka bir şartın reddi (deneyimi yok → Uygun Değil) denenen şartı gizlemesin.
                for name, drop in [("yalin", set(kinds))] + [(k, set(kinds) - {k}) for k in kinds]:
                    p, g = strip(drop, post, general, warning)
                    f = tmp / f"{n}-{i}-{name}.json"
                    one = single(rec, p, g, today)
                    if coder:
                        coder(one["result"], x, i)
                    f.write_text(json.dumps(one, ensure_ascii=False), encoding="utf-8")
                    files.append(f)
                plan.append((rec.get("id"), n, i, post, kinds))
        if not files:
            return {}
        got = engine(files, people, today)
        if got is None:
            return None
        motor = max([v.get("motor") for v in got.values() if isinstance(v.get("motor"), int)] or [-1])
        out = {}
        for lid, n, i, post, kinds in plan:
            bare = (got.get(f"{n}-{i}-yalin.json") or {}).get("adaylar")
            if not bare:
                continue  # motor bu kadroyu değerlendiremedi: motor denetiminin işi
            for k, why in kinds.items():
                if 0 <= motor < SINCE.get(k, 0):
                    continue
                own = (got.get(f"{n}-{i}-{k}.json") or {}).get("adaylar")
                names = [x for x in relevant(k, post, people) if own and x in bare and x in own]
                if not names:
                    continue
                if k == "kpss-siz":
                    # Kadro "KPSS aranmaz" diyor: KPSS'ye girmemiş adaydan puan istenmemeli.
                    asked = [x for x in names if asks_kpss(own[x])]
                    if asked:
                        out.setdefault(lid, []).append({"satir": i, "kadro": str(post.get("title") or "")[:80], "tur": k, "nasil": "puan-istiyor",
                                                        "sartlar": why[:3], "karar": own[asked[0]].get("tier")})
                    continue
                # Görülmüş sayılır: şartı taşımayan adaylardan birinde telefon o başlıkta eksik buldu ya da şart eklenince
                # kararı etkileyen bir şey değişti. İkisi de yoksa telefon şartı görmüyordur.
                # (Üst öğrenim yasağında yalnız ikincisi: üst düzey mezununu telefon yasak olmadan da başka nedenle uyarabilir.)
                if any((k != "ust-ogrenim" and reacts(k, own[x])) or weight(own[x]) != weight(bare[x]) for x in names):
                    continue
                how = "yalniz-bilgi" if any(shown(own[x]) != shown(bare[x]) for x in names) else "gormuyor"
                out.setdefault(lid, []).append({"satir": i, "kadro": str(post.get("title") or "")[:80], "tur": k, "nasil": how, "sartlar": why[:3],
                                                "karar": own[names[0]].get("tier")})
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


RANK = {"FULL": 4, "PARTIAL": 3, "LOW": 2, "BLOCKED": 1}


def bad_keys(verdict: dict) -> set:
    return {c.get("key") for c in verdict.get("conds") or [] if c.get("check") in BAD}


def looser(recs: list, coder, today=None, engine=probe):
    """Kodlar hiçbir adayın kararını İYİLEŞTİRMEMELİ: her kadro bir kez kodsuz, bir kez kodlu sorulur; şartı taşımayan bir
    aday kodlu halde daha iyi karar alıyorsa ya da kodsuz halde eksik bulunan bir başlık (belge, ikamet …) kodlu halde
    kayboluyorsa kod o kadroda bir şartı düşürüyordur. [{"id", "satir", "kadro", "aday", "kodsuz", "kodlu", "kaybolan"}]; motor
    çalışmadıysa None. Kod taşımayan kadro sorulmaz. (Telefonun yanlış gördüğü şartı kaldıran elle kod da burada görünür:
    liste gözden geçirmek içindir.)"""
    today = today or dt.date.today()
    tmp = Path(tempfile.mkdtemp(prefix="kapi-kod-"))
    try:
        text = " ".join(lower(json.dumps(rec.get("result") or {}, ensure_ascii=False)) for rec in recs)
        city = next((c for c in CITIES if lower(c) not in text), CITIES[0])
        # Boyu tutan ama kilosu tutmayan aday da sorulur: boy-kilo tablosunu kendisi okuyan motorda kod, kilo reddini uyarıya
        # düşürmemeli (2026-12-19'da böyle bir kod ölçüldü ve kaldırıldı).
        people = candidates(today, city) + [(f"kilolu {e}", ("kilo",), e, profile(today, city, e, "ERKEK", heightCm=175, weightKg=130)) for e in EDUS]
        plan, files = [], []
        for n, rec in enumerate(recs):
            x = rec.get("result") or {}
            if x.get("academic") or not isinstance(x.get("positions"), list):
                continue
            general = x.get("general_conditions") if isinstance(x.get("general_conditions"), list) else []
            for i, post in enumerate(x["positions"]):
                if not isinstance(post, dict):
                    continue
                plain = single(rec, post, general, today)
                coded = copy.deepcopy(plain)
                coder(coded["result"], x, i)
                if coded == plain:
                    continue
                for name, one in (("kodsuz", plain), ("kodlu", coded)):
                    f = tmp / f"{n}-{i}-{name}.json"
                    f.write_text(json.dumps(one, ensure_ascii=False), encoding="utf-8")
                    files.append(f)
                plan.append((rec.get("id"), n, i, post))
        if not files:
            return []
        got = engine(files, people, today)
        if got is None:
            return None
        out = []
        for lid, n, i, post in plan:
            a = (got.get(f"{n}-{i}-kodsuz.json") or {}).get("adaylar") or {}
            b = (got.get(f"{n}-{i}-kodlu.json") or {}).get("adaylar") or {}
            for who in a:
                ra, rb = RANK.get((a[who] or {}).get("tier")), RANK.get((b.get(who) or {}).get("tier"))
                # Karar iyileşti ya da telefonun eksik bulduğu bir başlık kodla kayboldu.
                gone = sorted(bad_keys(a[who]) - bad_keys(b.get(who) or {}))
                if ra and rb and (rb > ra or gone):
                    out.append({"id": lid, "satir": i, "kadro": str(post.get("title") or "")[:80], "aday": who,
                                "kodsuz": a[who].get("tier"), "kodlu": b[who].get("tier"), "kaybolan": gone})
                    break
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def texts(found_flags: list) -> list:
    """Bir ilanın işaretleri, denetim raporuna yazılacak cümleler (en çok 8; gerisi sayılır)."""
    out = []
    for x in found_flags[:8]:
        how = {"gormuyor": "telefon bu şartı görmüyor", "puan-istiyor": "telefon yine de KPSS puanı istiyor"}.get(
            x["nasil"], "telefon bu şartı yalnızca bilgi satırı olarak gösteriyor, karara katmıyor")
        out.append(f"\"{x['kadro']}\" kadrosunda {KINDS[x['tur']][2]} şartı var, {how} (şartı taşımayan adayın sonucu: {x['karar']}): {x['sartlar'][0]}"[:600])
    if len(found_flags) > 8:
        out.append(f"… ve aynı durumda {len(found_flags) - 8} kadro daha.")
    return out


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Kapıyı bir klasördeki okumalarda çalıştırır; hiçbir dosya yazmaz.")
    ap.add_argument("klasor", nargs="?", help="okuma klasörü (varsayılan: ai/ilan)")
    ap.add_argument("--bugun")
    a = ap.parse_args()
    folder = Path(a.klasor) if a.klasor else Path(__file__).resolve().parent.parent / "ai" / "ilan"
    recs = []
    for f in sorted(folder.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(rec, dict) and isinstance(rec.get("result"), dict):
            rec.setdefault("id", f.stem)
            recs.append(rec)
    got = judge(recs, dt.date.fromisoformat(a.bugun) if a.bugun else None)
    if got is None:
        return
    by = {r["id"]: r for r in recs}
    rows = sum(len(v) for v in got.values())
    print(f"Kapı: {len(recs)} okuma, {len(got)} okumada {rows} işaret")
    for lid, flags in got.items():
        print(f"{lid} | {by[lid].get('institution', '')} | {by[lid].get('title', '')}"[:160])
        for t in texts(flags):
            print("    " + t)


if __name__ == "__main__":
    main()
