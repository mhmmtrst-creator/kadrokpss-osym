# -*- coding: utf-8 -*-
"""Kural dili (2026-12-22, kullanıcının isteği: "Claude nasıl okuyorsa telefonda da öyle görünsün").

Bugüne kadar Mac şartları telefona cümle olarak yazıyordu, telefon cümleyi kendi kalıplarıyla yeniden yorumluyordu ve hataların
çoğu orada çıkıyordu. Burada şartı Claude tek kez yorumlar ve karşılaştırılacak KURAL olarak yazar; telefon cümle okumaz,
yalnızca kuralı profille karşılaştırır.

Claude belgeyi baştan, ilk okumadan BAĞIMSIZ okur (ikinci göz): yalnızca kadroların listesi verilir. İki okumanın farkı,
atlanan şartı yakalar (compare).

Bir şart:
  baslik   ekranda hangi başlıkta görünür
  metin    adayın okuyacağı cümle
  kaynak   belgedeki sözlerden kısa alıntı (denetim için, telefona gitmez)
  sinif    karsilastir: yollar profille karşılaştırılır
           bilgi:       herkesin sağladığı genel şart (vatandaşlık, kamu haklarından mahrum olmamak…); sonucu değiştirmez
           kontrol:     ilana özgü ama profilde karşılığı olmayan şart; kimse "Tam Uygun" olmaz, "İlandan kontrol edin"
  yollar   biri yeter (VEYA); bir yolun "hepsi" listesindeki ölçülerin tümü gerekir (VE)

KURAL kapalıyken bu dosya hiçbir şey göndermez ve hiçbir okumayı değiştirmez."""
import datetime as dt
import difflib
import functools
import hashlib
import json
import re
from pathlib import Path

import fakulte
import kalip
import lisans
import okuyucu

KURAL = True    # kullanıcı onayladı; kapatınca okumalar kuralsız haline döner
SURUM = 1       # telefonun kural sürümü: bilmediği sürümde telefon eski yolundan okur
MODEL = "claude-opus-5-6"

BASLIK = ["ogrenim", "kpss", "yas", "cinsiyet", "askerlik", "belge", "ehliyet", "deneyim", "ikamet", "boy_kilo", "dil",
          "ogrencilik", "akademik", "ozel"]
ALAN = ["ogrenim", "bolum", "lise_turu", "lise_alani", "kpss", "yas", "dogum", "cinsiyet", "askerlik", "ehliyet", "src",
        "psikoteknik", "belge", "dil", "deneyim", "ikamet", "boy", "kilo_farki", "bki", "kilo_tablosu", "ogrenci_degil", "emekli_degil",
        "kamu_gorevlisi_degil", "ogretim_elemani", "grup", "grup_degil", "ales", "akademik_derece", "akademik_ogrenci", "akademik_alan"]

SYSTEM = """You read Turkish public-sector job announcements (kamu personel alım ilanları) and turn every condition a candidate must meet into a RULE that a phone app compares with the candidate's profile. The app never interprets sentences: it does exactly what your rules say. Candidates pay to rely on the result, so a missed condition or a wrong rule is a wrong answer to a real person.

You are the second, independent reader. You get the document and the list of its posts (numbered, with the bölüm list another reader took from the document). Read the conditions yourself from the document, every page, table, annex and footnote; do not assume the list is complete or right.

# Output
sartlar: the conditions, each once, with an id. kadrolar: for every post number in the list, the ids of the conditions that bind it, general ones included. Two posts with the same condition share its id; write a separate condition when any value differs. Every condition in the document that decides who may apply must appear, whatever its kind.

Every part of a sentence counts. When a measure below carries only a part of it ("mezuniyetten sonra en az 3 yıl deneyim": the measure carries the 3 years, not "after graduation"; "son 5 yıl içinde alınmış en az 60 dil puanı": not the 5 years), write the part it does not carry as a condition of its own, sinif "kontrol", under the same baslik. But that part is "bilgi" when practically everyone who meets the measure meets it too: a card, licence or certificate that is still valid, approved by a ministry or a university, or found on e-Devlet; a KPSS score valid on the last day. A detail that stands only in metin is not compared by anybody.

A condition:
- baslik: the heading it is shown under.
- metin: one short, complete Turkish sentence of at most 400 characters (a long list of bölüms is not repeated in it; the bolum measure holds it) a candidate understands without opening the announcement, faithful to the document, with its numbers and dates. Never a reference ("ilanda belirtilen", "Tablo-2'ye göre").
- kaynak: the document's own words the rule rests on, at most 25 words.
- sinif:
  - "karsilastir": it can be compared with the profile; give yollar.
  - "bilgi": a general legal condition practically every applicant meets or that is checked later by the institution (Türk vatandaşı olmak, kamu haklarından mahrum olmamak, mahkûm olmamak, güvenlik soruşturması, görevini yapmasına engel sağlık sorunu olmamak and the health rules of a yönetmelik, disiplin cezasıyla görevden çıkarılmamış olmak, the one-year wait after a cancelled 4/B contract, siyasi partiye üye olmamak, no history of alcohol or drug use, knowing the related mevzuat, meeting the university's own Akademik Yükseltilme ve Atanma Kriterleri, mecburi hizmet yükümlülüğü bulunmamak, a condition that binds only a small group of the applicants ("hâlen askerliğini yapanların …", "TSK'da görevli olanların …"), başvuru belgelerini süresinde vermek, vardiyalı çalışabilmek, seyahat engeli olmamak). It never changes the result. yollar empty.
  - "kontrol": a condition particular to this announcement that would shut out a real share of the people who meet everything else, and that no measure below can express (for example a certificate for a software the list cannot name is still "belge", but "son 3 yıl içinde A projesinde görev almış olmak" is kontrol). yollar empty. Use it rather than an approximate rule: a wrong rule is worse than "check it yourself".
- yollar: alternatives, any ONE is enough; inside one, every measure in "hepsi" must hold. "A veya B" is two yollar; "A ve B" is one yol with two measures. "SRC2 ve SRC4 belgesi" is one yol with two src measures; "SRC2 veya SRC4" is one src measure with two values. Conditions that hold separately are separate conditions, not one long yol. A sentence that joins unlike things with "veya" ("önlisans mezunu ve KPSS'den 60 almış olmak veya ustalık belgesine sahip olmak") is one condition with two yollar.

Do not write as conditions: the exam and selection procedure, quotas and ranking, paperwork to bring, what happens after the appointment, and preferences ("tercih sebebidir", "öncelik verilir").

# Measures (olcu)
Every measure has alan, degerler (a list of alternatives: any one is enough), en_az, en_cok (numbers or null), gun and ek (texts, "" when not used), isler and kodlar (lists, empty but for deneyim and dil). Use only what is described for the alan; leave the rest empty.

- ogrenim: degerler = the accepted levels: ILKOGRETIM, ORTAOGRETIM, ONLISANS, LISANS, YUKSEK_LISANS, DOKTORA. ek = "ust_olmaz" only when the document says that graduates of a higher level may not apply; else "".
- bolum: the programs accepted. When the list you were given for the post is exactly the document's list, write ek = "okuma" and leave degerler empty; do not repeat it. When it is wrong or incomplete, write the right full list in degerler, names as in the document, and ek = "". When whole faculties are accepted, write each with the word Fakültesi ("Hukuk Fakültesi"), even when the document writes the word once for several. ek = "her" when any program of the level is accepted. ek = "haric" when every program of the level is accepted but the named ones ("mühendislik dışındaki fakültelerden"): degerler = the names shut out. A clause that names no program ("bunlara denkliği kabul edilen bölümler") is not a name: leave it out of degerler. For lise posts use lise_turu and lise_alani instead.
- lise_turu: MESLEK (meslek lisesi, teknik lise, mesleki ve teknik anadolu lisesi, çok programlı lisenin meslek bölümü), GENEL (every other lise). Only when the document limits the kind of lise.
- lise_alani: the lise alan or dal names accepted, as written; a dal under an alan keeps both ("Elektrik-Elektronik Teknolojisi Alanı - Elektrik Tesisatları ve Pano Montörlüğü Dalı"). "Any alan of a meslek lisesi" is lise_turu MESLEK alone.
- kpss: degerler = accepted score types ("P3", "P93", "P94", "P1" …); en_az = the lowest score, null when none is given; ek = the accepted exam years joined by a comma ("2026" or "2025,2026"), "" when not given. When the type depends on the bölüm, write it as separate yollar with the bolum beside the kpss.
- yas: an age limit counted in years. en_cok or en_az = the number in the sentence; ek = how it is worded: "doldurmamis" (35 yaşını doldurmamış, 35 yaşından küçük), "bitirmemis" (35 yaşını bitirmemiş), "gun_almamis" (35 yaşından gün almamış), "doldurmus" (18 yaşını doldurmuş, bitirmiş), "gun_almis" (18 yaşından gün almış). gun = the day it is counted on: a date YYYY-MM-DD when the document fixes one, else "ilan" (the day of the announcement), "ilk_gun", "son_gun" (first or last application day), "sinav" (the exam day, only when no page of the document gives its date; when the date is anywhere in the document, write the first day of the exam as a date), or "" when the document does not say. The ordinary "18 yaşını doldurmuş olmak" is a condition too.
- dogum: a birth date limit written as dates: degerler = ["1999-01-01"] with ek = "ve_sonra", or ek = "ve_once", or two dates with ek = "arasi". When the document gives both an age and the dates it means, use dogum alone.
- cinsiyet: ERKEK or KADIN, only when the other may not apply. A condition that binds only men or only women is one condition with two yollar: the other gender in one, the condition in the other.
- askerlik: the states accepted for men: YAPTI, MUAF, TECILLI, YAPMADI, CAGI_GELMEMIS. "Askerlikle ilişiği bulunmamak" and "askerliğini yapmış, muaf ya da tecilli olmak" accept YAPTI, MUAF, TECILLI. Add CAGI_GELMEMIS when men not yet of military age are accepted too. The app applies it to men only; no cinsiyet yolu is needed.
- ehliyet: driving licence classes as the document names them, any one enough ("B", "C", "D", "CE", "E", "A2" …). The app knows which class covers which: for "en az B sınıfı" write only "B". en_az = the years it must have been held, null when not asked; gun as in yas. "Medeni hakları kullanma ehliyeti", "ehliyet" meaning legal capacity or competence, is never a driving licence.
- src: SRC1, SRC2, SRC3, SRC4 (any one enough). psikoteknik: no values.
- belge: a certificate, licence, course or professional card that must be held when applying; degerler = the names accepted, as in the document, any one enough, each with its profession or subject ("Aşçılık alanında ustalık belgesi", "Silahlı özel güvenlik görevlisi kimlik kartı"). Not: a diploma, an application form, a document proving another condition (askerlik belgesi, SGK dökümü), or one obtained after starting work.
- dil: degerler = the language ("İngilizce"), empty when any language is accepted; en_az = the lowest score on the YDS scale, null when no score is given; ek = the exam names; kodlar = ["yokdil_haric"] when the document says YÖKDİL is not accepted. Two languages asked together are two measures in one yol.
- deneyim: en_az = the least time in SGK days (30 for a month, 360 for a year; as written when in days), null when no length is given; degerler = the kinds of work, in the document's words, without meslek codes; kodlar = every SGK meslek code the document accepts for this work, wherever it is printed ("8331.05"); isler = the headings of the app's own work list that hold such work, never empty: "herhangi" when any insured work counts, "diger" when none fits; ek = "KAMU" or "OZEL" when only that sector counts, else "". Only when it is a condition to apply.
- ikamet: degerler = provinces; ek = the ilçe when the condition is narrower than the province. ek = "isyeri" with empty degerler when the candidate must live in the province of the workplace applied for, whichever it is. gun = the day residence is counted from, if given.
- boy: centimetres. kilo_farki: kilograms the weight may be under (en_az, a negative number) and over (en_cok) the centimetres above 100. bki: body mass index. kilo_tablosu: a table of heights and the weights each allows; degerler = every row as "height:least-most" in whole numbers ("165:52-72"). A table for men and one for women are two yollar, each with its cinsiyet.
- ogretim_elemani: works or has worked as öğretim elemanı in a yükseköğretim kurumu (the usual ALES exemption).
- ogrenci_degil: may not be a student now (örgün eğitime kayıtlı olmamak). emekli_degil: may not be retired or draw a pension. kamu_gorevlisi_degil: may not be a public employee now; degerler = the kinds shut out: MEMUR, SOZLESMELI (4/B and every other contract post), ISCI (sürekli işçi); all three when the document says any public employee. "Sözleşmeli pozisyonda / 4/B'li olarak çalışmıyor olmak" is SOZLESMELI, never empty degerler. ek = the document's words only when the exclusion is narrower than a kind ("aynı pozisyonda çalışanlar", "aynı kurumda çalışanlar"), else "".
- grup: the post is only for ENGELLI, ESKI_HUKUMLU, TERORLE_MUCADELE, SEHIT_GAZI_YAKINI. grup_degil: the document says these people may not apply (same values).
- ales: en_az = the lowest score, degerler = SAYISAL, SOZEL, ESIT_AGIRLIK.
- akademik_derece: degerler = the accepted degrees held: LISANS, TEZLI_YUKSEK_LISANS, TEZSIZ_YUKSEK_LISANS, DOKTORA, SANATTA_YETERLIK, TIPTA_UZMANLIK, DIS_HEKIMLIGINDE_UZMANLIK, DOCENTLIK, PROFESORLUK. An öğretim görevlisi post asks at least tezli yüksek lisans by the yönetmelik even when only the general part says so; graduates of programs that give the lisans and yüksek lisans degrees together (Tıp, Diş Hekimliği, Eczacılık, Veteriner) meet it: add a yol with their bolum.
The candidate meets only the first way they hold: write the degree and the field it must be in as two measures of one yol.
- akademik_ogrenci: registered now in TEZLI_YUKSEK_LISANS, DOKTORA or SANATTA_YETERLIK. akademik_alan: the field the yüksek lisans, doktora or doçentlik must be in; degerler = the field names; ek = the degree it belongs to (YUKSEK_LISANS, DOKTORA, DOCENTLIK), one measure for each degree, beside its akademik_derece or akademik_ogrenci. The lisans program of an academic post is ogrenim LISANS with bolum, never akademik_alan.

# Checks before you answer
Go through the document once more, paragraph by paragraph and cell by cell: is every sentence that decides who may apply in a condition, and is the condition on the right posts? Does every post have its öğrenim condition, and its KPSS, yaş, cinsiyet and ehliyet conditions when the document gives them? General conditions that stand in a law the document only names (657 m.48, "genel şartları taşımak") are one "bilgi" condition; the 18 yaş and askerlik rules are conditions of their own only when the document writes them out. Put in eksik_kadro the title of any post in the document that the list does not have, and in notlar, in short Turkish, any doubt and any difference between the list and the document. A cancellation or correction notice inside the documents is a doubt to report."""


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
OLCU = _obj({"alan": {"type": "string", "enum": ALAN}, "degerler": {"type": "array", "items": {"type": "string"}},
             "en_az": _NUM, "en_cok": _NUM, "gun": {"type": "string"}, "ek": {"type": "string"},
             "isler": {"type": "array", "items": {"type": "string", "enum": okuyucu.JOBS}}, "kodlar": {"type": "array", "items": {"type": "string"}}})
SART = _obj({"id": {"type": "integer"}, "baslik": {"type": "string", "enum": BASLIK}, "metin": {"type": "string"},
             "kaynak": {"type": "string"}, "sinif": {"type": "string", "enum": ["karsilastir", "bilgi", "kontrol"]},
             "yollar": {"type": "array", "items": _obj({"hepsi": {"type": "array", "items": OLCU}})}})
SCHEMA = _obj({"sartlar": {"type": "array", "items": SART},
               "kadrolar": {"type": "array", "items": _obj({"no": {"type": "integer"}, "sartlar": {"type": "array", "items": {"type": "integer"}}})},
               "eksik_kadro": {"type": "array", "items": {"type": "string"}},
               "notlar": {"type": "string"}})


def posts_text(rec: dict) -> str:
    """Kadro listesi: sırası, kodu, unvanı, yeri ve ilk okumanın bölüm listesi (ilandaki yazımıyla). Şartları verilmez:
    ikinci okuma onları belgeden kendisi bulur."""
    import il
    import sozluk
    out = []
    ak = (rec.get("akademik") or {}).get("rows") or []
    if ak:
        for i, r in enumerate(ak):
            out.append(f"{i}. {r.get('rank_text') or r.get('rank')} | {r.get('faculty')} | {r.get('department')} | {r.get('division')}"
                       f" | no {r.get('no')} | {r.get('count')} kişi")
        return "\n".join(out)
    for i, p in enumerate(rec["result"]["positions"]):
        q = il.as_read(sozluk.restore(p))
        where = q.get("place") or ", ".join(str(x.get("place")) for x in (q.get("places") or [])[:4])
        deps = "her bölüm" if q.get("any_department") else "; ".join(q.get("departments") or []) or "(yok)"
        out.append(f"{i}. {q.get('title')} | kod {q.get('code') or '-'} | {where or '-'} | {q.get('count') or '-'} kişi | bölümler: {deps}")
    return "\n".join(out)


def request_params(rec: dict, content: list, model: str = None) -> dict:
    """content: ilk okumanın gönderdiği belge parçaları (okuyucu.request_params'ın belgeleri, son metin hariç)."""
    ask = (f"Kurum: {rec['institution']}\nİlan başlığı: {rec['title']}\nBaşvuru: {rec.get('range') or ''}\n\nKadrolar:\n{posts_text(rec)}\n\n"
           "Belgeyi baştan oku, her kadronun bütün şartlarını kurallara göre yaz.")
    return {"model": model or MODEL, "max_tokens": 128000,
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            "messages": [{"role": "user", "content": list(content) + [{"type": "text", "text": ask}]}]}


DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
ROW = re.compile(r"(\d{3}):(\d{2,3})-(\d{2,3})")
LEVELS = ["ILKOGRETIM", "ORTAOGRETIM", "ONLISANS", "LISANS", "YUKSEK_LISANS", "DOKTORA"]
CLOSED = {"ogrenim": set(LEVELS), "lise_turu": {"MESLEK", "GENEL"}, "cinsiyet": {"ERKEK", "KADIN"},
          "askerlik": {"YAPTI", "MUAF", "TECILLI", "YAPMADI", "CAGI_GELMEMIS"}, "src": {"SRC1", "SRC2", "SRC3", "SRC4"},
          "grup": {"ENGELLI", "ESKI_HUKUMLU", "TERORLE_MUCADELE", "SEHIT_GAZI_YAKINI"}, "grup_degil": {"ENGELLI", "ESKI_HUKUMLU", "TERORLE_MUCADELE", "SEHIT_GAZI_YAKINI"},
          "kamu_gorevlisi_degil": {"MEMUR", "SOZLESMELI", "ISCI"}, "ales": {"SAYISAL", "SOZEL", "ESIT_AGIRLIK"},
          "akademik_derece": {"LISANS", "TEZLI_YUKSEK_LISANS", "TEZSIZ_YUKSEK_LISANS", "DOKTORA", "SANATTA_YETERLIK", "TIPTA_UZMANLIK",
                              "DIS_HEKIMLIGINDE_UZMANLIK", "DOCENTLIK", "PROFESORLUK"},
          "akademik_ogrenci": {"TEZLI_YUKSEK_LISANS", "DOKTORA", "SANATTA_YETERLIK"}}
NEEDS_VALUES = set(CLOSED) - {"ales", "kamu_gorevlisi_degil"} | {"lise_alani", "kilo_tablosu", "kpss", "ehliyet", "belge", "ikamet", "akademik_alan", "dogum"}
WORDINGS = {"doldurmamis", "bitirmemis", "gun_almamis", "doldurmus", "gun_almis"}
DAYS = {"", "ilan", "ilk_gun", "son_gun", "sinav"}
LICENCES = {"M", "A1", "A2", "A", "B1", "B", "BE", "C1", "C1E", "C", "CE", "D1", "D1E", "D", "DE", "F", "G", "E", "K"}
# Sayının olabileceği aralık: dışındaki değer yanlış okunmuştur, karşılaştırılmaz.
RANGE = {"yas": (10, 80), "kpss": (30, 100), "dil": (20, 100), "ales": (40, 100), "boy": (100, 230), "bki": (10, 60), "kilo_farki": (-60, 60), "deneyim": (1, 14400), "ehliyet": (0.5, 30)}
SGK = re.compile(r"\d{4}(\.\d{2})?")
YEAR = re.compile(r"20\d\d")


def bad_measure(m: dict) -> str:
    """Ölçü dile uymuyorsa nedeni; uyuyorsa boş. Uymayan ölçünün şartı "kontrol"e iner, tahmin edilmez."""
    a, v = m.get("alan"), m.get("degerler") or []
    if a not in ALAN:
        return f"bilinmeyen alan: {a}"
    low, top = m.get("en_az"), m.get("en_cok")
    if a in RANGE and [x for x in (low, top) if x is not None and not RANGE[a][0] <= x <= RANGE[a][1]] or low is not None and top is not None and low > top:
        return f"{a}: sayı {low}–{top}"
    if a == "ikamet" and m.get("ek") == "isyeri":
        return "" if not v else "ikamet: işyeri ili ile il adı birlikte"
    if a in NEEDS_VALUES and not v:
        return f"{a}: değer yok"
    if a in CLOSED and [x for x in v if x not in CLOSED[a]]:
        return f"{a}: listede olmayan değer {v}"
    if a == "bolum" and (not v and m.get("ek") not in ("okuma", "her") or m.get("ek") not in ("", "okuma", "her", "haric", None)):
        return "bolum: liste yok"
    if a == "ehliyet" and [x for x in v if x.strip().upper() not in LICENCES]:
        return f"ehliyet: sınıf {v}"
    if a in ("ehliyet", "deneyim", "ikamet") and m.get("gun") not in DAYS and not DAY.fullmatch(m.get("gun") or ""):
        return f"{a}: gün {m.get('gun')!r}"
    if a == "deneyim" and [x for x in m.get("kodlar") or [] if not SGK.fullmatch(x)]:
        return f"deneyim: meslek kodu {m['kodlar']}"
    if a == "akademik_alan" and m.get("ek") not in ("", None, "YUKSEK_LISANS", "DOKTORA", "DOCENTLIK"):
        return f"akademik_alan: derece {m['ek']}"
    if a == "yas":
        if m.get("ek") not in WORDINGS or (m.get("en_az") is None) == (m.get("en_cok") is None):
            return "yas: sınır ya da yazım yok"
        if m.get("gun") not in DAYS and not DAY.fullmatch(m.get("gun") or ""):
            return f"yas: gün {m.get('gun')!r}"
    if a == "dogum" and (not all(DAY.fullmatch(x) for x in v) or m.get("ek") not in ("ve_sonra", "ve_once", "arasi") or len(v) != (2 if m["ek"] == "arasi" else 1) or v != sorted(v)):
        return "dogum: tarih"
    if a in ("boy", "bki", "kilo_farki") and m.get("en_az") is None and m.get("en_cok") is None:
        return f"{a}: sınır yok"
    if a == "kilo_tablosu" and ([x for x in v if not (n := ROW.fullmatch(x)) or int(n[2]) >= int(n[3])] or len({x[:3] for x in v}) != len(v)):
        return f"kilo_tablosu: satır {v}"
    if a == "kpss" and ([x for x in v if not re.fullmatch(r"P\d{1,3}", x)] or m.get("ek") and not YEAR.search(m["ek"])):
        return f"kpss: tür ya da yıl {v} {m.get('ek')}"
    return ""


# Belgenin geçerli, onaylı ya da e-Devlet'te görünür olması: belgesi olan herkes karşılar, kimseyi "Tam Uygun"dan düşürmez.
# "Kontrol" yazılmışsa bilgi sayılır (20 ilanlık ikinci deneme, 2026-12-22: güvenlik kartı olan herkes "Kısmen" oluyordu).
# Sınav tarihi, puan yılı ve deneyim zamanı ("son 5 yıl içinde alınmış") böyle değildir: kontrol olarak kalır.
GECERLI = re.compile(r"(?:geçerlilik|geçerliliği|geçerli\s+ol|süresi\s+dolma|onaylı\s+ol|sorgulanabil)")
BELGESI = re.compile(r"(?:kart|sertifika|belgesi|ehliyet|kpss\s+puan)")
ZAMANLI = re.compile(r"(?:içinde|yıldan\s+eski|sınav|mezuniyet|deneyim|yds|yökdil|toefl|ales|sahip\s+ol|almış|yılı(?:nda|na)|çalış)")


# "… veya bunlara denkliği YÖK'çe kabul edilen dört yıllık fakülteler": listede olmayan bölüm kesin elenmez, telefon "denkliğini
# kontrol edin" der. Okuyucu bu sözü ada çevirmez; listeye telefonun tanıdığı haliyle burada eklenir. Yurt dışı diploma denkliği değildir.
DENK = re.compile(r"(?:denk|eş\s*değer)\w*\s+(?:[^\s,;.]+\s+){0,5}?(?:kabul\s+e\w+|sayıl\w+|onayla\w+)\s+"
                  r"(?:(?:dört|4|iki|2)\s+yıllık\s+|diğer\s+|lisans\s+)*(fakülte|bölüm|program)(?![^.;]{0,60}(?:alınma|edilme))")


def equivalents(sart: dict) -> str:
    for t in (kalip.lower(sart.get("metin") or ""), kalip.lower(sart.get("kaynak") or "")):
        m = DENK.search(t)
        if m and not re.search(r"yurt\s*dış|yabancı|yukarıda|aynı", t[max(0, m.start() - 60):m.end() + 60]):
            return "Bunlara denkliği Yükseköğretim Kurulu tarafından kabul edilen " + ("dört yıllık fakülteler" if m.group(1) == "fakülte" else "bölümler")
    return ""


# "KPSS P3 puanı olmayanın puanı 70 sayılır" (sözleşmeli bilişim personeli): puan yalnız sıralar, KPSS'siz aday da başvurur.
KPSS_SAYILIR = re.compile(r"kpss[^;.]{0,90}(?:olmayan|ibraz\s+etmeyen|bulunmayan|sunmayan|vermeyen)[^;.]{0,90}\b70\b[^;.]{0,60}(?:sayıl|kabul|değerlendir|dikkate|esas)")
KPSS_SARTSIZ = "KPSS puanı başvuru şartı değildir: KPSS puanı olmayan adayın puanı 70 sayılır."


def kpss_optional(texts: list) -> bool:
    """İlan KPSS puanı olmayanı da alıyor mu: okumanın kendi cümlesi ya da ikinci okumanın notu söyler."""
    return any(isinstance(t, str) and KPSS_SAYILIR.search(kalip.lower(t)) for t in texts)


# İlana özgü olduğu için "kontrol" yazılan, ama başvuranların hemen hepsinin karşıladığı şart: bilgidir, Genel Şartlar'da görünür
# (2026-12-25, bütün açık ilanların karşılaştırması: "askerî okuldan çıkarılmamış olmak" yüzünden kimse Tam Uygun olmuyordu).
# Yalnız burada adı geçen kalıplar; tanınmayan söz kontrol olarak kalır.
FORMALITE = [re.compile(x) for x in (
    # askerî okuldan, meslekten, sözleşmeden kusuruyla ayrılmış olmamak
    r"(?:asker[iî]\s+okul|harp\s+okul|polis|jandarma|sahil\s+güvenlik|silahlı\s+kuvvetler|\btsk\b|disiplin|sözleşme|meslekten|kamu\s+görev)[^;.]{0,200}"
    r"(?:çık(?:ar[ıi]l)?ma|ayrılma|feshedilme|kesilme|atılma|istihdam\s+edilme)m[ıi]ş",
    # yarışma sınavına en çok iki kez girmiş olmak
    r"sınav[^.]{0,140}\b(?:bir|iki|üç|ikinci|üçüncü|\d)\s+(?:kez|defa|kere)\s+(?:katılmış|girmiş|giriyor|başarısız\s+olmamış|başarısız\s+olmamak)",
    # belgeyi ilandan önce almış olmak
    r"(?:belge|sertifika)[^.;]{0,120}\bilan(?:ın|\s+tarih)[^.;]{0,80}\bönce\s+(?:alınmış|sahip|verilmiş)\s+ol",
    r"\bfobi",
    # okuyucunun kendi tereddüdü ("yüksekokul mezunları kabul edilip edilmediklerini belediyeye sormalıdır")
    r"\b(?:kuruma|belediyeye|bakanlığa|üniversiteye|başkanlığa|müdürlüğe)\s+sor(?:malı|ulmalı)",
    r"azami\s+öğrenim\s+süresini\s+(?:doldurmamış|aşmamış)")]


def formality(metin: str) -> bool:
    t = kalip.lower(metin)
    return any(x.search(t) for x in FORMALITE)


def still_valid(metin: str) -> bool:
    t = kalip.lower(metin)
    return len(t) <= 220 and bool(GECERLI.search(t) and BELGESI.search(t)) and not ZAMANLI.search(t)


def check(raw: dict, count: int) -> tuple:
    """(temiz sonuç, uyarılar). Bozuk şart "kontrol"e iner; hiçbir şart sessizce atılmaz. count: kadro sayısı."""
    warn, ids, twice = [], {}, set()
    for s in raw.get("sartlar") or []:
        s = json.loads(json.dumps(s))
        for y in s["yollar"]:
            for m in y["hepsi"]:
                # Akademik kadronun lisans programı: talimat "bolum" der, model bazen "akademik_alan / LISANS" yazar.
                if m.get("alan") == "akademik_alan" and m.get("ek") == "LISANS":
                    m.update(alan="bolum", ek="")
        why = [w for y in s["yollar"] for w in (bad_measure(m) for m in y["hepsi"]) if w]
        if s["sinif"] == "karsilastir" and (why or not s["yollar"] or any(not y["hepsi"] for y in s["yollar"])):
            warn.append(f"şart {s['id']} kontrol'e indi: {'; '.join(why) or 'yol yok'} | {s['metin'][:90]}")
            s["sinif"], s["yollar"] = "kontrol", []
        elif s["sinif"] != "karsilastir":
            s["yollar"] = []
            if s["sinif"] == "kontrol" and (still_valid(s["metin"]) or formality(s["metin"])):
                s["sinif"] = "bilgi"
        if s["id"] in ids:
            warn.append(f"aynı kimlik iki kez: {s['id']}")
            twice.add(s["id"])
        ids[s["id"]] = s
    rows = {}
    for k in raw.get("kadrolar") or []:
        lost = [i for i in k["sartlar"] if i not in ids or i in twice]
        if lost or k["no"] in rows:
            # Hangi şartın kastedildiği bilinmiyor: kadro kuralsız kalır, telefon onu bugünkü yolundan okur.
            warn.append(f"kadro {k['no']}: tanımsız ya da iki anlamlı şart {lost}, kuralsız kalır")
            rows[k["no"]] = []
            continue
        rows[k["no"]] = list(dict.fromkeys(k["sartlar"]))
    missing = [i for i in range(count) if i not in rows]
    if missing:
        warn.append(f"şartı yazılmayan kadro: {missing}")
    used = {i for r in rows.values() for i in r}
    if set(ids) - used:
        warn.append(f"hiçbir kadroya bağlanmayan şart: {sorted(set(ids) - used)}")
    return {"sartlar": list(ids.values()), "kadrolar": rows, "eksik_kadro": raw.get("eksik_kadro") or [], "notlar": raw.get("notlar") or ""}, warn


def documents(o, l: dict, meta: dict) -> list:
    """İlanın belgeleri, ilk okumanın kullandıklarıyla aynı (okuyucu.submit): ilan, bağlantılı ekler, Kariyer Kapısı sayfası."""
    pdf = o.open(okuyucu.BASE + l["href"], timeout=120).read()
    if b"%PDF" not in pdf[:1024]:
        raise ValueError("PDF değil")
    extra = []
    if meta.get("ekler"):
        room = okuyucu.MAX_PAGES - okuyucu.page_count(pdf)
        for url, data in okuyucu.linked_documents(o, pdf):
            if room > 0:
                data = okuyucu.trimmed(data, room)
                room -= okuyucu.page_count(data)
                extra.append((url, data))
    if meta.get("kk"):
        text = okuyucu.kk_text(meta["kk"])
        if text:
            extra.append((okuyucu.KK_PAGE + meta["kk"], text))
    return okuyucu.request_params(pdf, l["institution"], l["title"], extra)["messages"][0]["content"][:-1]


# ---------------------------------------------------------------- telefon biçimi
#
# Telefon cümle de liste de yorumlamaz; aşağıdaki derleme kuralı onun karşılaştıracağı hale bir kez getirir:
#   öğrenim, bölüm, lise türü ve lise alanı tek "egitim" ölçüsü olur (bölüm adları telefonun kelimeleriyle: sozluk),
#   yaş ölçüsü "tamamlanmış yaş" olur (gün almamış / doldurmamış farkı burada biter), belge adı telefonun kimliğine bağlanır.
# okuma["result"]["kurallar"] = {"surum", "sartlar": [...]}, her kadroda "kural": [şart sırası]. Akademik ilanda aynı iki
# anahtar okuma["akademik"] altındadır. Yayındaki sürümler bu anahtarları tanımaz ve okumaz.

EGITIM = {"ogrenim", "bolum", "lise_turu", "lise_alani"}
LISE = {"lise_turu", "lise_alani"}
DRIVING = {"ehliyet", "src"}
MAX_WAYS = 24
LEAST = 70          # telefonda "Kısmen Uygun"un en az puanı (EligibilityAnalyzer.PARTIAL_MIN); altı "Az Uygun"
# Telefonun tek ad altında tuttuğu, ama mesleği ya da türü ayrı belgeler.
BRANCHED = {"ustalik", "kalfalik", "isyeriacma", "myk", "gemiadami", "ismakinesi", "telsiz", "programlama", "siber", "kaynak", "antrenor", "isg"}
# Belgenin mesleğini söylemeyen sözcüklerin başı (iki harfliler zaten sayılmaz: "ya" yazılınca "yağcı", "da" yazılınca "dalgıç" da sayılmıyordu).
PLAIN = re.compile(r"(ustalık|kalfalık|usta|kalfa|iş|yeri|işyeri|açma|mesleki|yeterlilik|yeterliliği|yeterlik|kurumu|myk|meb|milli|millî|eğitim|bakanlığı|belge|sertifika|sahip|olmak|veya|bir|geçerli|onaylı|"
                   r"gemiadamı|stcw|makinesi|makinası|makineleri|makinaları|operatör|telsiz|programlama|dili|siber|güvenlik|güvenliği|kaynakçı|kaynakçılık|antrenör|uzman|resmi|resmî|kurum|tarafından|verilen|veren|verdiği|alınmış|ilgili|alanında|dalında)")

# Meslekleri ayrı belgelerde yukarıdakilerin bir kısmı mesleğin kendisidir: "İş Makinesi Operatörü MYK belgesi" her MYK belgesi değildir.
TRADES = {"ustalik", "kalfalik", "isyeriacma", "myk"}
TRADE = re.compile(r"makinesi|makinası|makineleri|makinaları|operatör|telsiz|programlama|kaynakçı|antrenör|gemiadamı")

# Gemiadamı yeterlikleri, belgenin kendi adıyla: "Yağcı gemiadamı yeterlilik belgesi", "Uzakyol İkinci Mühendisi" (Kıyı Emniyeti, 2026-12-28).
SEAFARER = re.compile(r"gemi\s*adamı\s+yeterli|\b(?:gemici|yağcı|uzakyol|yakınyol)\b|\blostromo|\b(?:kaptan|zabit)\w*\s+yeterli|\b(?:sınırlı|gemi)\b.*(?:makinist|mühendis)\w*\s+yeterli")

# Telefonun başlıkları (MacRules.HEADINGS, FIELD_KEYS, key): hangi "kontrol"ün başlığında karşılaştırılan şart var.
HEADINGS = {"ogrenim": "EDUCATION", "kpss": "KPSS", "yas": "AGE", "cinsiyet": "GENDER", "askerlik": "SPECIAL", "belge": "CERTIFICATE", "ehliyet": "LICENSE",
            "deneyim": "EXPERIENCE", "ikamet": "RESIDENCE", "boy_kilo": "BODY", "dil": "LANGUAGE", "ogrencilik": "ORGUN", "akademik": "ACADEMIC_DEGREE", "ozel": "SPECIAL"}
FIELD_KEYS = {"egitim": "EDUCATION", "kpss": "KPSS", "yas": "AGE", "dogum": "AGE", "cinsiyet": "GENDER", "ehliyet": "LICENSE", "src": "LICENSE", "psikoteknik": "LICENSE",
              "belge": "CERTIFICATE", "dil": "LANGUAGE", "deneyim": "EXPERIENCE", "ikamet": "RESIDENCE", "boy": "BODY", "kilo_farki": "BODY", "bki": "BODY",
              "kilo_tablosu": "BODY", "ogrenci_degil": "ORGUN", "ales": "ALES", "akademik_derece": "ACADEMIC_DEGREE", "akademik_ogrenci": "ACADEMIC_DEGREE",
              "akademik_alan": "ACADEMIC_FIELD"}


def place(rule: dict, academic: bool) -> str:
    """Karşılaştırılan şartın telefonda göründüğü başlık (MacRules.key)."""
    if any(m["alan"] == "ales" for w in rule["yollar"] for m in w):
        return "ALES"
    about = [w for w in ([m for m in w if m["alan"] != "cinsiyet"] for w in rule["yollar"]) if w] or rule["yollar"]
    keys = {FIELD_KEYS.get(m["alan"]) for w in about for m in w}
    k = (keys.pop() if len(keys) == 1 else None) or HEADINGS.get(rule["baslik"], "SPECIAL")
    return "ACADEMIC_FIELD" if academic and k == "EDUCATION" else k


# Telefonun iş başlıkları, adı ve cümledeki hali (data/Work.kt WorkJobs.all).
JOBS = {
    "temizlik": "Temizlik temizlik işlerinde", "garson": "Garson / servis garsonluk ve servis işlerinde", "asci": "Aşçı / mutfak aşçılık ve mutfak işlerinde",
    "boya": "Boya / badana boya ve badana işlerinde", "insaat": "İnşaat (duvar, sıva, kalıp, demir) inşaat işlerinde",
    "fayans": "Fayans / seramik / mermer fayans, seramik ve mermer işlerinde", "elektrik": "Elektrik elektrik işlerinde",
    "tesisat": "Su tesisatı / doğalgaz / ısıtma tesisat işlerinde", "kaynak": "Kaynak / metal kaynak ve metal işlerinde",
    "marangoz": "Marangoz / doğrama marangozluk ve doğrama işlerinde", "sofor": "Şoför (yolcu, yük, servis) şoförlükte",
    "is_makinesi": "İş makinesi operatörü iş makinesi operatörlüğünde", "guvenlik": "Güvenlik / bekçi güvenlik ve bekçilik işlerinde",
    "bahce": "Bahçe / peyzaj / tarım bahçe, peyzaj ve tarım işlerinde", "bakim": "Hasta / yaşlı / çocuk bakımı hasta, yaşlı ve çocuk bakımında",
    "buro": "Büro / sekreter / veri giriş büro işlerinde", "muhasebe": "Muhasebe / finans muhasebe ve finans işlerinde",
    "satis": "Satış / kasa / mağaza satış, kasa ve mağaza işlerinde", "depo": "Depo / yükleme / lojistik depo ve lojistik işlerinde",
    "uretim": "Üretim / fabrika / makine operatörü üretim ve fabrika işlerinde", "tekstil": "Tekstil / dikiş tekstil ve dikiş işlerinde",
    "bilisim": "Bilişim bilişim alanında", "saglik": "Sağlık sağlık alanında", "egitim": "Eğitim / öğretmenlik eğitim ve öğretmenlikte",
    "oto": "Oto tamir / bakım oto tamir ve bakım işlerinde", "diger": "Diğer diğer işlerde"}
# "bakim" başlığı insan bakımıdır: "kesintisiz güç kaynaklarının bakım-onarımı" isteyen kadroda hasta bakıcının dört yılı "Uygun" sayılıyordu
# (2026-12-25, 39c7a74d).
CARE = re.compile(r"hasta|yaşlı|çocuk|bebek|engelli|bakıcı|bakımev|huzurev|kreş|refakat|hemşire|sağlık|(?:evde|kişisel|öz)\s*bakım")
JOB_BREAK = re.compile(r"\s*[,;/]\s*|\s+(?:ve|veya|ya da|ile)\s+")
JOB_FILLER = ("iş", "alan", "mesleki", "olarak", "gibi", "ilgili", "benzeri", "dahil", "sektör", "tecrübe", "deneyim", "çalış", "konu",
              "görevli", "personel", "işçi", "eleman", "yardımcı", "teknisyen", "tekniker", "usta", "uzman", "sorumlu", "hizmet",
              "kamu", "özel", "kurum", "kuruluş", "firma", "şirket", "işyer", "işletme", "yıl", "süre", "gün", "yapmış", "sahip")


def narrower(text: str, jobs: list) -> bool:
    """İlanın saydığı iş, telefonun iş başlığından dar mı ("yazılım geliştirme" "Bilişim"den dardır; WorkHistory.narrower).
    Dar işte telefon süreyi saysa bile "bu alanda olduğunu kontrol edin" der."""
    def letters(s):
        return re.split(r"[\W\d_]+", s)
    words = {w for j in jobs for w in letters(kalip.lower(JOBS[j])) if len(w) >= 3}
    choices = [[t for t in letters(c) if len(t) >= 3 and not t.startswith(JOB_FILLER)] for c in JOB_BREAK.split(kalip.lower(re.sub(r"\([^()]*\)", " ", text)))]
    choices = [c for c in choices if c]
    return bool(choices) and not any(all(any(t.startswith(w) or w.startswith(t) and len(t) >= 4 for w in words) for t in c) for c in choices)


EK_SOZLUK = Path(__file__).resolve().parent.parent / "sozluk-ek.json"


def extra_certs(path: Path = None) -> list:
    """Uygulama güncellenmeden eklenen belgeler (sozluk-ek.json; telefonda ExtraVocab). Dosya yoksa boş."""
    try:
        found = json.loads((path or EK_SOZLUK).read_text(encoding="utf-8")).get("belgeler")
    except (OSError, ValueError, AttributeError):
        return []
    return [b for b in found or [] if isinstance(b, dict) and b.get("id") and b.get("ad")]


def extra_ids(name: str, names: list, certs: list) -> list:
    """Belge adının ek listedeki kimlikleri: anahtar sözü geçen ya da adının her sözünü taşıyan belge. Bir ad altında birkaç tür varsa
    ("Cisco Ağ Sertifikası (CCNA / CCNP)") ve ilan hepsini saymıyorsa belgenin türü sorulur ("cisco?"): CCNA'sı olan, CCNP isteyen
    kadroya kesin uygun değildir. names: ölçünün saydığı bütün belgeler."""
    low, every, out = kalip.lower(name), " ".join(map(kalip.lower, names)), []
    for b in certs:
        ad, _, kinds = kalip.lower(b["ad"]).partition("(")
        words = [w for w in re.findall(r"[^\W_]+", ad) if len(w) > 2 and not re.match(r"belge|sertifika", w)]
        if any(isinstance(k, str) and k.strip() and kalip.lower(k) in low for k in b.get("anahtar") or []) or words and all(w in low for w in words):
            out.append(b["id"] + ("" if all(k in every for k in re.findall(r"[^\W_]+", kinds)) else "?"))
    return out


def short_names(kimlik: list, names: list, certs: list) -> list:
    """Ek listedeki belgenin kısa adı ("Klinik Psikolog Tescil Belgesi" → "Klinik Psikolog"): belgesini profiline adıyla elle yazan aday
    ("Klinik Psikolog Belgesi") ilanın uzun adıyla eşleşmiyordu. Tek sözlük ad ("Pilot") başka sözün içinde de geçer, yazılmaz."""
    ids, out = {i for e in kimlik for i in e}, []
    for b in certs:
        ad = re.sub(r"\s*\(.*?\)|(?:\s+(?:Tescil|Eğitimi))?\s+(?:Belgesi|Sertifikası|Lisansı)\b", "", b["ad"]).strip()
        if b["id"] in ids and " " in ad and not any(kalip.lower(ad) == kalip.lower(n) for n in names):
            out.append((ad, b["id"]))
    return out


def standing(m: dict) -> int:
    """Her şartı sağlayan adaydan bile bu ölçüde düşen puan: telefon süreyi sayar ama işin o iş olduğunu bilmez, puanın dilini ya da
    adı listesinde olmayan belgeyi bilmez. 0: telefon "tamam" diyebilir (MacRules.experience, language, document)."""
    if m["alan"] == "deneyim":
        jobs = [j for j in m.get("isler") or [] if j != "diger"]
        if not m.get("en_az"):
            return 10
        if m.get("kodlar") or "herhangi" in jobs:
            return 0
        return 15 if not jobs else 10 if narrower(" veya ".join(m.get("degerler") or []), jobs) else 0
    if m["alan"] == "dil":
        if "yokdil_haric" in (m.get("kodlar") or []):
            return 10
        return 15 if m.get("degerler") and "ingilizce" not in [kalip.lower(d).strip() for d in m["degerler"]] else 0
    if m["alan"] == "belge":
        ids = [i for e in m.get("kimlik") or [] for i in e]
        return 0 if any(not i.endswith("?") for i in ids) else 10 if ids else 20
    return 0


UZMANLIK = {"TIPTA_UZMANLIK", "DIS_HEKIMLIGINDE_UZMANLIK"}
UNIT = re.compile(r"\b(?:bölümü|bölüm|ana\s*bilim\s+dalı|ana\s*sanat\s+dalı|bilim\s+dalı|sanat\s+dalı|programı|program|alanı|fakültesi)\b")
LATIN = str.maketrans("çğıöşüâîû", "cgiosuaiu")
# "Mühendislik Bölümleri": telefon "… Mühendisliği" adlarının hepsini tutar, listede adı başka biten mühendislik bölümünü dışarıda bırakır.
MUHENDISLIK = re.compile(r"^mühendislik\s+(?:bölüm|program|alan|fakülte)\w*$")
ENGINEERING = re.compile(r"^mühendislik(?:\s+(?:bölüm|program|alan|dal|fakülte)\w*)?$")


def field_key(name: str) -> str:
    """Akademik alan adının yazımdan bağımsız hali: "Makroiktisat" = "Makro İktisat", "Seramik Bölümü" = "Seramik"."""
    return re.sub(r"[^a-z0-9]", "", UNIT.sub(" ", kalip.lower(name)).translate(LATIN))


def phone_name(name: str) -> str:
    """Telefonun bir listedeki adı gördüğü hali (Matcher.listedName): harfler; büyük küçük, noktalama, parantez ve "ve" sayılmaz."""
    return " ".join(w for w in re.split(r"[^a-z0-9]+", kalip.lower(re.sub(r"\([^)]*\)", " ", name)).translate(LATIN)) if w and w != "ve")


def branches(texts: list, fields: list) -> list:
    """Satırın uzmanlığını istediği dallar, ilk okumanın yazdığı alanlardan. "Çocuk Romatolojisi yan dal uzmanı olup Çocuk Sağlığı ve
    Hastalıkları alanında doçent" satırında yan dal, "Anesteziyoloji uzmanı olup Yoğun Bakım alanında doçent" satırında Anesteziyoloji:
    öteki alanı yazan doçent o uzmanlığı da var sayılıp "Tam Uygun" görüyordu (2026-12-25, 64b2ce67). Adı geçmiyorsa boş."""
    names = sorted(((phone_name(UNIT.sub(" ", kalip.lower(f))), f) for f in fields), key=lambda x: -len(x[0]))
    minor, major = [], []
    for t in (phone_name(re.sub(r"[()]", " ", x)) for x in texts):
        if "uzman" not in t:
            continue
        here = []
        for n, f in names:
            for at in list(re.finditer(rf"\b{re.escape(n)}\b", t)) if n else []:
                here.append((at.start(), at.end(), f))
                t = t[:at.start()] + "#" * len(n) + t[at.end():]      # "Tıbbi Farmakoloji"nin içindeki "Farmakoloji" ayrı bir dal değildir
        here.sort()
        major += [f for _, _, f in here]
        for side in re.finditer(r"\byan dal", t) if here else []:
            i = min(range(len(here)), key=lambda k: max(side.start() - here[k][1], here[k][0] - side.end()))
            joined = [k > 0 and set(t[here[k - 1][1]:here[k][0]].split()) <= {"veya", "ya", "da", "yahut"} for k in range(len(here))]
            low, top = i, i
            while joined[low]:
                low -= 1
            while top + 1 < len(here) and joined[top + 1]:
                top += 1
            minor += [f for _, _, f in here[low:top + 1]]
    return list(dict.fromkeys(minor or major))


DOCENT_OLUNCA = r"doçent(?:lik)?\s+[uü]nvanı(?:nı)?\s+al(?:dık|ındık)tan\s+sonra"
AFTER_DOCENT = re.compile(rf"^(?!.*\bders\b).*(?:{DOCENT_OLUNCA}.*(?:\b5\b|\bbeş\b)|(?:\b5\b|\bbeş\b).*yıl.*{DOCENT_OLUNCA})")
DEGREE_DONE = re.compile(r"(?:yüksek\s+lisans|doktora).*(?:yapmış\s+olmak|almış\s+olmak|yapılmış\s+ol|alınmış\s+ol|olması\s+gerekir|olmalıdır)")
WORKS = re.compile(r"çalışma|çalışmış|yayın|makale|bildiri|uzman|başvuramaz|\bales\b|bu\s+ünvan\s+için|\btezini\b|\bkonusu\b")
FOREIGN_MIN = 85      # AcademicAnalyzer.LANGUAGE_MIN_FOREIGN
# Diyanet'in "dört yıllık dini yükseköğrenim"i: ilan fakülteyi saymaz, yönetmelik sayar (Diyanet İşleri Başkanlığı Atama ve Yer
# Değiştirme Yönetmeliği md. 4/d: ilahiyat fakültesi, İslami ilimler fakültesi, Yüksek İslam Enstitüsü). Fakültenin adı değil
# programları yazılır: telefon tanımadığı bir fakülte adında bütün listeyi "kontrol edin"e çevirir, İktisat mezunu da elenmezdi.
DINI = re.compile(r"\bdin[iî]\s+yüksek\s*öğ?renim")
DINI_BOLUM = ["İlahiyat", "İlahiyat Lisans Tamamlama (İLİTAM) Programı", "İslami İlimler"]
# Yönetmeliğin adını saymadığı din programları: kesin elenmez, "bölüm adını kontrol edin" görürler.
DINI_YAKIN = ["Din Kültürü ve Ahlak Bilgisi Öğretmenliği", "İlköğretim Din Kültürü ve Ahlak Bilgisi Öğretmenliği", "Din Bilimleri", "Dini İlimler", "İslam Bilimleri",
              "Yaygın Din Öğretimi ve Uygulamaları", "Uluslararası İslam ve Dini Bilimler Fakültesi / İslam ve Din Bilimleri"]
# Aynı programın eski ve yeni adları; baştaki sayı ÖSYM'nin o adları birlikte saydığı nitelik kodu (KPSS tercih kılavuzu). İlan birini yazınca
# ötekinin mezunu elenmez, "Tam Uygun" da olmaz: bölüm adını ilandakiyle karşılaştırması istenir (2026-12-25: Harita Mühendisliği kadrosu
# Geomatik mezununu, Büro Yönetimi ve Yönetici Asistanlığı kadrosu adı değişmeden önceki Büro Yönetimi ve Sekreterlik mezununu eliyordu). ÖSYM'nin
# aynı koda koyduğu ayrı programlar ("Kamu Yönetimi" ile "Siyaset Bilimi", "Aşçılık" ile "Gemi Aşçılığı") alınmadı.
YAKIN = {lv: [r.split("|")[1:] for r in t.strip().splitlines()] for lv, t in {
    "LISANS": """
4099|Bilgi ve Belge Yönetimi|Dokümantasyon ve Enformasyon|Arşivcilik|Kütüphanecilik|Kütüphanecilik ve Bilgi Çalışmaları
4133|Psikolojik Danışma ve Rehberlik / Rehberlik ve Psikolojik Danışmanlık|Psikolojik Danışmanlık ve Rehberlik|Eğitimde Psikolojik Hizmetler
4148|Çocuk Gelişimi|Çocuk Sağlığı ve Gelişimi|Çocuk Gelişimi ve Eğitimi
4179|İlahiyat|İslami İlimler|İslam Bilimleri|Uluslararası İslam ve Dini Bilimler Fakültesi / İslam ve Din Bilimleri|Dini İlimler|İlahiyat Lisans Tamamlama (İLİTAM) Programı
4237|Grafik|Grafik Tasarım|Grafik Tasarımı|Grafik Sanatlar / Grafik Sanatları|Grafik Sanatlar ve Grafik Tasarım
4241|Endüstri Ürünleri Tasarımı|Endüstri Tasarımı|Endüstriyel Tasarım
4291|Halkla İlişkiler|Halkla İlişkiler ve Tanıtım|Halkla İlişkiler ve Reklamcılık|Reklamcılık ve Halkla İlişkiler
4412|Spor Yöneticiliği|Spor Yönetimi
4416|Beden Eğitimi ve Spor Öğretmenliği|Beden Eğitimi Öğretmenliği
4421|İktisat|Ekonomi
4429|Çalışma Ekonomisi ve Endüstri İlişkileri|Çalışma Ekonomisi
4431|İşletme / İşletmecilik|İş İdaresi
4437|Yönetim Bilişim Sistemleri|Yönetim Bilimi ve Bilişim Sistemleri|İşletme Bilgi Yönetimi|İşletme Enformatiği
4465|Bankacılık|Bankacılık ve Finans / Bankacılık ve Finansman|Finans ve Bankacılık
4485|Lojistik Yönetimi|Lojistik
4493|Havacılık Yönetimi|Havacılık İşletmeciliği|Sivil Hava İşletmeciliği|Sivil Havacılık İşletmeciliği|Sivil Hava Ulaştırma İşletmeciliği
4502|İnsan Kaynakları Yönetimi|İnsan Kaynakları
4478|Uluslararası Ticaret ve Finans|Uluslararası Ticaret ve Finansman
4503|Kamu Yönetimi|Siyaset Bilimi ve Kamu Yönetimi
4507|Uluslararası İlişkiler|Siyaset Bilimi ve Uluslararası İlişkiler|Küresel ve Uluslararası İlişkiler / Küresel Siyaset ve Uluslararası İlişkiler|Uluslararası İlişkiler ve Avrupa Birliği|Uluslararası İlişkiler ve Avrupa Çalışmaları|Uluslararası İlişkiler ve Deniz Güvenliği
4531|Bilgisayar Mühendisliği|Bilgisayar Bilimi ve Mühendisliği / Bilgisayar Bilimleri Mühendisliği|Bilgisayar Bilimleri ve Mühendisliği|Bilgisayar ve Enformatik Mühendisliği|Kontrol ve Bilgisayar Mühendisliği|Bilgisayar ve Yazılım Mühendisliği
4533|Yazılım Mühendisliği|Bilgisayar ve Yazılım Mühendisliği
4561|Kimya Mühendisliği|Kimya ve Süreç Mühendisliği|Kimya ve Proses Mühendisliği|Kimya Mühendisliği ve Uygulamalı Kimya
4587|Fizyoterapi ve Rehabilitasyon|Fizik Tedavi ve Rehabilitasyon
4597|Sağlık Yönetimi|Sağlık İdaresi|Sağlık Kurumları Yönetimi|Sağlık Kurumları Yöneticiliği|Sağlık Kuruluşları Yöneticiliği|Sağlık Kurumları İşletmeciliği
4605|Hemşirelik|Hemşirelik ve Sağlık Hizmetleri|Sağlık Memurluğu
4615|Enerji Sistemleri Mühendisliği|Enerji Mühendisliği
4639|Makine Mühendisliği|Makine ve İmalat Mühendisliği|Makine ve Üretim Mühendisliği|Makine ve Malzeme Mühendisliği
4689|Harita Mühendisliği|Harita ve Kadastro Mühendisliği|Geomatik Mühendisliği|Jeodezi|Jeodezi ve Fotogrametri|Jeodezi ve Fotogrametri Mühendisliği|Jeodezi ve Haritacılık|Jeodezi ve Haritacılık Mühendisliği
4691|Metalurji ve Malzeme Mühendisliği|Metalurji Mühendisliği|Malzeme Mühendisliği|Malzeme Bilimi ve Mühendisliği
4703|Endüstri Mühendisliği|Endüstri Sistemleri Mühendisliği|Endüstri ve Sistem Mühendisliği
4709|Havacılık ve Uzay Mühendisliği|Uçak ve Uzay Mühendisliği|Havacılık Mühendisliği
4736|Gemi İnşaatı ve Gemi Makineleri Mühendisliği|Gemi İnşaatı ve Gemi Makineleri|Gemi İnşaatı Mühendisliği
4751|İç Mimarlık|İç Mimari|İç Mimarlık ve Çevre Tasarımı|İç Mimari ve Çevre Tasarımı
4801|Gastronomi ve Mutfak Sanatları|Gastronomi|Mutfak Sanatları ve Yönetimi
4819|Su Ürünleri Mühendisliği|Su Ürünleri
4865|Orman Endüstrisi Mühendisliği|Ağaç İşleri Endüstri Mühendisliği / Ağaç İşleri Endüstrisi Mühendisliği
4873|Turizm İşletmeciliği|Turizm ve Otelcilik|Turizm ve Otel İşletmeciliği|Turizm İşletmeciliği ve Otelcilik / Turizm İşletmecilik ve Otelcilik|Turizm ve Otel Yöneticiliği|Konaklama ve Turizm İşletmeciliği|Otel Yöneticiliği|Otel İşletmeciliği|Konaklama İşletmeciliği
4874|Turizm Rehberliği|Turist Rehberliği
4877|Rekreasyon|Rekreasyon Yönetimi""",
    "ONLISANS": """
3003|Adalet|Adalet Meslek Yüksekokulu
3005|İlk ve Acil Yardım|Paramedik|Ambulans ve Acil Bakım|Ambulans ve Acil Bakım Teknikerliği|Acil Bakım Teknikerliği|Acil Yardım|Acil Yardım Teknikerliği
3007|Anestezi|Anestezi Teknikerliği
3008|Eczane Hizmetleri|Eczane Teknikerliği
3009|Ameliyathane Hizmetleri|Ameliyathane Teknikerliği|Cerrahi Teknikerliği|Cerrahi
3013|Diş Protez Teknolojisi|Diş Protez|Diş Protez Teknikerliği
3020|Yaşlı Bakımı|Yaşlı Hizmetleri Bakımı|Yaşlı Bakım Hizmetleri
3021|Laborant ve Veteriner Sağlık|Veteriner Sağlık Teknikerliği
3023|Tıbbi Laboratuar Teknikleri / Tıbbi Laboratuvar Teknikleri|Tıbbi Laboratuvar|Sağlık Laboratuvarı
3025|Patoloji Laboratuvar Teknikleri|Patoloji Laboratuvar
3037|Tıbbi Görüntüleme Teknikleri|Radyoloji
3043|İş Sağlığı ve Güvenliği|İşçi Sağlığı ve İş Güvenliği
3049|Sağlık Kurumları İşletmeciliği|Sağlık Yönetimi|Hastane Yönetimi ve Organizasyon
3051|Fizyoterapi|Fizik Tedavi|Fizik Tedavi ve Rehabilitasyon
3053|Gıda Kalite Kontrolü ve Analizi|Gıda Kalite ve Sağlık Kontrol / Gıda Kalitesi ve Sağlık Kontrolü
3097|Peyzaj ve Süs Bitkileri Yetiştiriciliği|Peyzaj ve Süs Bitkileri|Peyzaj Uygulama ve Süs Bitkileri|Peyzaj
3115|Gıda Teknolojisi|Gıda Teknikerliği
3169|Tıbbi Tanıtım ve Pazarlama|Tıbbi Mümessillik ve Pazarlama
3173|Muhasebe ve Vergi Uygulamaları|Muhasebe|Bilgisayar Destekli Muhasebe|Bilgisayarlı Muhasebe ve Vergi Uygulama|İşletme-muhasebe
3179|Büro Yönetimi ve Yönetici Asistanlığı|Büro Yönetimi ve Sekreterlik|Büro Yönetimi|Sekreterlik|Büro Hizmetleri ve Yönetici Asistanlığı|Ofis Teknolojileri ve Yönetimi
3183|İnsan Kaynakları Yönetimi|İnsan Kaynakları|Personel Yönetimi
3185|Yerel Yönetimler|Mahalli İdareler
3201|Sivil Hava Ulaştırma İşletmeciliği|Havacılıkta Yer Hizmetleri Yönetimi
3219|Lojistik|Lojistik Yönetimi
3222|Aşçılık|Hazır Yemek ve Aşçılık
3223|Turizm ve Otel İşletmeciliği|Turizm, Konaklama ve Otel İşletmeciliği|Turizm İşletmeciliği ve Otelcilik|Turizm ve Otelcilik / Turizm-otelcilik|Turizm ve Konaklama İşletmeciliği|Turizm Otel Yöneticiliği / Turizm ve Otel Yöneticiliği|Otel Yöneticiliği
3225|İnşaat Teknolojisi|İnşaat|İnşaat Teknikerliği
3228|Yapı Denetimi|Yapı Denetim Yardımcılığı
3235|İklimlendirme Teknolojisi / İklimlendirme ve Soğutma Teknolojisi|İklimlendirme-soğutma|Soğutma ve Havalandırma|Soğutma Tesisatçılığı / Soğutma Tesisatı
3239|Grafik Tasarımı|Grafik|Grafik-grafik Tasarımı
3247|Bilişim Güvenliği Teknolojisi|Bilgi Güvenliği Teknolojisi|Siber Güvenlik
3249|Bilgisayar Programcılığı|Bilgisayar Programlama|Bilgisayar Teknolojisi ve Programlama
3290|Elektrik|Elektrik Teknolojisi
3292|Mekatronik|Mekatronik Teknolojisi
3293|Elektronik Teknolojisi|Elektronik|Endüstriyel Elektronik
3297|Elektronik Haberleşme Teknolojisi|Elektronik Haberleşme|Haberleşme Teknolojisi|Haberleşme|Telekomünikasyon
3319|Harita Kadastro / Harita ve Kadastro|Harita|Harita Teknikerliği
3331|Sivil Savunma ve İtfaiyecilik|İtfaiyecilik ve Yangın Güvenliği|İtfaiyecilik ve Sivil Savunma
3364|Kaynak Teknolojisi|Kaynakçılık
3385|Çocuk Gelişimi|Çocuk Gelişimi ve Eğitimi
3389|Özel Güvenlik ve Koruma|Güvenlik ve Koruma
3391|Halkla İlişkiler ve Tanıtım|Halkla İlişkiler|Halkla İlişkiler ve Reklamcılık|İletişim ve Halkla İlişkiler
3393|Radyo ve Televizyon Programcılığı / Radyo-televizyon Programcılığı|Radyo ve Televizyon Yayımcılığı / Radyo-televizyon Yayımcılığı|Radyo ve Tv Yayımcılığı|Televizyon ve Radyo Programcılığı""",
}.items()}
# Ziraat fakültesinin bölümleri: mezunu ziraat mühendisidir, ilan bazen yalnız "Ziraat Mühendisliği" yazar. Tersi doğru değildir
# ("Bahçe Bitkileri" isteyen kadro Zootekni mezununu almaz); ilan bölümleri kendisi sayıyorsa liste ilanındır.
ZIRAAT = ["Ziraat", "Ziraat Mühendisliği Programları", "Bahçe Bitkileri", "Bahçe ve Tarla Bitkileri", "Tarla Bitkileri", "Bitki Koruma", "Bitkisel Üretim",
          "Bitkisel Üretim ve Teknolojileri", "Hayvansal Üretim", "Hayvansal Üretim ve Teknolojileri", "Zootekni", "Zootekni / Zooteknik", "Toprak", "Toprak Bilimi ve Bitki Besleme",
          "Toprak Bilimi ve Tarım Kimyası", "Süt Teknolojisi", "Tarım Ekonomisi", "Tarım Makineleri", "Tarım Makineleri ve Teknolojileri Mühendisliği", "Tarım Teknolojisi",
          "Tarımsal Biyoteknoloji", "Tarımsal Genetik Mühendisliği", "Tarımsal Mekanizasyon", "Tarımsal Yapılar ve Sulama", "Kültür Teknik", "Biyosistem Mühendisliği"]
# words_of: çoğul ve iyelik eki, sonra "-lık", "-cılık".
EKLI = re.compile(r"(?<=\w{4})(?:ları|leri|lar|ler|sı|si|su|sü|ı|i|u|ü)$")
EKSIZ = re.compile(r"(?<=\w{4})(?:cılık|cilik|culuk|cülük|çılık|çilik|lık|lik|luk|lük|lığ|liğ|luğ|lüğ)$")
AYNI_SOZ = {"tv": "televizyon"}      # "Radyo-tv-sinema" = "Radyo, Televizyon ve Sinema"
# Telefon ayraç içini atar: "Mütercim-tercümanlık (ingilizce)" ile "(ALMANCA)" onun için tek addır.
IKI_DILLI = ["İngilizce, Fransızca Mütercim ve Tercümanlık"]
CEVIRIBILIM = ["Çeviribilim", "Çeviribilimi"]
AYRACLI_DIL = re.compile(r"mütercim[\s-]*tercümanlık\s*\(\s*([^()]+?)\s*\)")
# KPSS sonucunun son başvuru gününde geçerli olmasını isteyen cümle.
KPSS_GECERLI = re.compile(r"\bkpss\b.{0,160}?(?:geçerli|dolma)")
TURSUZ = re.compile(r"puan\s+tür[^.;]{0,80}(?:yaz|belirt|veril)")   # "ilanda puan türü yazmıyor"
NOT_FIELD = re.compile(r"tezli|tezsiz|öğretim\b|örgün|uzaktan|doktora|lisans|ingilizce$|türkçe$|almanca$|fransızca$|arapça$|[%\d.,;/]|\bprogram|anabilim|\bve/veya\b|\bveya\b|\bhariç\b")
SPECIALIST = re.compile(r"uzmanı\s+ol(?:mak|ması|malı)")
TRAINED = re.compile(r"\beğitim(?:i|ini)?\s+almış\s+ol")
# Askerliğini yapmakta olanın da başvurabildiği şart ve o adaydan istenen belge.
SERVING = re.compile(r"\baskerli[^.;]*?\byap(?:ıyor|makta)\s+ol(?!mam|maya)")
SERVES = re.compile(r"\baskerli[^.;]*\byapmakta\b[^.]*\bbelge")
# Yalnız bir yoldan başvuranın sözü ("Doktorayla başvuranların …"): öteki yoldan gelene sorulmaz.
ROUTE = re.compile(r"^(?:doktora|(?:tıpta\s+)?uzmanlık|sanatta\s+yeterlik|yüksek\s+lisans)\w*\s+başvuranlar")
# Evrak listesindeki dil belgesi, puanı yazılmamış: karşılaştırılacak bir şart değildir (yönetmeliğin 50'sini telefon kendisi yazar).
DIL_BELGESI = re.compile(r"yabancı\s+dil[^.;]{0,80}\bsınav\w*[^.;]{0,60}\bbelgesi\s+isten\w*[^.]*\bpuan\b[^.]*(?:yazmaz|yazmıyor|belirtilme)")
OFFICE = re.compile(r"\b(?:başkanlığı|a\.\s?b\.\s?d\b\.?|abd\b|a\.\s?d\b\.?)")      # "Mikrobiyoloji A.B.D.", "… Anabilim Dalı Başkanlığı"
BRANCH_UNIT = re.compile(r"\b(?:ana\s*bilim|bilim|ana\s*sanat|sanat)\s+dalı\b|\babd\b|\ba\.\s?(?:b\.\s?)?d\b")
DEGREE_IN = re.compile(r"\b(?:uzmanlı|uzmanı|doktora)\w*[^.]*\b(?:alan|dal|yap|al[ıi]n|ol)")
FACULTY = {"PROFESOR", "DOCENT", "DR_OGR_UYESI", "OGRETIM_UYESI"}      # AcademicRank.faculty
# Öğretim üyesi kadrosunun kanundaki derecesi, telefonun kendi satırındaki sözüyle (AcademicAnalyzer.degree): iki satır bir olunca söz yinelenmez.
KANUN_DERECE = {"PROFESOR": "Doçentlik unvanı ve sonrasında en az 5 yıl", "DOCENT": "Doçentlik unvanı",
                "DR_OGR_UYESI": "Doktora, sanatta yeterlik veya uzmanlık", "OGRETIM_UYESI": "Doktora, sanatta yeterlik veya uzmanlık"}
DOKTORALAR = {"DOKTORA", "SANATTA_YETERLIK", "TIPTA_UZMANLIK", "DIS_HEKIMLIGINDE_UZMANLIK"}
DOCENTLER = {"DOCENTLIK", "PROFESORLUK"}
# Doktoranın yerini uzmanlığın ya da sanatta yeterliğin tuttuğu birimler: uzman hekim genel profilinde "Yüksek lisans" yazmış olabilir.
UZMAN_BIRIM = re.compile(r"\btıp\b|\btıbb|diş\s+hek|veteriner|eczacılık|hastane|\bsuam\b|sağlık\s+uygulama|cerrahi|hastalıkları|konservatuvar|\bsanat|müzi[kğ]|musiki|\bsahne\b")
UZMAN_SOZU = re.compile(r"(?<!güvenliği )\buzmanlı[kğ]\w*\s+(?:belge|eğitim|unvan|almış|yapmış|yapan|yapmak|derece)|\buzmanı\s+ol|tıpta\s+uzman|sanatta\s+yeterli")
IIBF = "iktisadi ve idari bilimler fakültesi"
DORT_FAKULTE = {IIBF, "siyasal bilgiler fakültesi", "iktisat fakültesi", "işletme fakültesi"}
AYNI_FAKULTE = {"işletme ve yönetim bilimleri fakültesi", "yönetim bilimleri fakültesi", "ekonomi ve idari bilimler fakültesi"}      # dördünün başka adı: aynı bölümler okunur
BASKA_FAKULTE = re.compile(r"fakülte|yüksekokul")
# "İlgili bilim alanında en az 5 yıl çalışmış olmak": profesörlüğün kanundaki şartı (2547 md. 26). Ders verme süresi başka bir şarttır.
KANUN_5_YIL = re.compile(r"^(?!.*\bders\b)(?=.*\balan)(?=.*\ben\s+az\s+(?:5|beş)\b).*\byıl\w*\s+çalışmış\s+ol")
# Tek ad sorulunca telefon "öğretim" ve "programları" sözünü unvan ya da birim sanıp adı kendisiyle bile aynı saymaz
# ("Eğitim Programları ve Öğretim": −40). Aynı ad iki yazımlı bir listede bire bir aranır.
OWN_WORDS = re.compile(r"\böğretim\b|\bprogramlar|\bsayısal\b|\bsözel\b|\baraştırma\b|\bders\b")
BROAD = {"sağlık", "sağlık bilimleri", "fen bilimleri", "sosyal bilimler"}      # program adı değil, geniş alan
VETERINER = ["Veteriner", "Veterinerlik", "Veteriner Fakültesi", "Veteriner Hekimliği"]
TIBBI = {"mikrobiyoloji", "biyokimya", "farmakoloji", "genetik", "patoloji", "onkoloji"}      # tıp fakültesinde uzmanlığın adı "Tıbbi …"


def is_vet(name: str) -> bool:
    return phone_name(name) in {phone_name(v) for v in VETERINER}


# Telefon "Yakınçağ Tarihi" ile "Yakın Çağ Tarihi"ni, "Dilbilimi" ile "Dil Bilimi"ni iki ayrı alan sayar. Aynı sözün yazılışları:
SPELT = [(re.compile(r"\b(Yakın|Yeni|Orta|Eski|İlk) ?[Çç]ağ\b"), (r"\1çağ", r"\1 Çağ")), (re.compile(r"\bDil ?[Bb]ilimi?\b"), ("Dilbilimi", "Dil Bilimi", "Dilbilim")),
         (re.compile(r"\bDoğal ?[Gg]az\b"), ("Doğalgaz", "Doğal Gaz")), (re.compile(r"\bMakin[ea]\b"), ("Makine", "Makina")),
         (re.compile(r"\b(Makro|Mikro) ?[İi]ktisat\b"), (r"\1 İktisat", r"\1iktisat"))]


# Aynı tıp dalının iki adı. İlan birini, uzman profiline ötekini yazınca kendi kadrosunda "alan uymuyor" görüyordu (2026-12-25).
TIP_DALI = [["Fiziksel Tıp ve Rehabilitasyon", "Fizik Tedavi ve Rehabilitasyon", "Fizik Tıp ve Rehabilitasyon"], ["Deri ve Zührevi Hastalıkları", "Deri ve Zührevi Hastalıklar", "Dermatoloji", "Cildiye"],
            ["Beyin ve Sinir Cerrahisi", "Nöroşirürji", "Nöroşirurji"], ["Ruh Sağlığı ve Hastalıkları", "Psikiyatri"], ["Çocuk Sağlığı ve Hastalıkları", "Pediatri"],
            ["Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları", "Çocuk Ruh Sağlığı ve Hastalıkları", "Çocuk ve Ergen Psikiyatrisi", "Çocuk Psikiyatrisi"], ["Göz Hastalıkları", "Oftalmoloji"], ["İç Hastalıkları", "Dahiliye"],
            ["Kadın Hastalıkları ve Doğum", "Kadın Doğum"], ["Kulak Burun Boğaz Hastalıkları", "Kulak Burun Boğaz", "KBB"], ["Plastik, Rekonstrüktif ve Estetik Cerrahi", "Plastik Cerrahi"],
            ["Radyoloji", "Radyodiagnostik"], ["Çocuk Cerrahisi", "Pediatrik Cerrahi"], ["Pedodonti", "Çocuk Diş Hekimliği"], ["Ağız, Diş ve Çene Radyolojisi", "Oral Diagnoz ve Radyoloji"],
            ["Ağız, Diş ve Çene Cerrahisi", "Ağız, Diş, Çene Hastalıkları ve Cerrahisi"], ["Tıbbi Onkoloji", "Medikal Onkoloji"], ["Çocuk Yoğun Bakımı", "Çocuk Yoğun Bakım"],
            ["Anesteziyoloji ve Reanimasyon", "Anestezi ve Reanimasyon"], ["Göğüs Hastalıkları", "Göğüs Hastalıkları ve Tüberküloz"],
            ["Enfeksiyon Hastalıkları ve Klinik Mikrobiyoloji", "Enfeksiyon Hastalıkları"]]
# Tıp dışında da aynı alanın iki adı vardır: doçentlik alanı "Klasik Türk Edebiyatı", anabilim dalı "Eski Türk Edebiyatı" (2026-12-26).
ALAN_ADI = [["Rehberlik ve Psikolojik Danışmanlık", "Psikolojik Danışma ve Rehberlik", "Psikolojik Danışmanlık ve Rehberlik"], ["Klasik Türk Edebiyatı", "Eski Türk Edebiyatı"],
            ["Türk Halk Bilimi", "Türk Halkbilimi", "Halkbilimi", "Halk Bilimi"], ["Çeviribilim", "Çeviribilimi"]]
VETERINER_DALI = re.compile(r"Veteriner(?:lik)?\s+(\S.*)")
# Fizyoterapistin lisans bölümünün de adı; telefon bölümle uzmanlık alanını tek listede tutar. Hekimin profilinde yanında "Tıp" yazar.
FTR = "Fizik Tedavi ve Rehabilitasyon"
FTR_AD = {phone_name(n) for n in TIP_DALI[0]}
HEKIM = {"tıp", "tıp doktorluğu", "diş hekimliği", "eczacılık"}
GENEL_AD = re.compile(r"fakülte|yüksekokul|bölümleri|programları|^mühendislik$")      # tek bir programın adı değil


def also(name: str) -> list:
    """Alanın öteki adları; virgülü ayrı yazılmış ("Kulak Burun, Boğaz") adın doğru yazımı da. Virgüllü adın virgülsüz yazımı da sayılır:
    telefon ilanın adını virgülden böler, "Ağız Diş ve Çene Cerrahisi" yazan "alan uymuyor" görürdü. Başka ad için boş."""
    if branch(name):
        return []       # "İç Hastalıkları (Hematoloji)": dıştaki adın eşi dalın eşi değildir
    key = phone_name(UNIT.sub(" ", kalip.lower(name)))
    out = next(([x for x in g if x != name] for g in TIP_DALI + ALAN_ADI if key in {phone_name(x) for x in g}), [])
    vet = VETERINER_DALI.fullmatch(name.strip())
    if vet and not is_vet(name):       # "Veterinerlik Cerrahisi" = "Veteriner Cerrahi"
        out = out + [f"{w} {d}" for d in dict.fromkeys((vet[1], re.sub(r"(?<=[^\W\d_]{4})s[ıiuü]$", "", vet[1]))) for w in ("Veteriner", "Veterinerlik")]
    out += [" ".join(x.replace(",", " ").split()) for x in (name, *out) if "," in x]
    return [x for x in dict.fromkeys(out) if kalip.lower(x) != kalip.lower(name)]


# Telefonun tek bir satırı adlara böldüğü sözcükler (Matcher.kt frameWord). Satırda kalsalar ardından gelen ad yalnız kalır, bire bir sayılırdı:
# "… Mühendisliği Programları Endüstri ve Sistem Mühendisliği" o bölümün mezununa "kontrol edin" yerine "Uygun" derdi (2026-12-25, 39c7a74d.8).
CERCEVE = re.compile(r"(?:dort|yillik|bolum|program(?!lam|ci)|lisans|onlisans|mezun|fakulte|yuksekokul|enstitu|konservatuvar|anabilim|anasanat|ortaogretim|lise|kurum(?!sal)|okul|"
                     r"universite|yuksekogretim|denk|esdeger|herhangi|bitir|yapmis|yapiyor|tezli|doktora|derece|diploma|birinden|birini|docent|unvan|uzmanlig|almis|sahip)\w*|"
                     r"alan(?:i|lari|indan|larindan|inda|inin|larinin|lar)?|dal(?:i|lari|indan|larindan|inda|inin|larinin)?|bol|abd|olmak|olup|olmasi|olan|olanlar|veya|ile|bir|biri|ya|da|de|"
                     r"on|yuksek|myo|fak|il|ilce")


# Akademik satırda adı bölen unvan ve başvuru sözcükleri (Matcher.kt rankWord).
UNVAN_SOZU = re.compile(r"dr|ogr|gor|ars|aras|uye|uyesi|doc|prof|profesor|docent|doktor|ogretim|gorevlisi|arastirma|elemani|say|soz|ea|sayisal|sozel|online|sahsen|elden|posta|muaf|ders|verecek|ad|pr")


def read_whole(name: str) -> bool:
    """Telefonun kendi alan satırı bu adı bütün okur mu. "Bilgisayar ve Öğretim Teknolojileri Eğitimi", "Eğitim Programları ve Öğretim" ve
    "Sayısal Yöntemler" orada bölünür: doğru alanı yazan aday "birebir eşleşmiyor" ya da "alanınız bulunamadı" görürdü (2026-12-26, f0271708.a2).
    Baştaki çerçeve sözcüğünü ("Okul Öncesi Öğretmenliği") telefon adayın adından da atar, o ad yine tutar."""
    words = phone_name(UNIT.sub(" ", kalip.lower(name))).split()
    return not any(map(UNVAN_SOZU.fullmatch, words)) and not any(map(CERCEVE.fullmatch, words[1:-1]))


def unbroken(name: str) -> str:
    """Adın, telefonun bölmediği hali: noktalamasız ve çerçeve sözcükleri olmadan."""
    return " ".join(w for w in re.findall(r"\w+", name) if not CERCEVE.fullmatch(phone_name(w)))


def lone(names: list) -> str:
    """Bu adların hepsini taşıyan, telefonun bölmediği tek satır (paths). Tek ad kalıyorsa o adın mezunu bire bir tutmasın diye bir söz eklenir."""
    lines = {phone_name(x): x for n in names for x in map(unbroken, re.sub(r"\([^)]*\)", " ", n).split("/")) if x}
    return " ".join([*lines.values()] if len(lines) > 1 else [*lines.values(), "benzeri"])


def words_of(name: str) -> str:
    """Adın sözcükleri: sırasız, ayraçsız, "ve"siz ve eksiz. "Reklamcılık ve Halkla İlişkiler" ile "Halkla İlişkiler ve Reklamcılık",
    "Fotoğraf ve Grafik Sanatlar" ile "Fotoğraf ve Grafik Sanatları" aynıdır."""
    words = [AYNI_SOZ.get(w, w) for w in re.findall(r"\w+", re.sub(r"\([^)]*\)", " ", kalip.lower(name)).replace("makina", "makine").replace("yayımcı", "yayıncı"))]
    return " ".join(sorted({EKSIZ.sub("", EKLI.sub("", EKLI.sub("", w))) for w in words} - {"ve", "bölüm", "program", "lisans", "önlisans"}))


@functools.lru_cache(maxsize=4)
def same_words(vocab: tuple) -> tuple:
    """Telefonun bölüm listesi: ({words_of: [adlar]}, {phone_name(ad): ["A / B" kaydı, …]})."""
    out, twice = {}, {}
    for n in vocab:
        for p in n.split(" / "):
            box = out.setdefault(words_of(p), [])
            box += [n] if n not in box else []
            if " / " in n:
                twice.setdefault(phone_name(p), []).append(n)
    return out, twice


def near(names: list, shut: list, level: str = "LISANS", vocab: tuple = ()) -> list:
    """İlanın saydığı programlara adı yakın olanlar: [(yakın adlar, tek satır)] ya da boş. Telefon birden çok ad sayan listede yalnız bire
    bir aynı adı alır: "Halkla İlişkiler ve Reklamcılık" yazan ilan, sırası ters yazılmış bölümün mezununu eliyordu (2026-12-25). vocab:
    telefonun o düzeydeki listesi (same_words). shut: ilanın almadıkları."""
    def parts(n):
        return {phone_name(p) for p in (n, *re.sub(r"\([^)]*\)", " ", n).split("/"))}
    have, out_of, (same, twice), said = {p for n in names for p in parts(n)}, {p for n in shut for p in parts(n)}, same_words(vocab), []
    # Telefonun "A / B" kaydı tek programdır: ilan A'yı yazdıysa B'nin sözcükleriyle yazılmış ad da yakındır.
    entries = [x for n in names for p in (n, *re.sub(r"\([^)]*\)", " ", n).split("/")) for x in twice.get(phone_name(p), ())]
    wide = have | {p for x in entries for p in parts(x)}
    groups = [same[k] for k in dict.fromkeys(words_of(p) for n in (*names, *entries) for p in (n, *n.split("/"))) if k in same]
    groups += [g for g in YAKIN.get(level, []) if wide & {phone_name(p) for x in g for p in x.split(" / ")}]
    if level == "LISANS":
        if "ziraat muhendisligi" in have and not have & {phone_name(p) for x in ZIRAAT[2:] for p in x.split("/")}:
            groups.append(ZIRAAT)
    more = []
    for g in groups:
        other = [x for x in g if x not in more and not {phone_name(p) for p in x.split(" / ")} & (have | out_of)]
        more += other
        said += [n for n in names if other and n not in said and parts(n) & {phone_name(p) for x in (*g, *entries) for p in x.split(" / ")}]
    return [(more, lone(said + more))] if more else []


def respelled(name: str) -> list:
    """Aynı alanın öteki yazılışları."""
    return [x for p, ways in SPELT if p.search(name) for x in dict.fromkeys(p.sub(w, name) for w in ways) if kalip.lower(x) != kalip.lower(name)]


def child(name: str) -> list:
    """Çocuk yan dalının öteki yazılışları: resmî adı "Çocuk Nefrolojisi", ilanlar ve hekimler "Çocuk Nefroloji", "Pediatrik Nefroloji" de yazar."""
    m = re.fullmatch(r"(?:Pediyatrik|Pediatrik|Çocuk)\s+(\S+loji)(?:si)?", name.strip())
    return [x for x in (f"Çocuk {m[1]}si", f"Çocuk {m[1]}", f"Pediatrik {m[1]}") if x != name.strip()] if m else []


def writings(name: str) -> list:
    """Alanın bütün yazılışları; ilki ilanın yazdığı. "Temel İslam Bilimleri (Hadis)" alanında dalın adı aranır, dıştaki ad tek başına yetmez."""
    b = branch(name)
    return [unbroken(" ".join(b)), *writings(b[1])] if b else list(dict.fromkeys([name, *respelled(name), *also(name), *child(name)]))


def same_field(names: list) -> set:
    """Bu alanların, öteki yazılışlarıyla birlikte, telefonun gördüğü halleri."""
    return {phone_name(UNIT.sub(" ", kalip.lower(x))) for n in names for x in writings(n)}


def parted(name: str) -> tuple:
    """("mühendis" | "öğretmen" | "", adın "ve", tire ve virgülle ayrılan parçaları)."""
    kind = next((h for h in ("mühendis", "öğretmen") if h in words_of(name).split()), "")
    return kind, {frozenset(words_of(p).split()) - {kind} for p in re.split(r"\s+ve\s+|\s*[-–,/&]\s*", name)} - {frozenset()}


def strangers(asked: list) -> list:
    """İstenen alanlardan (asked) olmayan yaygın lisans programları (lisans.py). İstenenin kendisi, öteki adları ve onun bir parçası olan ad
    ("Elektrik-Elektronik Mühendisliği" istenince "Elektrik Mühendisliği") yazılmaz: o diploma ilandakiyle aynı olabilir."""
    every = [x for n in asked for x in writings(n)]
    have = {phone_name(p) for n in every for p in (n, *n.split("/"))}
    have |= {phone_name(p) for g in YAKIN["LISANS"] if have & {phone_name(p) for x in g for p in x.split(" / ")} for x in g for p in x.split(" / ")}
    same, mine = {words_of(n) for n in every}, [parted(n) for n in every]
    def close(n):
        kind, parts = parted(n)
        return phone_name(n) in have or words_of(n) in same or any(kind == k and (parts <= p or p <= parts) for k, p in mine)
    return [n for n in lisans.others(asked) if not close(n)]


def branch(name: str):
    """"İç Hastalıkları (Hematoloji)" → ("İç Hastalıkları", "Hematoloji"); ayraçta bir dalın adı yoksa None. Telefonun kendi listesi ayraç
    içini büyük harfle yazar ("Tezhip (SÜSLEME)"): o, bölümün bilinen adıdır."""
    m = re.fullmatch(r"([^()]+?)\s*\(\s*([^()]{4,}?)\s*\)", name.strip())
    return m.groups() if m and m[2][0].isupper() and not m[2].split()[0].isupper() and not NOT_FIELD.search(kalip.lower(m[2])) else None


def spellings(names: list, alone: bool = False) -> list:
    """Akademik satırın istediği alanın telefondaki yolları: ilki ilanın yazdığı, ötekiler ayrı bir yol isteyen öteki yazımları. Listeye
    katılsaydı tek ad liste olur, yakın alana "kontrol edin" yerine "uymuyor" denirdi; ayrı yolda kimse daha kötü sonuç görmez. alone:
    ilan tek ad yazmış, liste aynı adın yazılışlarıdır ("Bankacılık ve Finans", "Bankacılık Finans").

    "İç Hastalıkları (Hematoloji) alanında doçent": telefon ayraç içini atar, dalı olmayan iç hastalıkları doçenti de "Tam Uygun"du
    (2026-12-25, 64b2ce67). Dal, adın kendi sözü olarak yazılır: dıştaki alan "kontrol edin" görür, dalı yazan aday tutar."""
    if not names:
        return [names]
    inner = {n: b for n in names for b in [branch(n)] if b}
    if len(names) > 1:
        base = list(dict.fromkeys(x for n in names for x in ([unbroken(" ".join(inner[n])), inner[n][1]] if n in inner else [n])))
        other = [r for r in dict.fromkeys(r for n in names for r in respelled(n) + also(n)) if r not in base]
        # Telefon tek adı tire, virgül ve parantezden böler: "Matematik-Bilgisayar" tek başına "Matematik"i de tam sayardı.
        single = [n for n in names[:1] if not re.search(r"[-–,/(]", n)] if alone else [n for n in names if kalip.lower(n).strip() in BROAD]
        return [base] + [[n] for n in dict.fromkeys(single + [unbroken(" ".join(b)) for b in inner.values()])] + ([base + other] if other else [])
    n = names[0].strip()
    if n in inner:
        return [[unbroken(" ".join(inner[n]))]] + spellings([inner[n][1]])
    out = [names]
    out += [[x] for x in child(n)]
    if is_vet(n):
        out.append(list(VETERINER))
    out += [[r] for r in respelled(n)] + [[r, r + " Anabilim Dalı"] for r in also(n)]
    # "İlahiyat Fakültesi mezunu": telefon akademik satırda fakültenin adını taşıyan bölümü ("İlahiyat") bire bir saymaz.
    school = re.fullmatch(r"(.{3,}?)\s+Fakültesi", n)
    if school and not is_vet(n):
        out.append([n, school.group(1)])
    if OWN_WORDS.search(kalip.lower(n)):
        out.append([n, n + " Anabilim Dalı"])
    return out


# Akademik profilde alan elle yazılır, ekran "bölüm ya da anabilim dallarınız" der: "Tarih Anabilim Dalı", "Tarih Yüksek Lisans".
FORMS = ("Anabilim Dalı", "Ana Bilim Dalı", "Bilim Dalı", "ABD", "Bölümü", "Lisans", "Yüksek Lisans", "Doktora")
TITLED = re.compile(r"dalı\b|\babd\b|bölüm|fakülte|yüksekokul|enstitü|program|lisans|doktora")


def typed(name: str) -> list:
    """Adın profile yazılan öteki biçimleri. Telefon listedeki bir maddeyi "/" ile bölüp her parçayı ayrı ad sayar (Matcher.listedNames):
    biçimler tek maddede durur; 300 harften uzun maddeyi telefon aklında tutmaz, uzun ad ikiye ayrılır."""
    if TITLED.search(kalip.lower(name)):
        return []
    parts = [p for p in (" ".join(x.split()) for x in re.sub(r"\([^)]*\)", " ", name).split("/")) if p]
    whole = ["/".join(f"{p} {x}" for p in parts for x in some) for some in (FORMS, FORMS[:4], FORMS[4:])]
    return whole[:1] if len(whole[0]) <= 300 else whole[1:]


# Bu kadar ve daha çok adlı listede her adın dokuz yazılışı ayrı ayrı durmaz (once_each).
UZUN = 20


def once_each(names: list) -> list:
    """Uzun listenin adları, her biri bir kez (2027-01-01). "Mühendislik" isteyen satırın 161 adı dokuzar biçimiyle 50 bin harf tutuyordu;
    beş üniversitenin ilanı bütün okumaların onda biriydi, belleği az telefona ağır geliyordu.
    Telefon "Kimya Anabilim Dalı" maddesini hem öyle hem "Kimya" diye okur (Matcher.listedNames): ikisi için bir yazılış yeter. İçinde
    çerçeve sözcüğü olan ad ("Okul Öncesi Öğretmenliği") orada parçalanır, kendisi de kalır. "ABD" ya da "Doktora" yazan, yalnız bu uzun
    listelerde "alanınızı kontrol edin" görür."""
    out = []
    for n in names:
        parts = [p for p in (" ".join(x.split()) for x in re.sub(r"\([^)]*\)", " ", n).split("/")) if p]
        whole = "/".join(f"{p} {FORMS[0]}" for p in parts)
        if TITLED.search(kalip.lower(n)) or not parts or len(whole) > 300:
            out.append(n)
        elif any(CERCEVE.fullmatch(w) for p in [n, *parts] for w in phone_name(p).split()):
            out += [n, whole]
        else:
            out.append(whole)
    return list(dict.fromkeys(out))


def typed_names(rec: dict) -> dict:
    """Akademik kuralların iki ve daha çok adlı listelerine, adların profile yazılan öteki biçimleri de konur. Telefon tek adda bu
    sözleri adın parçası saymaz, listede ise adın kendisini arar (Matcher.anyListed): "Tıbbi Mikrobiyoloji Anabilim Dalı" yazan uzman
    40 puan düşüyordu (2026-12-25, bağımsız inceleme). Adlar ekranda yazmaz. Uzun listede her ad bir kez yazılır (once_each)."""
    done = []       # bir şartın iki yolunda aynı ölçü durur: uzatılmış 13 adlık liste ikinci gelişte uzun liste sanılmaz
    for s in ((rec.get("akademik") or {}).get("kurallar") or {}).get("sartlar") or []:
        for m in (m for w in s.get("yollar") or [] for m in w if m["alan"] in ("akademik_alan", "egitim")):
            key = "degerler" if m["alan"] == "akademik_alan" else "bolum"
            if len(m.get(key) or []) >= 2 and not any(m is x for x in done):
                done.append(m)
                m[key] = once_each(m[key]) if len(m[key]) >= UZUN else list(dict.fromkeys(m[key] + [x for n in m[key] for x in typed(n)]))
    return rec


class Compiler:
    """Bir okumanın kurallarını telefon biçimine çevirir. d, table, certs: sözlük, ikiz adlar, telefonun belge listesi."""

    def __init__(self, clean: dict, d=None, table: dict = None):
        import sozluk
        self.sozluk = sozluk
        if d is None:
            d, why = sozluk.load()
            if d is None:
                raise ValueError(why)
        self.d, self.table = d, sozluk.twins() if table is None else table
        self.certs = d.vocab.certs
        self.extra = extra_certs()
        self.clean = {s["id"]: s for s in clean["sartlar"]}
        self.rules, self.index, self.warn = [], {}, []
        self.shut = False   # derlenen kadro üst öğrenim mezununa kapalı mı (closed)
        self.fields = None  # derlenen akademik satırın telefona yazılacak alanları (one_diploma)
        self.last = None    # ilanın son başvuru günü (last_day)

    def add(self, rule: dict) -> int:
        key = json.dumps(rule, ensure_ascii=False, sort_keys=True)
        if key not in self.index:
            self.index[key] = len(self.rules)
            self.rules.append(rule)
        return self.index[key]

    def names(self, names: list, levels: list) -> list:
        """Bölüm / lise alanı adları telefonun kelimeleriyle; sözlüğün bilmediği ad yazıldığı gibi kalır."""
        q = {"title": "-", "education": list(levels), "departments": list(dict.fromkeys(names)), "any_department": False}
        seen, dead = self.sozluk.resolve_post(q, self.d)
        q = self.sozluk.partial_post(q, seen, self.d) if dead else self.sozluk.translated_post(q, seen)
        return self.sozluk.with_twins(q, self.table)["departments"]

    def education(self, measures: list, post: dict, default: list) -> list:
        """Bir yolun öğrenim ölçüleri: her biri tek başına yeten "egitim" ölçüleri (lise şartı yalnız liseyi, bölüm şartı lise
        üstünü bağlar). Birbirini tutmuyorsa boş liste (yol düşer); düzey ya da liste bilinmiyorsa ValueError."""
        lise = [m for m in measures if m["alan"] in ("lise_turu", "lise_alani")]
        rest = [m for m in measures if m["alan"] not in ("lise_turu", "lise_alani")]
        said = [m["degerler"] for m in rest if m["alan"] == "ogrenim"]
        levels = [x for x in LEVELS if all(x in v for v in said)] if said else (["ORTAOGRETIM"] if lise else default)
        if said and not levels:
            return []
        if not lise:
            one = self.level(rest, levels, post)
            asked = [n for m in rest if m["alan"] == "bolum" and m.get("ek") != "haric" for n in m.get("degerler") or []]
            if not one:
                return []
            if "alanlar" not in post or not one.get("bolum"):
                return [one]
            bare = {k: v for k, v in one.items() if k != "yakin"}      # yakın adların yolu bir kez yazılır
            return [{**(bare if n else one), "bolum": v} for n, v in enumerate(spellings(one["bolum"], len(asked) == 1)) if FTR not in v or FTR in one["bolum"]]
        if "ORTAOGRETIM" not in levels:
            raise ValueError("lise şartı lise üstü düzeyde")
        upper = [x for x in levels if x != "ORTAOGRETIM"]
        # "Lisenin X alanı ya da ön lisans": bölüm listesi verilmişse o da yalnız lise üstünündür.
        parts = [self.level([m for m in rest if m["alan"] != "bolum" or not upper] + lise, ["ORTAOGRETIM"], post)] + ([self.level(rest, upper, post)] if upper else [])
        return [x for x in parts if x]

    @staticmethod
    def lise_diploma(measures: list) -> list:
        """Lise alanını ya da türünü tek başına isteyen yol o lisenin diplomasını ister. Düzeyi başka bir cümle "en az lise" diye yazınca üst
        öğrenimin mezunu lisesi sorulmadan "Tam Uygun" çıkıyordu ("EML (Makine Bakım Onarım) mezunu olmak", 2026-12-28, 1c716a33: Anadolu liseli
        işletme mezunu). Telefon bu yolda üst mezunun da lisesine bakar. Düzeyi ya da bölümü aynı yolda yazan şart olduğu gibi kalır."""
        alone = any(m["alan"] in LISE for m in measures) and not any(m["alan"] in ("ogrenim", "bolum") for m in measures)
        return measures + [{"alan": "ogrenim", "degerler": ["ORTAOGRETIM"]}] if alone else measures

    def level(self, measures: list, default: list, post: dict):
        """Tek "egitim" ölçüsü; None: ölçüler birbirini tutmuyor. "yakin": adı yakın bölümler (paths), telefona gitmez."""
        levels, names, kind, ust, out_of, close = list(default), None, "", False, [], []
        for m in measures:
            a, v = m["alan"], m.get("degerler") or []
            if a == "ogrenim":
                ust = ust or m.get("ek") == "ust_olmaz"
            elif a == "lise_turu":
                kind = v[0] if len(set(v)) == 1 else ""
        if not levels:
            raise ValueError("öğrenim düzeyi yok")
        for m in measures:
            a, v = m["alan"], m.get("degerler") or []
            if a == "bolum" and m.get("ek") == "haric":
                out_of += self.names(v, levels)
                continue
            if a == "bolum" and not v:
                if m.get("ek") == "her" or post.get("any_department"):
                    continue
                own = list(post.get("departments") or [])
                if not own:
                    # "İlk okumanın listesi" denmiş ama o listede bölüm yok: "her bölüm" sanılmaz.
                    raise ValueError("ilk okumada bölüm listesi yok")
            elif a in ("bolum", "lise_alani"):
                own = self.names(v, levels)
            else:
                continue
            if names is None:
                names = own
            else:
                keep = {self.sozluk.listed_name(x) for x in own}
                names = [x for x in names if self.sozluk.listed_name(x) in keep]
                if not names:
                    return None
        out = {"alan": "egitim", "degerler": levels}
        if names:
            names, close = self.translators(names, {x for m in measures for x in m.get("degerler") or []}) if "LISANS" in levels else (names, [])
            names = self.same_names(names, post)
            if "alanlar" in post and any(ENGINEERING.match(kalip.lower(n).strip()) for n in names):
                names = names + [n for n in self.engineers() if n not in names]      # akademik karşılaştırmanın "Mühendislik"i hiçbir mühendisi tutmaz
            elif any(MUHENDISLIK.match(kalip.lower(n)) for n in names):
                names = names + [n for n in self.engineers(True) if n not in names]
            if "alanlar" in post and len(names) > 1 and any(map(is_vet, names)):
                names = names + [v for v in VETERINER if v not in names]
            out["bolum"] = names + [x for x in dict.fromkeys(m["denk"] for m in measures if m.get("denk")) if x not in names]
            close = [(*x, "LISANS") for x in close]
            if "alanlar" not in post and out["bolum"] == names:
                said = [x for m in measures for x in m.get("yakin") or []] if "LISANS" in levels else []
                close += [(said, lone(names + said), "LISANS")] if said else []
                shown = [n for x in close for n in x[0]]
                for lv in ("LISANS", "ONLISANS"):
                    if lv in levels:
                        close += [(*x, lv) for x in near(names, out_of + shown, lv, tuple(sorted(self.d.vocab.names[lv])))]
            if close:
                out["yakin"] = close
        else:
            out["her"] = True
        if out_of:
            out["haric"] = out_of
        if kind:
            out["lise"] = kind
        if ust or self.shut and set(levels) <= {"ORTAOGRETIM", "ONLISANS"}:
            out["ek"] = "ust_olmaz"
        return out

    @staticmethod
    def translators(names: list, said: set) -> tuple:
        """(kalan adlar, yakınlar). "İngilizce Mütercim ve Tercümanlık" isteyen kadronun listesine ikizi "Mütercim-tercümanlık (ingilizce)"
        de yazılınca Almanca, Arapça ve Rusça mezunu "Tam Uygun" görüyordu (2026-12-25): telefon ayraç içindeki dili okumaz. Dili adında
        yazan ad kalır; profilinde ayraçlı adı seçmiş aday, dili ne olursa olsun, bölüm adını ilandakiyle karşılaştırır."""
        kept, own = [], []
        for n in names:
            m = AYRACLI_DIL.fullmatch(kalip.lower(n).strip())
            if not m:
                kept.append(n)
                continue
            word = m.group(1)
            if not word.isalpha():
                return names, []        # "(ingilizce-fransızca)", "(BATI Dilleri)": ikizi tek bir dilin adı değildir
            full = ("İ" if word[0] == "i" else word[0].upper()) + word[1:] + " Mütercim ve Tercümanlık"
            own.append(full)
            if full not in names and full not in kept:
                kept.append(full)
        if not own:
            return names, []
        # Sözlük, ayraçsız adın ikizi diye "İngilizce, Fransızca Mütercim ve Tercümanlık"ı da eklemiş olabilir: aranan dil orada yoksa çıkar.
        kept = [n for n in kept if n in said or "," not in n or "mütercim" not in kalip.lower(n) or any(o.split()[0] in n for o in own)]
        both = [n for n in IKI_DILLI if n not in kept and any(o.split()[0] in n for o in own)]
        # ÖSYM çeviribilimi mütercim-tercümanlıkla aynı kodda sayar (4083); onun da dili ayraç içindedir. Arapça, Çince ve Rusça çeviribilim yoktur.
        science = CEVIRIBILIM if any(o.split()[0] in ("İngilizce", "Almanca", "Fransızca") for o in own) else []
        return kept, [(["Mütercim-tercümanlık (ingilizce)", "Mütercim Tercümanlık", *both, *science], lone(own + ["Mütercim Tercümanlık"] + both + science))]

    def paths(self, one: dict, asked: bool = False) -> list:
        """Öğrenim ölçüsünün yolları: kendisi ve adı yakın bölümlerin yolu. Telefon tek adlı ölçüde adın yalnız bir parçası tutunca "Bölüm
        adı ilandakiyle birebir eşleşmiyor, kontrol edin" der. Yakın adların listesi yolu yalnız o mezunlara açar, bütün adları
        taşıyan tek satır da bu soruyu sordurur; listede olmayan bölüm yine elenir. asked: soruyu kadronun öğrenim şartı soruyor; KPSS türü
        bölüme bağlı kadroda aynı soru ikinci kez puan düşürüp adayı "Az Uygun" yapıyordu (2026-12-25, 28c551aa.7)."""
        one, close = {k: v for k, v in one.items() if k != "yakin"}, one.get("yakin") or []
        def way(names, level):
            return {"alan": "egitim", "degerler": [level], "bolum": names, **({"ek": one["ek"]} if one.get("ek") else {})}
        ways, own = [[one]], one.get("bolum") or []
        if len(own) == 1 and self.torn(own[0], one["degerler"]):
            line = unbroken(own[0])
            ways = [[{**one, "bolum": [own[0], own[0] + " Programı"]}]]
            if len(line) <= 70 and len(line.split()) <= 7:        # daha uzun tek adı telefon şart saymaz, ilgisiz bölüme de "kontrol edin" der (clearDepartment)
                ways.append([{**one, "bolum": [line]}])
        return ways + [[way(list(names) if len(names) > 1 else [names[0], names[0] + " Programı"], lv)] + ([] if asked else [way([line], lv)]) for names, line, lv in close]

    def torn(self, name: str, levels: list) -> bool:
        """Telefon tek yazılan adı virgülden ve tireden böler: "Radyo, Televizyon ve Sinema" mezunu kendi kadrosunda eleniyor, "Maliye-Muhasebe"
        isteyen kadroda maliyeci "Uygun" çıkıyordu (2026-12-25, bütün bölümler tek tek denendi). Kendi listesinde tek program olarak duran ad
        iki maddeyle yazılır, listede ad bölünmeden karşılaştırılır; ayraçsız yazılmış tek satır ikinci yoldur (paths): adın parçasını taşıyan
        "kontrol edin" görür, ilgisiz bölüm elenir. "İktisat, İşletme, Maliye" tek ad değildir, bölünür. Parantezin içi aynı bölümün öteki adıdır; "Elektrik-Elektronik Mühendisliği"ni telefon tanır."""
        if "ORTAOGRETIM" in levels or "(" in name or not re.search(r"[-–,]", re.sub(r"elektrik\s*[-–]\s*elektronik müh", "", kalip.lower(name))):
            return False
        return any(words_of(name) in same_words(tuple(sorted(self.d.vocab.names[lv])))[0] for lv in {"ONLISANS", "LISANS"} & {*levels} or {"LISANS"})

    def engineers(self, odd: bool = False) -> list:
        """Telefonun lisans listesindeki mühendislik programları. odd: yalnız adı "Mühendisliği" ile bitmeyenler ("Biyomühendislik")."""
        names = {n.strip() for x in self.d.vocab.names["LISANS"] for n in x.split(" / ")}
        return sorted(n for n in names if "mühendisli" in kalip.lower(n) and "öğretmenliği" not in kalip.lower(n) and not (odd and kalip.lower(n).endswith("mühendisliği")))

    def measure(self, m: dict, post: dict = None) -> dict:
        a = m["alan"]
        if a == "deneyim" and m.get("en_az") is None and re.search(r"öğretim eleman", " ".join(m.get("degerler") or []), re.I):
            return {"alan": "ogretim_elemani"}   # ALES muafiyeti: süre değil, durum
        out = {k: v for k, v in m.items() if v not in (None, "", [])}
        if a == "yas":
            out.pop("ek")
            top, low, word = m.get("en_cok"), m.get("en_az"), m["ek"]
            if top is not None and word in ("doldurmamis", "bitirmemis", "gun_almamis"):
                # "35 yaşını doldurmamış": tamamladığı yaş en çok 34; "35 yaşından gün almamış": 34'ünü de tamamlamamış, en çok 33.
                out["en_cok"] = top - (2 if word == "gun_almamis" else 1)
                if word == "bitirmemis":
                    out["ek"] = "sinir"   # "yaşını bitirmek"i kurumlar iki türlü kullanıyor: sınırdaki tek yaş "kontrol edin"
            elif low is not None and word in ("doldurmus", "gun_almis"):
                out["en_az"] = low - (1 if word == "gun_almis" else 0)
            else:
                raise ValueError(f"yaş yazımı sınırla uyuşmuyor: {word}")
        elif a == "deneyim":
            # Aynı süreyi yazan ilk okumanın iş başlığı ve meslek kodları: bunlar olmadan telefon hiçbir çalışmayı sayamaz.
            first = (post or {}).get("experience") or {}
            if m.get("en_az") and first.get("min_days") == m["en_az"]:
                for here, there in (("isler", "jobs"), ("kodlar", "sgk_codes")):
                    if not out.get(here) and first.get(there):
                        out[here] = list(first[there])
            if "bakim" in (out.get("isler") or []) and not CARE.search(kalip.lower(" ".join(m.get("degerler") or []))):
                out["isler"] = [x for x in out["isler"] if x != "bakim"] or ["diger"]
        elif a == "belge":
            import kod
            out["kimlik"] = [self.documents([i for i in kod.certificate_ids(name, self.certs) if i not in DRIVING], name) or extra_ids(name, m["degerler"], self.extra)
                             for name in m["degerler"]]
            for ad, i in short_names(out["kimlik"], m["degerler"], self.extra):
                out["degerler"], out["kimlik"] = out["degerler"] + [ad], out["kimlik"] + [[i]]
        elif a == "dil" and not m.get("kodlar") and re.search(r"YÖKDİL[^,;.]{0,20}(hariç|dışında|kabul edilme)", m.get("ek") or ""):
            out["kodlar"] = ["yokdil_haric"]
        elif a == "kamu_gorevlisi_degil" and not m.get("degerler"):
            ek = m.get("ek") or ""
            if ek and re.search(r"4/B|sözleşmeli", ek) and not re.search(r"ayn[ıi]|istisna", ek):
                out["degerler"] = ["SOZLESMELI"]
                out.pop("ek", None)
        elif a == "kpss" and m.get("ek"):
            out["ek"] = ",".join(dict.fromkeys(YEAR.findall(m["ek"])))
        elif a == "ehliyet":
            out["degerler"] = [x.strip().upper() for x in m["degerler"]]
        elif a == "akademik_alan":
            out["degerler"] = self.same_names(m["degerler"], post or {})
            if any(ENGINEERING.match(kalip.lower(n).strip()) for n in m["degerler"]):
                # "Fizik, Kimya … veya Mühendislik alanlarından birinde yüksek lisans": akademik karşılaştırma "Mühendislik" adını hiçbir
                # mühendisin alanıyla eş saymaz; programların adları tek tek yazılır.
                out["degerler"] += [n for n in self.engineers() if n not in out["degerler"]]
        elif a == "ikamet" and m.get("ek") != "isyeri":
            import kod
            known = [i for name in m["degerler"] for i in kod.provinces(name)]
            if len(known) < len(m["degerler"]):
                raise ValueError(f"il adı tanınmadı: {m['degerler']}")
            out["degerler"] = list(dict.fromkeys(known))
        return out

    @staticmethod
    def documents(ids: list, name: str) -> list:
        """Belge adının telefon kimlikleri. Silahlı kart isteyen kadroya silahsız kart yetmez; mesleği yazılı bir ustalık
        belgesi de her ustalık belgesi değildir ("ustalik?": telefon "belgenizin mesleğini kontrol edin" der)."""
        import kalip
        low = kalip.lower(name)
        if "kalorifer" in ids and "dogalgaz" not in ids and re.search(r"doğal\s*gaz\w*\s+yakıt", low) and not re.search(r"katı|sıvı", low):
            # MEB'in "Doğalgaz Yakıtlı Kalorifer Ateşçisi" kursu telefonun doğalgaz belgesidir; anahtar sözü araya giren "yakıtlı"yı tanımaz.
            ids = ["dogalgaz" if i == "kalorifer" else i for i in ids]
        if "ismakinesi" not in ids and re.search(r"\biş\s+makin[ea]leri\w*\s+(kullanma|operatör)", low):
            ids = ids + ["ismakinesi"]      # telefonun anahtarı tekildir: "iş makinesi operatör"
        if "gemiadami" not in ids and SEAFARER.search(low):
            ids = ids + ["gemiadami"]       # telefonun anahtarı "yeterlik"tir, ilanlar "yeterlilik" yazar
        if "ogg" in ids or "ogg_silahli" in ids:
            armed = "silahlı" in low and "silahsız" not in low
            ids = [i for i in ids if i not in ("ogg", "ogg_silahli")] + ["ogg_silahli" if armed else "ogg"]
        words = [w for w in re.findall(r"[^\W\d_]+", low) if len(w) > 2]
        bare = [w for w in words if not PLAIN.match(w)]
        trade = bare or [w for w in words if TRADE.match(w)]
        return [i + "?" if i in BRANCHED and (trade if i in TRADES else bare) else i for i in ids]

    @staticmethod
    def specialist(sart: dict, post: dict) -> dict:
        """"Radyoloji alanında tıpta uzmanlığını almış olmak": ikinci okuma uzmanlığın dalını ölçüye değil, yanına bir "kontrol edin"
        cümlesine yazıyor. Yolda yalnız derece kalınca profilinde "Doktora" yazan herkes (veteriner, hukukçu) o kadroya uygun
        çıkıyordu (2026-12-25, 58 kadro). Dal, kadronun ilk okumadaki alanlarıdır, satır hangisinin uzmanlığını istediğini söylüyorsa yalnız
        odur (branches); ALES muafiyetindeki uzmanlığın dalı yoktur."""
        fields = post.get("alanlar") or []
        if not fields or sart["sinif"] != "karsilastir" or any(m["alan"] in ("ales", "deneyim", "dil") for y in sart["yollar"] for m in y["hepsi"]):
            return sart
        out = []
        for y in sart["yollar"]:
            ms = y["hepsi"]
            if any(m["alan"] == "akademik_derece" and set(m["degerler"]) <= UZMANLIK for m in ms) and not any(m["alan"] in ("akademik_alan", "bolum") for m in ms):
                # Yan dalın uzmanlık belgesi profilde yok; dalın adı alanda karşılaştırılır.
                ms = [m for m in ms if m["alan"] != "belge" or not all("uzman" in kalip.lower(d) for d in m["degerler"])]
                y = {**y, "hepsi": ms + [{"alan": "akademik_alan", "degerler": post.get("dallar") or list(fields), "ek": "DOKTORA"}]}
            out.append(y)
        return {**sart, "yollar": out}

    @staticmethod
    def same_names(names: list, post: dict) -> list:
        """Akademik satırın alan adları, ilk okumanın aynı alana verdiği yazımla birlikte: ekran "alanınızı ilanlarda geçtiği gibi yazın"
        der, profildeki ad ikisinden biri olabilir ("Doğalgaz" / "Doğal Gaz", "Teknolojileri" / "Teknolojisi"). Yalnız eki ya da harfi
        ayrı yazılmış ad, iki okumada da karşılığı olmayan iki addır; "Kamu Hukuku" ile "Özel Hukuk" öyle değildir."""
        fields, keys, asked = post.get("alanlar") or [], {field_key(n) for n in names}, post.get("adlar") or set()
        lone = keys - {field_key(f) for f in fields}
        def same(k):
            return k in keys or k not in asked and any(k[:3] == o[:3] and difflib.SequenceMatcher(None, k, o).ratio() >= 0.8 for o in lone)
        # Telefonun zaten aynı gördüğü yazım eklenmez: iki ad bir liste sayılır, yakın alana "kontrol edin" yerine "uymuyor" denir.
        def plain(n):
            return phone_name(n if len(names) > 1 else UNIT.sub(" ", kalip.lower(n)))
        return names + [f for f in fields if same(field_key(f)) and plain(f) not in {plain(n) for n in names}]

    def ways(self, sart: dict, post: dict, default: list) -> list:
        out, more = [], []      # more: adı yakın bölümlerin yolları
        # "Doktora, eczacılıkta ya da veteriner hekimlikte uzmanlık": profilin "Doktora" seçeneği uzmanlığı da kapsıyor. Ayrı belge
        # yolu yalnız ALES puanı olmayana "belge isteniyor" derdi.
        doctor = any(m["alan"] == "akademik_derece" and "DOKTORA" in m["degerler"] for y in sart["yollar"] for m in y["hepsi"])
        for y in sart["yollar"]:
            if doctor and len(y["hepsi"]) == 1 and y["hepsi"][0]["alan"] == "belge" and all("uzmanlık" in kalip.lower(d) for d in y["hepsi"][0]["degerler"]):
                continue
            edu, rest = ([m for m in y["hepsi"] if (m["alan"] in EGITIM) == e] for e in (True, False))
            way = [self.measure(m, post) for m in rest]
            same = self.inner(way, {k for k, m in enumerate(rest) if len(m.get("degerler") or []) == 1})
            if edu:
                ones = self.education(edu, post, default)
                if not ones:
                    # Yol kendi içinde çelişiyor. Sessizce atılırsa o yoldan giren aday "Uygun Değil" görür.
                    raise ValueError("bir yolun öğrenim ölçüleri birbirini tutmuyor")
                routes = [self.paths(e, bool(post.get("bolum_soruldu"))) for e in ones]
                out += [r[0] + w for w in same for r in routes]
                more += [p + w for w in same for r in routes for p in r[1:]]
            else:
                out += same
        return out + more[:max(0, MAX_WAYS - len(out))]

    @staticmethod
    def inner(way: list, alone: set) -> list:
        """Yolun, istenen alanın her yazımıyla halleri (spellings); ilki ilanınki. alone: ilanın tek ad yazdığı ölçülerin sırası."""
        said = {k: spellings(m["degerler"], k in alone) for k, m in enumerate(way) if m["alan"] == "akademik_alan"}
        first = [{**m, "degerler": said[k][0]} if k in said else m for k, m in enumerate(way)]
        # Fizyoterapist de lisansından ötürü bu adı taşır: yol yalnız hekime açıktır (2026-12-25, 64b2ce67 ve db0ba078). İlan bu adı kendisi
        # yazıp "uzmanlık belgesi" istediğinde de öyle (f0271708.a16): telefon doktorayı uzmanlıktan ayıramaz.
        expert = any(m["alan"] == "akademik_derece" and m["degerler"] == ["TIPTA_UZMANLIK"] for m in way)
        doctor = lambda names, k: [{"alan": "akademik_alan", "degerler": ["Tıp", "Tıp Doktorluğu"]}] if FTR in names and (expert or FTR not in way[k]["degerler"]) else []
        out = [first + next((g for g in (doctor(said[k][0], k) for k in said) if g), [])]
        for k in said:
            # Aynı alanı iki derecede isteyen yolda ("yüksek lisans ve doktorasını … alanında") ikisi birlikte değişir.
            both = [n for n in said if way[n]["degerler"] == way[k]["degerler"]]
            for v in said[k][1:] if both[0] == k else []:
                out.append([{**x, "degerler": v} if n in both else x for n, x in enumerate(first)] + doctor(v, k))
        return out

    def check(self, sart: dict, why: str) -> dict:
        self.warn.append(f"kontrol'e indi: {why} | {sart['metin'][:90]}")
        return {"baslik": sart["baslik"], "metin": sart["metin"], "sinif": "kontrol"}

    def folded(self, sartlar: list, academic: bool) -> list:
        """Karşılaştırılan bir şartın zaten cevapladığı "kontrol" cümlesi o şartın metnine eklenir, ayrıca sorulmaz:
        "pasif öğrenci kaydı da bulunmamak" öğrencilik şartının, "ön lisans ya da lisans mezunu olmamak" üst mezuna kapalı öğrenim
        şartının sözüdür. Akademik kadroda "kadroyla ilgili bölümden mezun olmak" alanla aynı şeydir: bilgi satırında görünür."""
        out = list(sartlar)
        def into(s, home):
            k = next((n for n, x in enumerate(out) if x["sinif"] == "karsilastir" and x["yollar"] and home(x)), None)
            if k is not None:
                out[k] = {**out[k], "metin": out[k]["metin"].strip() + " " + s["metin"].strip()}
                out.remove(s)
        for s in sartlar:
            t = kalip.lower(s["metin"])
            if s["sinif"] != "kontrol":
                continue
            if s["baslik"] == "ogrencilik" and re.search(r"pasif|dondur", t):
                into(s, lambda x: all(m["alan"] == "ogrenci_degil" for y in x["yollar"] for m in y["hepsi"]))
            elif s["baslik"] == "ogrenim" and re.search(r"mezunu?\s+olmam(?:ak|ış)", t):
                into(s, lambda x: all(m["alan"] == "ogrenim" and (m.get("ek") == "ust_olmaz" or self.shut and set(m["degerler"]) <= {"ORTAOGRETIM", "ONLISANS"})
                                      for y in x["yollar"] for m in y["hepsi"]))
            elif s["baslik"] == "ogrenim" and academic and re.search(r"ilgili\s+(?:bir\s+)?(?:bölüm|alan|program)", t):
                out[out.index(s)] = {**s, "baslik": "akademik"}
        return out

    @staticmethod
    def unit_names(post: dict) -> list:
        """Alanını hiçbir yerde yazmayan öğretim üyesi satırının anabilim dalı; başka satır için boş. Yalnız gerçek bir anabilim dalı doktora
        alanıdır; meslek yüksekokulunun programı ya da "Klinik Bilimler Bölümü" değildir."""
        dal = kalip.lower(post.get("birim") or "").split("/")[-1]
        unit = " ".join(UNIT.sub(" ", OFFICE.sub(" ", dal)).split())
        if post["alanlar"] or post.get("meslek") or len(re.findall(r"[^\W\d_]", unit)) < 4 or not BRANCH_UNIT.search(dal) or post.get("unvan") not in FACULTY:
            return []
        name = " ".join(w if w == "ve" else ("İ" if w[0] == "i" else w[0].upper()) + w[1:] for w in unit.split())
        return [name] + (["Tıbbi " + name] if unit in TIBBI and "tıp" in kalip.lower(post.get("fakulte") or "") else [])

    @staticmethod
    def unit_field(rules: list, post: dict) -> list:
        """"Tıp Doktoru olmak, ilgili alanda uzmanlık eğitimi almış olmak" (Mikrobiyoloji Anabilim Dalı): satır alanın adını yazmıyor.
        Telefon böyle satırda alanı kadronun birimiyle kendisi karşılaştırır, ama bir şart bölüm adı ("Tıp") yazınca alanı orada
        karşılaştırılmış sayar; kardiyoloji uzmanı hekim o kadroda "Tam Uygun" çıkardı (2026-12-25, 0705ccb0). Birim, şart olarak yazılır."""
        ms = [m for r in rules if r["sinif"] == "karsilastir" for w in r["yollar"] for m in w]
        names = Compiler.unit_names(post)
        if not names or any(m["alan"] == "akademik_alan" for m in ms) or not any(m.get("bolum") for m in ms):
            return rules
        name, ways = names[0], [[{"alan": "akademik_alan", "degerler": [n]}] for n in names]
        # Yerine yazılan cümle, uzmanlığın ya da doktoranın dalını söyleyen cümledir; birimin adı geçen başka bir şart sorulmaya devam eder.
        said = next((r for r in rules if r["sinif"] == "kontrol" and r["baslik"] == "akademik" and DEGREE_IN.search(kalip.lower(r["metin"])) and
                     f" {phone_name(name)} " in f" {phone_name(r['metin'])} "), None)
        one = {"baslik": "akademik", "metin": said["metin"] if said else f"Kadronun anabilim dalı: {name}.", "sinif": "karsilastir", "yollar": ways}
        return [one if r is said else r for r in rules] + ([] if said else [one])

    @staticmethod
    def held(rules: list, academic: bool) -> dict:
        """Karşılaştırılan başlıklar ve her birinde uygun adaydan bile düşen puanlar (puan → şart)."""
        out = {}
        for r in rules:
            if r["sinif"] == "karsilastir":
                out.setdefault(place(r, academic), {})[min(max(map(standing, w)) for w in r["yollar"])] = r
        return out

    @staticmethod
    def left(held: dict) -> int:
        return 100 - sum(min(40, sum(costs)) for costs in held.values())

    @staticmethod
    def never_ok(held: dict):
        """Telefonun kimseye "tamam" demediği deneyim ya da dil şartının yolları; yoksa None."""
        return next((r["yollar"] for costs in held.values() for r in costs.values()
                     for one in [{m["alan"] for w in r["yollar"] for m in w}] if one <= {"deneyim", "dil"} and len(one) == 1 and all(any(map(standing, w)) for w in r["yollar"])), None)

    @staticmethod
    def papers(rules: list, academic: bool) -> list:
        """Telefonun listesinde olmayan belge (20) ile "diğer" işte deneyim (15) birlikte, her şartı sağlayan adayı bile "Az Uygun"
        gösterirdi (2026-12-25: Uzakyol Kaptanı belgesi ve deniz hizmeti). Belge o zaman "İlandan kontrol edin" satırında sorulur: şart
        yine ekrandadır, aday yine "Tam Uygun" olmaz."""
        held = Compiler.held(rules, academic)
        def paper(r):
            return r["sinif"] == "karsilastir" and all(m["alan"] == "belge" and standing(m) == 20 for w in r["yollar"] for m in w)
        # Mesleği telefonun iş listesinde olmayan aday "Diğer"i seçer (mimar, kaptan): deneyim ona hiçbir zaman "tamam" demez.
        other = any(m["alan"] == "deneyim" and "diger" in (m.get("isler") or []) for r in rules if r["sinif"] == "karsilastir" for w in r["yollar"] for m in w)
        cost = sum(min(40, sum(costs)) for k, costs in held.items() if k != "EXPERIENCE") + max(15 * other, min(40, sum(held.get("EXPERIENCE", {}))))
        # Akademik kadroda "akademik" başlıklı "kontrol" yalnız bilgidir: belge "belge" başlığında sorulur.
        return [{"baslik": "belge" if academic and r["baslik"] == "akademik" else r["baslik"], "metin": r["metin"], "sinif": "kontrol"} if paper(r) else r for r in rules] if 100 - cost < LEAST else rules

    @staticmethod
    def one_question(rules: list, academic: bool) -> list:
        """Telefon "kontrol" için başlık başına puan düşer: altında hiçbir şey karşılaştırılmayan başlıkta 20, sonraki her birinde 15;
        karşılaştırılan başlıkta 10, orada zaten bir şey soruyorsa 5 (MacRules.unknown). Bilişim kadrosunun onlarca beceri cümlesi üç
        başlığa dağılınca her şartı sağlayan aday bile "Az Uygun"a iniyordu (2026-12-25). Aday bunları tek soru olarak görür ("İlandan
        kontrol edin"): hepsi tek başlıkta, varsa karşılaştırılan bir başlıkta yazılır. Başlığın adı, telefon "ilanda belge şartı yok"
        demesin diye ölçüsüz bir yolda kalır; "kontrol"ün yolları karşılaştırılmaz.

        Kadro uygun adaya zaten 30 puanlık soru soruyorsa (belge ve iş alanı) bir soru daha onu "Az Uygun" yapar: cümleler o zaman
        telefonun kimseye "tamam" demediği deneyim ya da dil satırında, o şartın yollarıyla durur; aday orada zaten ilana bakar."""
        def asks(r):
            return r["sinif"] == "kontrol" and not (academic and r["baslik"] == "akademik")
        rules = Compiler.papers(rules, academic)
        if not any(map(asks, rules)):
            return rules
        held = Compiler.held(rules, academic)
        names = [b for b in HEADINGS if HEADINGS[b] in held and not (academic and b == "akademik")]
        if not names and len({r["baslik"] for r in rules if asks(r)}) == 1:
            return rules
        home = max(names, key=lambda b: sum(held[HEADINGS[b]]) > 0) if names else "ozel"
        left = Compiler.left(held)
        cost = 20 if not names else 5 if sum(held[HEADINGS[home]]) else 10
        if left >= LEAST > left - cost:
            ways = Compiler.never_ok(held)
            if ways:
                return [{**r, "sinif": "karsilastir", "yollar": ways} if asks(r) else r for r in rules]
        def moved(r):
            if not asks(r) or r["baslik"] == home:
                return r
            mark = {"belge": "belge", "ogrencilik": "ogrenci_degil", "kpss": "kpss", "yas": "yas", "cinsiyet": "cinsiyet"}.get(r["baslik"])
            return {**r, "baslik": home, **({"yollar": [[{"alan": mark}]]} if mark else {})}
        return [moved(r) for r in rules]

    @staticmethod
    def no_physician(sartlar: list) -> list:
        """"Tezli yüksek lisans yapmış ya da lisans ve yüksek lisansı birlikte veren programdan (Tıp, Diş Hekimliği, Eczacılık, Veteriner) mezun
        olmak": kendi alanı bunlardan olmayan satırda ikinci yol kimseye açık değildir, ama kuralda bölüm adı durunca telefon alan satırını
        kapatır; lisansı Çevre Mühendisliği, yüksek lisansı bambaşka olan aday "Tam Uygun" görürdü (d09bf731.a6, 2026-12-26)."""
        def named(y):
            return [n for m in y["hepsi"] if m["alan"] == "bolum" and m.get("ek") not in ("her", "haric") for n in m["degerler"]]
        def medical(n):
            return is_vet(n) or kalip.lower(n) in HEKIM
        def idle(s, y):
            return s["sinif"] == "karsilastir" and bool(named(y)) and all(map(medical, named(y))) and any(not named(x) for x in s["yollar"])
        own = [n for s in sartlar for y in s["yollar"] if not idle(s, y) for n in named(y) + [n for m in y["hepsi"] if m["alan"] == "akademik_alan" for n in m["degerler"]]]
        if not own or any(map(medical, own)):
            return sartlar
        return [{**s, "yollar": [y for y in s["yollar"] if not idle(s, y)]} if any(idle(s, y) for y in s["yollar"]) else s for s in sartlar]

    def fields_asked(self, sartlar: list, post: dict) -> dict:
        """Akademik satırın lisansta ("lisans") ve lisansüstünde ("ust") istediği alanlar, iki şartı da tek diplomanın tutabildiği satırda; başka
        satır için boş. "tek": lisansüstü alanı her yolda aynı; telefon onu kendi alan satırında karşılaştırabilir (one_diploma)."""
        first, upper, closed, plain = [], [], True, []
        for s in sartlar:
            ways = [([n for m in y["hepsi"] if m["alan"] == "bolum" and m.get("ek") not in ("her", "haric") for n in m["degerler"]],
                     [n for m in y["hepsi"] if m["alan"] == "akademik_alan" for n in m["degerler"]]) for y in s["yollar"]] if s["sinif"] == "karsilastir" else []
            if not any(a or b for a, b in ways):
                continue
            if any(m["alan"] in ("ales", "dil") or m["alan"] == "bolum" and m.get("ek") == "haric" or m.get("denk") for y in s["yollar"] for m in y["hepsi"]):
                return {}
            rest = [[m for m in y["hepsi"] if m["alan"] != "akademik_alan"] for y in s["yollar"]]
            if not any(a for a, _ in ways) and all(b for _, b in ways) and all(r == rest[0] for r in rest):
                ways = [([], list(dict.fromkeys(n for _, b in ways for n in b)))]        # "X ya da Y dalında doktora" iki yol yazılmış: tek liste
            first += [a for a, _ in ways if a]
            plain += [n for a, _ in ways for n in a] if all(a for a, _ in ways) else []
            if any(b for _, b in ways):
                upper += [b for _, b in ways if b]
                closed = closed and all(b for _, b in ways)
        keys = same_field
        if not upper:
            # "Siyaset Bilimi ve Kamu Yönetimi lisans mezunu olup tezli yüksek lisans yapmış olmak": lisansı başka, yüksek lisansı bu alanda olan da
            # tutuyordu. Hekimin, eczacının adı yalnız lisans diplomasından gelir; fakültenin bölümleri burada bilinmez.
            only = list(dict.fromkeys(plain))
            return {"lisans": only, "ust": [], "tek": False} if only and not any(GENEL_AD.search(kalip.lower(n)) for n in only) and not all(is_vet(n) or kalip.lower(n) in HEKIM for n in only) else {}
        # Yanındaki "ya da Tıp, Diş Hekimliği, Eczacılık, Veteriner mezunu olmak" yolu lisansüstünün alanını istemez, karışmaz.
        lisans_, ust = list(dict.fromkeys(n for a in first if keys(a) & keys(b for u in upper for b in u) for n in a)), list(dict.fromkeys(n for b in upper for n in b))
        if not ust or any("(" in n and not branch(n) or GENEL_AD.search(kalip.lower(n)) for n in lisans_ + ust) or FTR_AD & keys(ust):
            return {}
        same = closed and all(all(keys([n]) & keys(b) for n in ust) for b in upper) and all(map(read_whole, ust))
        shared = [bool(keys(a) & keys(ust)) for a in first]
        program = {phone_name(p) for n in self.d.vocab.names["LISANS"] for p in (n, *n.split(" / "))}
        if first:
            # Lisansüstünde sayılıp lisansta sayılmayan program varsa ("lisansı Mimarlık; doktorası Mimarlık ya da İnşaat Mühendisliği") lisans
            # bölümü kuralda kalır: "haric" İnşaat mezununu yakalayamazdı.
            return {"lisans": lisans_, "ust": ust, "tek": same and all(shared) and not (keys(ust) - keys(lisans_)) & program} if any(shared) else {}
        # Lisans istemeyen satırda da genel profildeki lisans bölümü lisansüstü alanı yerine geçiyordu ("İnşaat Mühendisliği alanında doktora").
        # Öğretim üyesinin iki adlı alanı ("Göz Hastalıkları", "Oftalmoloji") da aynı satırda karşılaştırılır: alanını yazmamış hekime
        # "alanınız uymuyor" yerine "alanınızı ekleyin" denir.
        read = keys(post["alanlar"])
        twice = post.get("unvan") in FACULTY and any(len(writings(n)) > 1 for n in ust) and all(keys([n]) & read for n in ust) and all(keys([f]) & keys(ust) for f in post["alanlar"])
        return {"lisans": [], "ust": ust, "tek": True} if same and (twice or keys(ust) & program) else {}

    def one_diploma(self, rules: list, post: dict) -> list:
        """"Lisans, yüksek lisans ve doktorasını Makine Mühendisliği alanında yapmış olmak" (2026-12-26, 13 ilan 41 kadro): telefon kuraldaki
        her alanı genel profilin bölümleriyle akademik alanların birleşik listesinde arar, tek diploma iki şartı birden tutuyordu. Lisansı
        Fizik doktorası Makine olan da, lisansı Makine doktorası Fizik olan da "Tam Uygun" görüyordu.

        Lisansüstünün alanı telefonun kendi alan satırına bırakılır: orada yalnız akademik profildeki alanlar sayılır. Lisans şartında
        istenen alandan olmayan yaygın programlar "haric" yazılır: profilinde onlardan biri de duran aday "bölümünüzü kontrol edin" görür,
        kimse elenmez (ikinci yol lisans diplomasını belge olarak sorar). Şart "akademik" başlığında durur; "ogrenim"de dursaydı "Yalnız
        alanım" süzgeci kadroyu her adaya kendi alanı diye gösterirdi (AcademicAnalyzer.inField). Derecelerin alanı ayrı ayrı yazılmış
        satırda alan kuralları kalır, lisans şartına yalnız "haric" eklenir."""
        ask, rank = post.get("soru") or {}, post.get("unvan")
        if not ask or self.bare_field(rules, post):
            return rules
        lisans_, ust = ask["lisans"], ask["ust"]
        shut = {"alan": "egitim", "degerler": ["LISANS"], "her": True, "haric": strangers(lisans_ + ust)} if lisans_ else {}
        paper = {"alan": "belge", "degerler": [f"{n} lisans diploması" for n in lisans_], "kimlik": [[] for _ in lisans_]}
        keys, out = same_field(ust or lisans_), []
        for r in rules:
            ms = [m for w in r["yollar"] for m in w] if r["sinif"] == "karsilastir" else []
            field, study = any(m["alan"] == "akademik_alan" for m in ms), any(m.get("bolum") for m in ms)
            if not (field and ask["tek"] or study):
                out.append(r)
                continue
            ways, more = [], []
            for w in r["yollar"]:
                mine = any(m.get("bolum") and keys & {phone_name(p) for n in m["bolum"] for p in (n, *n.split("/"))} for m in w)
                if ask["tek"]:
                    rest = [m for m in w if m["alan"] != "akademik_alan" and not m.get("bolum") and not self.by_law(m, rank)]
                    if any(m.get("bolum") for m in w):
                        ways.append([shut] + rest)
                        more.append([{k: v for k, v in shut.items() if k != "haric"}, paper] + rest)
                    else:
                        ways.append(rest)
                elif mine:
                    ways.append(w + [shut])
                    more.append(w + [paper])
                else:
                    ways.append(w)
            ways = [w for k, w in enumerate(ways + more) if w not in (ways + more)[:k]]
            if [] in ways:      # öğretim üyesinin derecesini kanun satırı sorar (faculty)
                out.append({"baslik": "akademik", "metin": r["metin"], "sinif": "kontrol"})
            else:
                out.append({**r, "yollar": ways, **({"baslik": "akademik"} if ask["tek"] else {})})
        if ask["tek"]:
            # "İnşaat Müh." yazan aday kural listesinde lisans diplomasıyla tutuyordu; telefonun satırı kısaltmayı "alan uymuyor" sayardı.
            every = list(dict.fromkeys(x for n in ust for x in (*writings(n), *self.joined(n), *([n[:-len("Mühendisliği")] + "Müh."] if n.endswith(" Mühendisliği") else []))))
            if len(every) > 1 or {field_key(n) for n in every} != {field_key(f) for f in post["alanlar"]}:
                self.fields = [" / ".join(every)]       # tek madde: telefon onu hangi derecenin alanı diye ayırmaz
        return out

    def joined(self, name: str) -> list:
        """Telefonun bölüm listesinde bu addan yalnız tiresi, virgülü ya da "ve"si başka olan adlar: "Elektronik-Haberleşme Mühendisliği",
        "Elektronik ve Haberleşme Mühendisliği"."""
        def bare(n):
            return [w for w in phone_name(n).split() if w != "ve"]
        return [p for n in same_words(tuple(self.d.vocab.names["LISANS"]))[0].get(words_of(name), []) for p in n.split(" / ") if "(" not in p and bare(p) == bare(name) and kalip.lower(p) != kalip.lower(name)]

    @staticmethod
    def not_said(s: dict, post: dict) -> bool:
        """Akademik satırın kendi sözü olmayan öğrenim şartı; okuyucu yönetmelikten ya da satırın başka şartından çıkarmıştır. Şart
        yazılmaz, satırın kendi şartı ve telefonun yönetmelik satırı yeter.
        - Meslek yüksekokulu satırı kendi sözüyle lisans istiyorsa (ilk okuma da öyle okudu) yanındaki "en az tezli yüksek lisans"
          yönetmeliğin genel sözüdür; bu okulların bazı alanlarına lisans ve belgeli tecrübeyle de başvurulur (md. 7/4; Kafkas 6f00a396).
        - "Tıp Fakültesi mezunu olmak (aranan tıpta uzmanlık bunu gerektirir)": profiline yalnız uzmanlık dalını yazan hekime "alanınız
          bulunamadı" denirdi (Balıkesir 295a575d).
        - Bilim alanı yabancı dil olan öğretim ve araştırma görevlisi kadrosunda ilanın genel "en az 50"si: yönetmelik o kadroda en az
          85 ister (md. 6/4), telefon bunu kendisi yazar. Milli Savunma Üniversitesi kendi yönetmeliğine bağlıdır, ilanındaki 50 geçerlidir."""
        if "alanlar" not in post or s["sinif"] != "karsilastir" or not s["yollar"]:
            return False
        ms = [y["hepsi"] for y in s["yollar"]]
        if post.get("yabanci") and post.get("unvan") in ("OGRETIM_GOREVLISI", "ARASTIRMA_GOREVLISI") and all(m["alan"] == "dil" for y in ms for m in y):
            return any((m.get("en_az") or 0) < FOREIGN_MIN for y in ms for m in y)
        return bool(post.get("meslek")) and post.get("derece") == "LISANS" and \
            all([m["alan"] for m in y] == ["akademik_derece"] and "TEZLI_YUKSEK_LISANS" in y[0]["degerler"] for y in ms) or \
            "gerektirir" in kalip.lower(s["metin"]) and all(m["alan"] in EGITIM for y in ms for m in y)

    @staticmethod
    def academic_question(s: dict, post: dict) -> dict:
        """Akademik satırın karşılaştırılmayan şartı. Telefon "akademik" başlıklı "kontrol"ü yalnız bilgi olarak yazar, çünkü her
        satırda "… konusunda çalışmaları olmak" vardır. Derecenin nerede ya da hangi dalda yapıldığı öyle değildir, onu sağlamayan
        başvuramaz ("ilk 100'deki bir üniversiteden doktora", "tezli yüksek lisansı … dallarının birinde yapmış olmak"): soru olur.
        Profesörlüğün "doçentlikten sonra 5 yıl"ı ise kanunun şartıdır, telefon onu her profesör kadrosunda kendisi sorar."""
        t, r = kalip.lower(s["metin"]), {"baslik": s["baslik"], "metin": s["metin"], "sinif": s["sinif"]}
        if r["sinif"] == "kontrol" and (post.get("unvan") == "PROFESOR" and AFTER_DOCENT.search(t) or DIL_BELGESI.search(t) and not re.search(r"\d|\bders\b", t)):
            r["sinif"] = "bilgi"
        elif r["sinif"] == "kontrol" and r["baslik"] == "akademik" and not ROUTE.search(t) and (
                DEGREE_DONE.search(t) and not WORKS.search(t) or SPECIALIST.search(t) and post.get("alanlar") and not branches([t], post["alanlar"])):
            r["baslik"] = "ogrenim"      # "Klinik nörofizyoloji uzmanı olmak": karşılaştırılan alanlar arasında adı yok
        elif r["sinif"] == "kontrol" and r["baslik"] == "akademik" and TRAINED.search(t):
            r["baslik"] = "belge"        # "Tiroid ultrasonografisi konusunda eğitim almış olmak": çalışma konusu değil, eğitimi olmayan başvuramaz
        return r

    @staticmethod
    def law_years(rules: list, post: dict) -> list:
        """Profesörlüğün "ilgili bilim alanında en az 5 yıl çalışmış olmak" şartı deneyim olarak yazılmışsa (5b55f376, aa83f59a): kanunun
        şartıdır, telefon onu her profesör kadrosunda kendisi sorar. İki kez sorulunca her şartı sağlayan aday %75'te kalıyordu."""
        def law(r):
            return post.get("unvan") == "PROFESOR" and r["baslik"] in ("deneyim", "akademik") and r["sinif"] in ("karsilastir", "kontrol") and \
                KANUN_5_YIL.search(kalip.lower(r["metin"])) and all(m["alan"] == "deneyim" for w in r.get("yollar") or [] for m in w)
        return [{"baslik": r["baslik"], "metin": r["metin"], "sinif": "bilgi"} if law(r) else r for r in rules]

    @staticmethod
    def with_equivalents(s: dict) -> dict:
        """Denk fakülteleri de alan şartın bölüm ölçüleri "denk" sözüyle (equivalents); başka şart olduğu gibi."""
        denk = equivalents(s) if s["sinif"] == "karsilastir" else ""
        if not denk:
            return s
        return {**s, "yollar": [{**y, "hepsi": [{**m, "denk": denk} if m["alan"] == "bolum" and m.get("ek") not in ("her", "haric") else m for m in y["hepsi"]]}
                                for y in s["yollar"]]}

    @staticmethod
    def religious(s: dict) -> dict:
        """"Dini yükseköğrenim" sorusu, yönetmelikteki fakültelerin programlarıyla karşılaştırılır; ilahiyat mezunu "kontrol edin"le
        "Kısmen" kalmaz, ilgisiz bölümün mezunu elenir."""
        if s["sinif"] != "kontrol" or s["baslik"] != "ogrenim" or not DINI.search(kalip.lower(s["metin"])):
            return s
        return {**s, "sinif": "karsilastir", "yollar": [{"hepsi": [{"alan": "bolum", "degerler": list(DINI_BOLUM), "ek": "", "yakin": list(DINI_YAKIN)}]}]}

    @staticmethod
    def scored(s: dict, post: dict) -> dict:
        """"KPSS puanı gerekir; ilanda puan türü yazmıyor" (İŞKUR'un "KPSS puan sıralaması"): türü ilk okuma öğrenim düzeyinden
        biliyorsa karşılaştırılır. Yoksa puanı hiç olmayan aday da puanı olan da aynı "kontrol edin"i görürdü."""
        if s["baslik"] != "kpss" or s["sinif"] == "bilgi" or not post.get("kpss_types") or not TURSUZ.search(kalip.lower(s["metin"])) or \
                any(m.get("degerler") for y in s["yollar"] for m in y["hepsi"]):
            return s
        return {**s, "sinif": "karsilastir", "yollar": [{"hepsi": [{"alan": "kpss", "degerler": list(post["kpss_types"]), "en_az": post.get("min_score"), "ek": ""}]}]}

    def dated(self, sartlar: list) -> list:
        """"KPSS puanı son başvuru günü geçerli olmalı", yılı yazılmamış: o gün geçerli sınavların yılı ölçüye yazılır (valid_years). Yoksa
        telefon süresi dolmuş 2022 puanına da geçerli 2025 puanına da aynı "geçerliliğini kontrol edin"i der (2026-12-25)."""
        years = valid_years(self.last) if self.last and any(KPSS_GECERLI.search(kalip.lower(s["metin"])) for s in sartlar) else ""
        bare = [m for s in sartlar for y in s["yollar"] for m in y["hepsi"] if m["alan"] == "kpss" and m.get("degerler")]
        if not years or not bare or any(m.get("ek") for m in bare):
            return sartlar
        def put(s):
            if s["sinif"] == "kontrol" and s["baslik"] == "kpss" and KPSS_GECERLI.search(kalip.lower(s["metin"])):
                return {**s, "sinif": "bilgi"}
            return {**s, "yollar": [{**y, "hepsi": [{**m, "ek": years} if m["alan"] == "kpss" and m.get("degerler") else m for m in y["hepsi"]]} for y in s["yollar"]]}
        return [put(s) for s in sartlar]

    @staticmethod
    def own_law(rules: list, post: dict) -> list:
        """Milli Savunma Üniversitesi kendi yönetmeliğine bağlıdır (Resmî Gazete 20.12.2017, md. 11 ve 12): öğretim görevlisinden tezli
        yüksek lisans, araştırma görevlisinden lisansüstü öğrenciliği istemez. Telefon, satırın kendi derece şartı yoksa YÖK yönetmeliğini
        ekler ve "Urdu Dili ve Edebiyatı lisans mezunu olmak" isteyen kadroda lisans mezununu elerdi (2026-12-25, efc05ca3). İlanın kendi
        cümlesine, söylediği derece ölçü olarak yazılır."""
        if not post.get("kendi_yonetmeligi"):
            return rules
        def asks(r, what):
            return r["sinif"] == "karsilastir" and not any(m["alan"] == "ales" for w in r["yollar"] for m in w) and any(m["alan"] == what for w in r["yollar"] for m in w)
        if post.get("unvan") == "OGRETIM_GOREVLISI" and post.get("derece") == "LISANS" and not any(asks(r, "akademik_derece") for r in rules):
            one = {"alan": "akademik_derece", "degerler": ["LISANS", "TEZSIZ_YUKSEK_LISANS"]}
            k = next((k for k, r in enumerate(rules) if r["baslik"] == "ogrenim" and asks(r, "egitim")), None)
            return rules if k is None else [{**r, "yollar": [w + [one] for w in r["yollar"]]} if n == k else r for n, r in enumerate(rules)]
        if post.get("unvan") == "ARASTIRMA_GOREVLISI" and not any(asks(r, "akademik_ogrenci") for r in rules):
            k = next((k for k, r in enumerate(rules) if asks(r, "akademik_derece")), None)
            return rules if k is None else [{**r, "yollar": r["yollar"] + [r["yollar"][0] + [{"alan": "akademik_ogrenci", "degerler": ["DOKTORA"]}]]} if n == k else r for n, r in enumerate(rules)]
        return rules

    @staticmethod
    def by_law(m: dict, rank: str) -> bool:
        """Ölçü, öğretim üyesi kadrosunun kanundaki derecesi mi."""
        degrees = DOKTORALAR | (DOCENTLER if rank in ("PROFESOR", "DOCENT") else set())
        return rank in FACULTY and m["alan"] == "akademik_derece" and set(m["degerler"]) <= DOKTORALAR | DOCENTLER and bool(set(m["degerler"]) & degrees)

    @staticmethod
    def bare_field(rules: list, post: dict) -> bool:
        """Öğretim üyesi satırının alanı telefonun kendi satırına olduğu gibi bırakılabilir mi: adların hepsi ilk okumanınkiler, başka alan ya
        da lisans bölümü sorulmuyor."""
        def of(r, what):
            return [m for w in r.get("yollar") or [] for m in w if m["alan"] == what] if r["sinif"] == "karsilastir" else []
        asking = [r for r in rules if of(r, "akademik_alan")]
        names = [n for r in asking for m in of(r, "akademik_alan") for n in m["degerler"]]
        return post.get("unvan") in FACULTY and bool(names) and not any("/" in n or not read_whole(n) for n in names) and {phone_name(n) for n in names} == {phone_name(f) for f in post["alanlar"]} and \
            not any(m.get("bolum") for r in rules for m in of(r, "egitim")) and \
            all(m["alan"] == "akademik_alan" or Compiler.by_law(m, post["unvan"]) for r in asking for w in r["yollar"] for m in w) and \
            len({frozenset(phone_name(n) for m in of(r, "akademik_alan") for n in m["degerler"]) for r in asking}) == 1

    @staticmethod
    def faculty(rules: list, post: dict) -> list:
        """Öğretim üyesi kadrosunun derecesi ve alanı (2026-12-26, bugünün ilanı a155121d ve 5b55f376).

        Derece: kanunun derecesini telefon her öğretim üyesi kadrosunda kendi satırında sorar, doçent olmayanı orada eler. Kural da
        sorunca akademik derecesini yazmamış, genel profilinde "Doktora" yazan aday profesör ve doçent kadrosunda "Uygun Değil"
        görüyordu, yüksek lisans mezunu ise "Kısmen". Kural yalnız düzeyi karşılaştırır: doktoranın altındaki öğrenim elenir, boş
        derece "ekleyin" diye sorulur.

        Alan: telefon kuraldaki alanı genel profilin lisans bölümüyle birlikte arar; lisansı Fizik, doktorası Elektronik olan aday
        "Fizik alanında doktora" isteyen kadroda "Tam Uygun" çıkıyordu. Satırın tek sorduğu alan, ilk okumanın da aynı adla yazdığı
        alansa karşılaştırma telefonun kendi alan satırınındır: orada yalnız akademik profildeki alanlar sayılır. İlanın cümlesi
        "İlandaki Açıklama ve Ek Koşullar"da durur. Lisans bölümü de isteyen satır ve adı başka yazılmış alan kuralda kalır."""
        rank = post.get("unvan")
        if rank not in FACULTY:
            return rules
        def of(r, what):
            return [m for w in r.get("yollar") or [] for m in w if m["alan"] == what] if r["sinif"] == "karsilastir" else []
        def law(m):
            return Compiler.by_law(m, rank)
        doctor = {"alan": "egitim", "degerler": ["DOKTORA"], "her": True}
        # Derecesi hiç bilinmeyene "akademik derecenizi ekleyin" der, doktoranın altındakini "doctor" eler. Tek başına "doctor", telefonda alan şartı görünürdü.
        held = [doctor, {"alan": "akademik_derece", "degerler": ["LISANS", "TEZSIZ_YUKSEK_LISANS"]}]
        words = kalip.lower(" ".join([str(post.get("fakulte") or ""), str(post.get("birim") or "")]))
        def own(r):     # "Doktora, tıpta uzmanlık ya da sanatta yeterlik" kanunun her kadroya yazılan sözüdür; doktorayı saymayan ya da alanı da yazan cümle o kadronundur
            t = kalip.lower(r["metin"])
            wrote = UZMAN_SOZU.search(t) or any(set(m["degerler"]) & {"SANATTA_YETERLIK", *UZMANLIK} for m in of(r, "akademik_derece"))
            return wrote and ("doktora" not in t or of(r, "akademik_alan"))
        expert = UZMAN_BIRIM.search(words) or any(map(own, rules))
        if expert:      # genel profilinde "Yüksek lisans" yazan elenmez, derecesi sorulur
            doctor = {"alan": "akademik_derece", "degerler": ["DOKTORA"]}
            held = [{"alan": "egitim", "degerler": ["LISANS"], "her": True}, doctor]
        plain = Compiler.bare_field(rules, post)
        out, sure = [], False
        for r in rules:
            ms = {m["alan"] for w in r.get("yollar") or [] for m in w} if r["sinif"] == "karsilastir" else set()
            if plain and "akademik_alan" in ms:
                out.append({"baslik": "akademik", "metin": r["metin"], "sinif": "kontrol"})
            elif ms and ms <= {"akademik_derece", "akademik_alan"} and any(law(m) for w in r["yollar"] for m in w):
                ways = [[m for m in w if not law(m)] + ([doctor] if len(w) > 1 else held) if any(map(law, w)) else w for w in r["yollar"]]
                ways = [w for k, w in enumerate(ways) if w not in ways[:k]]
                out.append({**r, "yollar": ways, **({"baslik": "akademik"} if ms == {"akademik_derece"} else {})})
                sure = sure or all(w == held or doctor in w and not expert for w in ways)
            else:
                out.append(r)
        if not sure:
            out.append({"baslik": "akademik", "metin": KANUN_DERECE[rank], "sinif": "karsilastir", "yollar": [held]})
        # "En az lisans mezunu olmak; bölüm sınırı yok": doktora isteyen kadroda kimseyi ayırmaz, ama telefonda "Alan: Uygun" görünür ve ilanı
        # her doktora "alanınız" diye gösterir.
        def below(r):
            return r["sinif"] == "karsilastir" and r["yollar"] and all(len(w) == 1 and w[0]["alan"] == "egitim" and not w[0].get("bolum") and not w[0].get("haric") and
                                                                         "DOKTORA" not in w[0]["degerler"] for w in r["yollar"])
        return [{"baslik": r["baslik"], "metin": r["metin"], "sinif": "bilgi"} if below(r) else r for r in out]

    @staticmethod
    def four_faculties(r: dict) -> dict:
        """"Siyasal Bilgiler, İktisat, İşletme, İktisadi ve İdari Bilimler fakültelerinden mezun olmak" (yanında Hukuk olabilir): bu
        fakültelerde okunmayan bölüm elenir, üniversitesine göre değişen bölümün mezunu diplomasındaki fakülteye baksın diye uyarılır
        (fakulte.py). Son yolun ikinci ölçüsü yalnız o cümleyi yazdırır. İnsan ve Toplum Bilimleri gibi başka bir fakülteyi de sayan
        ilanda (Nükleer Düzenleme Kurumu) öteki bölümlere eskisi gibi bakılır; yalnız fakültesi değişen bölüm kesin uygun sayılmaz."""
        m = r["yollar"][0][0] if r["sinif"] == "karsilastir" and [len(w) for w in r["yollar"]] == [1] else {}
        names = m.get("bolum") or []
        def plain(n):
            return kalip.lower(n).replace("î", "i").strip()
        four = {plain(n): n for n in names if plain(n) in DORT_FAKULTE}
        rest = [n for n in names if n not in four.values() and plain(n) not in AYNI_FAKULTE]
        if m.get("alan") != "egitim" or m.get("ek") or len(four) < 2 or IIBF not in four:
            return r
        def of(bolum):
            return {"alan": "egitim", "degerler": m["degerler"], "bolum": bolum}
        changing = [of(fakulte.DEGISEN), of(["İşletme Fakültesi"])]
        named = [n for n in rest if not BASKA_FAKULTE.search(kalip.lower(n))]
        if m.get("haric") or named != rest:
            sure = of(named + fakulte.KESIN + fakulte.AYRI)
            return {**r, "yollar": [[sure], [{**m, "haric": [*(m.get("haric") or []), *fakulte.DEGISEN]}], changing]}
        return {**r, "yollar": [[m, of(rest + fakulte.KESIN)], [of(fakulte.AYRI)], changing]}

    @staticmethod
    def usual_service(s: dict) -> dict:
        """Ertelenmiş askerliği kabul eden şart olağan şarttır: profilinde "Yapmadım" yazan erkek de, askerlik çağına gelmemiş olan
        da başvurabilir (kullanıcı, 2026-12-25: "18 yaşında, tecili yok, mecbur yapmadım işaretliyor"). Süreli erteleme isteyen
        şart ("en az 2 yıl tecilli") olduğu gibi kalır; "yapmış ya da muaf" isteyen şarta dokunulmaz."""
        if s["sinif"] != "karsilastir" or kalip.ASKER_TERM.search(kalip.lower(s["metin"])):
            return s
        def wide(m):
            if m["alan"] != "askerlik" or "TECILLI" not in m["degerler"]:
                return m
            return {**m, "degerler": m["degerler"] + [x for x in ("YAPMADI", "CAGI_GELMEMIS") if x not in m["degerler"]]}
        return {**s, "yollar": [{**y, "hepsi": [wide(m) for m in y["hepsi"]]} for y in s["yollar"]]}

    @staticmethod
    def serving(sartlar: list) -> list:
        """"Askerlik görevini yapıyor olmak, terhis olmak ya da muaf tutulmak" (uzman erbaş, b70d1333): profilde "yapıyorum" seçeneği
        yok, o aday "Yapmadım" yazar ve elenirdi. Ona ilanın bu adaydan istediği belge sorulur; belge yazmıyorsa "durumunuzu kontrol
        edin" denir. Askerliği ertelenmiş olan yine elenir."""
        out = list(sartlar)
        for s in sartlar:
            done = [y for y in s["yollar"] if any(m["alan"] == "askerlik" and "YAPTI" in m["degerler"] and set(m["degerler"]) <= {"YAPTI", "MUAF"} for m in y["hepsi"])]
            if s["sinif"] != "karsilastir" or not done or not SERVING.search(kalip.lower(s["metin"])):
                continue
            paper = next((x for x in out if x["sinif"] != "karsilastir" and SERVES.search(kalip.lower(x["metin"]))), None)
            def way(y, states, more):
                return {**y, "hepsi": [{**m, "degerler": list(states)} if m["alan"] == "askerlik" else m for m in y["hepsi"]] + more}
            if paper:
                doc = {**done[0]["hepsi"][0], "alan": "belge", "degerler": ["Birlik komutanlığından nitelik belgesi"], "ek": ""}
                new = {**s, "metin": s["metin"].strip() + " " + paper["metin"].strip(), "yollar": s["yollar"] + [way(y, ["YAPMADI"], [doc]) for y in done]}
                out.remove(paper)
            else:
                check = {**next(m for m in done[0]["hepsi"] if m["alan"] == "askerlik"), "degerler": ["YAPTI", "MUAF", "TECILLI"]}
                new = {**s, "yollar": s["yollar"] + [way(y, ["YAPMADI"], [check]) for y in done]}
            out[out.index(s)] = new
        return out

    @staticmethod
    def age_first(ways: list) -> list:
        """Askerliğe göre ayrı yaş sınırı ("yapmış olanlar 25 yaşını bitirmemiş, yapmamış olanlar 20-25 yaşında", c3496c4a): hiçbir yol
        tutmayınca telefon ilk yolun ilk tutmayan ölçüsünü anlatır (MacRules.rule). 18 yaşındaki "Yapmadım" adaya neden olarak askerlik
        değil yaş yazılsın diye yaş öne, askerliğini yapmamış olanın yolu başa gelir. Karar değişmez."""
        service = [next((m for m in w if m["alan"] == "askerlik"), None) for w in ways]
        if len(ways) < 2 or not all(service) or not all(any(m["alan"] in ("yas", "dogum") for m in w) for w in ways):
            return ways
        order = sorted(range(len(ways)), key=lambda k: "YAPMADI" not in service[k]["degerler"])
        return [sorted(ways[k], key=lambda m: m["alan"] == "askerlik") for k in order]

    @staticmethod
    def everybody(ways: list) -> bool:
        """Bir yolu her askerlik durumunu kabul ediyor: şart kimseyi elemez. Bilgi olarak yazılır, yoksa telefon askerliğini
        (ya da cinsiyetini) yazmamış adaya boşuna "profilde yok" der ve kadroyu "Kısmen"e indirirdi."""
        return any(len(w) == 1 and w[0]["alan"] == "askerlik" and set(w[0]["degerler"]) == CLOSED["askerlik"] for w in ways)

    @staticmethod
    def closed(post: dict, sartlar: list) -> bool:
        """Yalnız P94 / P93 isteyen lise / ön lisans kadrosu üst mezuna kapalıdır (kullanıcı, 2026-12-25: ön lisans mezunu P94 ile,
        lisans mezunu P93 / P94 ile atanamaz). Kadronun ya da kuralın kendi sözü "en az lise" ya da "üst öğrenimi bitirenler de
        başvurabilir" diyorsa kapalı değildir."""
        said = [t for s in sartlar for t in (s["metin"], s.get("kaynak")) if t]
        return kalip.closed_to_higher({**post, "other_conditions": [c for c in post.get("other_conditions") or [] if isinstance(c, str)] + said})

    def row(self, ids: list, post: dict) -> list:
        """Bir kadronun şart sıraları."""
        academic = "alanlar" in post
        if academic:
            post = {**post, "dallar": branches([self.clean[i]["metin"] for i in ids], post["alanlar"]),
                    "adlar": {field_key(n) for i in ids for y in self.clean[i].get("yollar") or [] for m in y["hepsi"]
                              if m["alan"] in ("akademik_alan", "bolum") for n in m.get("degerler") or []}}
        sartlar = [self.specialist(self.usual_service(self.with_equivalents(self.religious(self.scored(self.clean[i], post)))), post) for i in ids if not self.not_said(self.clean[i], post)]
        self.shut = self.closed(post, sartlar)
        sartlar = self.folded(self.dated(self.serving(sartlar)), academic)
        self.fields = None
        if academic:
            ask, rest = self.fields_asked(sartlar, post), self.no_physician(sartlar)
            if not ask.get("tek") and rest != sartlar and self.fields_asked(rest, post).get("tek"):
                ask, sartlar = self.fields_asked(rest, post), rest
            post = {**post, "soru": ask}
        pure = [s for s in sartlar if s["sinif"] == "karsilastir" and all(m["alan"] in EGITIM for y in s["yollar"] for m in y["hepsi"])]
        said = {x for s in pure for y in s["yollar"] for m in y["hepsi"] if m["alan"] == "ogrenim" for x in m["degerler"]}
        default = [x for x in LEVELS if x in (said or set(post.get("education") or []))]
        if any(m["alan"] == "bolum" and m.get("ek") not in ("her", "haric") for s in pure for y in s["yollar"] for m in y["hepsi"]):
            post = {**post, "bolum_soruldu": True}
        out = []
        for s in sartlar:
            if s in pure:
                continue
            if s["sinif"] != "karsilastir":
                out.append(self.academic_question(s, post) if academic else {"baslik": s["baslik"], "metin": s["metin"], "sinif": s["sinif"]})
                continue
            try:
                ways = self.ways(s, post, default)
            except ValueError as e:
                out.append(self.check(s, str(e)))
                continue
            if self.everybody(ways):
                out.append({"baslik": s["baslik"], "metin": s["metin"], "sinif": "bilgi"})
                continue
            if ways and all(any(m["alan"] == "ogretim_elemani" for m in w) for w in ways):
                # Profil öğretim elemanlığını yalnızca ALES muafiyeti için sorar: tek başına şartsa işaretlemeyen kesin elenmez.
                out.append(self.check(s, "öğretim elemanlığı tek başına şart"))
                continue
            out.append({"baslik": s["baslik"], "metin": s["metin"], "sinif": "karsilastir", "yollar": self.age_first(ways)} if ways else self.check(s, "yollar birbirini tutmuyor"))
        if pure:
            # Öğrenim şartları birlikte sağlanır: yollarının çarpımı tek şart olur (düzey bir cümlede, bölüm başka cümlede yazılır).
            # Üst öğrenimin bölümü ayrıca soruluyorsa lise şartı yalnız lisenindir ("lisenin X alanı", "ön lisansın Y bölümü" ayrı cümlelerde).
            own = (lambda ms: ms) if post.get("bolum_soruldu") else self.lise_diploma
            combos = [([], frozenset())]
            for n, s in enumerate(pure):
                combos = [(c + own(y["hepsi"]), used | {(n, k)}) for c, used in combos for k, y in enumerate(s["yollar"])][:MAX_WAYS * 4 + 1]
            one = dict(pure[0], metin=" ".join(dict.fromkeys(s["metin"].strip() for s in pure)))
            try:
                if len(combos) > MAX_WAYS * 4:
                    raise ValueError("çok fazla yol")
                ways, more, open_ways = [], [], {(n, k) for n, s in enumerate(pure) for k in range(len(s["yollar"]))}
                for c, used in combos:
                    found = self.education(c, post, default)
                    if found:
                        open_ways -= used
                    for w, *close in map(self.paths, found):
                        ways += [w] if w not in ways else []
                        more += [x for x in close if x not in more]
                # Hiçbir birleşimde kalmayan yol, o yoldan giren adayı kapı dışında bırakırdı.
                if not ways or open_ways or len(ways) > MAX_WAYS:
                    raise ValueError("çok fazla yol" if len(ways) > MAX_WAYS else "öğrenim yolları birbirini tutmuyor")
                ways += more[:MAX_WAYS - len(ways)]
                out.append({"baslik": "ogrenim", "metin": one["metin"], "sinif": "karsilastir", "yollar": ways})
            except ValueError as e:
                out.append(self.check(one, str(e)))
        if not academic:
            return sorted({self.add(self.four_faculties(r)) for r in self.one_question(out, academic)})
        out = self.one_diploma(self.own_law(self.unit_field(self.law_years(out, post), post), post), post)
        if not self.fields and not any(m["alan"] == "akademik_alan" or m.get("bolum") for r in out if r["sinif"] == "karsilastir" for w in r["yollar"] for m in w):
            # Hiçbir yerde alan yazmıyor: telefon alanı birimin adıyla karşılaştırır, o adın öteki yazılışlarını da görsün (0705ccb0, Çocuk Ruh Sağlığı).
            names = list(dict.fromkeys(x for n in self.unit_names(post) for x in writings(n)))
            self.fields = [" / ".join(names)] if len(names) > 1 else None
        return sorted({self.add(r) for r in self.faculty(self.one_question(out, academic), post)})


def last_day(rec: dict):
    """İlanın son başvuru günü; yazmıyorsa None. Portal yılı yazmaz: okunduğu güne en yakın yıl (okuyucu.round_days)."""
    try:
        days = okuyucu.round_days(rec.get("range") or "", dt.date.fromisoformat((rec.get("okuyucu_read_at") or rec.get("read_at") or "")[:10]))
    except (TypeError, ValueError):
        return None
    return days[1] if days else None


def valid_years(day: dt.date) -> str:
    """O gün geçerli KPSS'lerin yılları. Sonuç iki yıl geçerlidir; sınavlar yazın ve eylülde yapılır, sonuçlar kasıma kadar açıklanır. Son
    gün bu aylardaysa iki yıl öncesinin süresi dolmuş mu bilinmez: boş."""
    if 8 <= day.month <= 11:
        return ""
    y = day.year if day.month == 12 else day.year - 1
    return f"{y - 1},{y}"


def fingerprint(rec: dict) -> str:
    """Kuralların bağlandığı kadro listesi. Okuma yenilenip sıra ya da kadro değişirse eski kurallar başka kadroya düşerdi."""
    return hashlib.sha256(posts_text(rec).encode()).hexdigest()[:16]


FIRST = [   # ilk okumanın alanı, kuralda karşılığı olması gereken ölçüler ve başlık
    ("öğrenim", lambda p: p.get("education"), {"ogrenim", "lise_turu", "lise_alani"}, "ogrenim"),
    ("KPSS", lambda p: p.get("kpss_types") or p.get("min_score"), {"kpss"}, "kpss"),
    ("yaş", lambda p: p.get("age_years"), {"yas", "dogum"}, "yas"),
    ("cinsiyet", lambda p: p.get("gender"), {"cinsiyet"}, "cinsiyet"),
    ("ehliyet", lambda p: p.get("license_classes"), {"ehliyet"}, "ehliyet"),
    ("deneyim", lambda p: p.get("experience"), {"deneyim", "ogretim_elemani"}, "deneyim"),
]


# İlk okuma KPSS'nin istendiğini yazmış, türünü yazmamış olabilir ("KPSS sonuç belgesi (30.10.2026 açıklama tarihli)", TCDD Taşımacılık, 2026-12-31).
# Lise ve ön lisans kadrosunda tür düzeyden bellidir (P94, P93): kuralın söylemesi ayrılık değildir. Lisansta onlarca tür var, orada ayrılıktır.
NO_KPSS = re.compile(r"aranm|istenme|gerekme|gerek\s+yok|şart[ıi]?\s+(?:yok|değil)|şarts[ıi]z|muaf|olmayan|bulunmayan")
LEVEL_TYPE = {"P94": "ORTAOGRETIM", "P93": "ONLISANS"}
SEXES = {"kadın": "KADIN", "bayan": "KADIN", "erkek": "ERKEK", "bay": "ERKEK"}


def level_types(p: dict, ruled: set, texts: list) -> bool:
    """Kuralın KPSS türleri kadronun kendi düzeylerinin tek türü ve ilk okumanın bir cümlesi KPSS istiyor mu."""
    return all(LEVEL_TYPE.get(t) in (p.get("education") or []) for t in ruled) and any(
        "kpss" in x and not NO_KPSS.search(x) for x in (kalip.lower(s) for s in texts if isinstance(s, str)))


def titled_sexes(title) -> set:
    """Unvanın ayraç içinde söylediği cinsiyet: "CANLI MODEL (KADIN)", "DESTEK PERSONELİ (TEMİZLİK/ERKEK)". "(KADIN DOĞUM)" değildir."""
    return {SEXES[w] for box in re.findall(r"\(([^()]*)\)", kalip.lower(title or "")) for w in map(str.strip, re.split(r"[/,;-]", box)) if w in SEXES}


def differences(p: dict, sartlar: list, kpss_free: bool = False, texts: list = ()) -> list:
    """İki bağımsız okumanın bir kadroda ayrıldığı yerler (yalnız sınava dönük kadrolar). Boş değilse kadro kuralsız kalır:
    yanlış olanın hangisi olduğu ilana bakılmadan bilinemez, telefon bugünkü yolundan okur ve ayrılık rapora yazılır.
    kpss_free: ilan KPSS puanı olmayanı da alıyor (kpss_optional); ilk okumanın yazdığı tür şart değildir.
    texts: ilk okumanın bu kadroyu bağlayan cümleleri (level_types)."""
    out = []
    ms = [m for s in sartlar for y in s["yollar"] for m in y["hepsi"]]
    for name, first, fields, head in FIRST:
        here = any(m["alan"] in fields for m in ms) or any(s["baslik"] == head and s["sinif"] == "kontrol" for s in sartlar) or head == "kpss" and kpss_free
        if first(p) and not here:
            out.append(f"{name}: ilk okumada var, kuralda yok")
    if not any(m["alan"] in FIRST[0][2] for m in ms):
        out.append("öğrenim kuralı yok")
    if len(ROW.findall(" ".join(p.get("other_conditions") or []).replace(": ", ":"))) >= 5 and not any(m["alan"] == "kilo_tablosu" for m in ms):
        out.append("boy-kilo tablosu: ilk okumada satır satır var, kuralda yok")
    types = {t for t in p.get("kpss_types") or []} | {t for d in p.get("department_kpss") or [] if isinstance(d, dict) for t in d.get("kpss_types") or []}
    ruled = {t for m in ms if m["alan"] == "kpss" for t in m["degerler"]}
    if ruled and types and ruled != types:
        out.append(f"KPSS türü: {sorted(types)} / {sorted(ruled)}")
    if ruled and not types and not p.get("min_score") and not level_types(p, ruled, texts):
        out.append(f"KPSS: kuralda var, ilk okumada yok {sorted(ruled)}")
    lows = {m["en_az"] for m in ms if m["alan"] == "kpss" and m["en_az"] is not None}
    if lows and len(lows) == 1 and lows != {p.get("min_score")} or p.get("min_score") and ruled and not lows:
        out.append(f"KPSS taban: {p.get('min_score')} / {sorted(lows)}")
    sexes = {v for m in ms if m["alan"] == "cinsiyet" for v in m["degerler"]}
    if p.get("gender") and sexes and p["gender"] not in sexes or not p.get("gender") and len(sexes) == 1 and sexes != titled_sexes(p.get("title")) and all(len(s["yollar"]) == 1 for s in sartlar if any(m["alan"] == "cinsiyet" for y in s["yollar"] for m in y["hepsi"])):
        out.append(f"cinsiyet: {p.get('gender')} / {sorted(sexes)}")
    # Aynı şart iki okumada başka sayıyla: hangisinin doğru olduğu ilana bakılmadan bilinemez (2026-12-22 bağımsız inceleme:
    # ilk okuma 40 yaş, kural 35 derken fark yazılmıyordu; 37 yaşındaki aday "Uygun Değil"e dönüyordu).
    tops = {m["en_cok"] for m in ms if m["alan"] == "yas" and m.get("en_cok") is not None}
    # "31 yaşından gün almamış" → ilk okuma bazen 31 yerine 30 yazar (TCDD İŞKUR ilanı, 2026-12-23): kendi cümlesi aynı sayıyı
    # söylüyorsa fark yoktur.
    said = {float(x) for x in re.findall(r"(?<!\d)(\d\d)\s*(?:\([^)]*\)\s*)?yaş", p.get("age_rule") or "")}
    if p.get("age_years") and tops and p["age_years"] not in tops and not tops <= said:
        out.append(f"yaş: {p['age_years']} / {sorted(tops)}")
    lic = {x.strip().upper() for m in ms if m["alan"] == "ehliyet" for x in m["degerler"]}
    first_lic = {str(x).strip().upper() for x in p.get("license_classes") or []}
    if lic and first_lic and not lic & first_lic:
        out.append(f"ehliyet: {sorted(first_lic)} / {sorted(lic)}")
    spans = {m["en_az"] for m in ms if m["alan"] == "deneyim" and m.get("en_az") is not None}
    first_days = (p.get("experience") or {}).get("min_days")
    if first_days and spans and first_days not in spans:
        out.append(f"deneyim günü: {first_days} / {sorted(spans)}")
    return out


# Öğrenimi hiç yazmayan kadro (Telkari Ustası, a6777a43) ilkokul mezununa da açıktır. Kural dilinde "ilköğretim"in altı yok; telefon bunu
# kadronun "okul" sözünden okur (AiReading.minSchool), söz yoksa "ilköğretim istiyor, ilkokul yetiyor mu bakın" der.
NO_SCHOOL = re.compile(r"öğrenim\s+şartı\s+(?:yazm[ıi]yor|aranm|yok)")
# "En az ilköğretim mezunu olmak" (Sözleşmeli Er, Uzman Erbaş): okulun adı yazılmayınca kadro satırı "Lise" diyordu (2026-12-26).
LOW_SCHOOL = re.compile(r"en\s+az\s+(ilkokul|ilköğretim|ortaokul)")
SCHOOLS = {"ilkokul": "ILKOKUL", "ilköğretim": "ILKOGRETIM", "ortaokul": "ORTAOKUL"}


def compiled(rec: dict, clean: dict, d=None, table: dict = None) -> tuple:
    """(okumanın kurallı kopyası, uyarılar). Şartı yazılmayan kadro kuralsız kalır: telefon onu bugünkü yolundan okur."""
    rec = json.loads(json.dumps(rec))
    c = Compiler(clean, d, table)
    c.last = last_day(rec)
    ak = (rec.get("akademik") or {}).get("rows") or []
    general = rec["result"].get("general_conditions") or []
    own = "savunma" in kalip.lower(rec.get("institution") or "")      # Milli Savunma Üniversitesi (own_law)
    for i, p in enumerate(ak or rec["result"]["positions"]):
        p.pop("kural", None)
        p.pop("okul", None)
        ids = clean["kadrolar"].get(i) or []
        if not ids:
            continue
        free = not ak and kpss_optional(general + (p.get("other_conditions") or []) + [clean.get("notlar")])
        apart = [] if ak else differences(p, [c.clean[k] for k in ids], free, general + (p.get("other_conditions") or []))
        if apart:
            c.warn.append(f"kadro {i} kuralsız kaldı ({p.get('title')}): {'; '.join(apart)}")
            continue
        if "fields_ilan" in p:
            p["fields"] = p.pop("fields_ilan")
        # Akademik kadroda düzeyi yazılmayan bölüm ("Tıp, Diş Hekimliği … mezunu") lisans programıdır.
        p["kural"] = c.row(ids, {"education": ["LISANS"], "alanlar": [f for f in p.get("fields") or [] if isinstance(f, str) and f.strip()],
                                 "meslek": p.get("vocational"), "derece": p.get("degree"), "unvan": p.get("rank"),
                                 "birim": p.get("division") or p.get("department"), "fakulte": p.get("faculty"),
                                 "yabanci": bool(p.get("foreign_language_post")) and not own, "kendi_yonetmeligi": own} if ak else p)
        if c.fields:
            p["fields_ilan"], p["fields"] = p.get("fields") or [], c.fields     # stripped geri koyar
        # Telefon akademik kadronun numarası diye satırın sırasını gösterir ("Kod: 1"); ilanın kendi numarası başkaysa (2026-23) ayrıca yazılır.
        no = str(p.get("no") or "").strip() if ak else ""
        if no and no != str(i + 1):
            p["kural"] = [c.add({"baslik": "akademik", "metin": f"Resmî ilandaki kadro numarası: {no}", "sinif": "kontrol"}), *p["kural"]]
        school = [s for s in (c.clean[k] for k in ids) if s["baslik"] == "ogrenim" and s["sinif"] == "karsilastir"] if not ak else []
        low = [LOW_SCHOOL.search(kalip.lower(s["metin"])) for s in school if any(m["alan"] == "ogrenim" and "ILKOGRETIM" in m["degerler"] for y in s["yollar"] for m in y["hepsi"])]
        if any(NO_SCHOOL.search(kalip.lower(s["metin"])) for s in school):
            p["okul"] = "YOK"
        elif len(low) == 1 and low[0]:
            p["okul"] = SCHOOLS[low[0][1]]
        if free and not any(s["baslik"] == "kpss" for s in (c.clean[k] for k in ids)):
            p["kural"] = sorted({*p["kural"], c.add({"baslik": "kpss", "metin": KPSS_SARTSIZ, "sinif": "bilgi"})})
    (rec["akademik"] if ak else rec["result"])["kurallar"] = {"surum": SURUM, "sartlar": c.rules}
    return rec, c.warn


# ---------------------------------------------------------------- tanık
#
# Kuralları okumayan telefonlar (güncellenmemiş sürümler, elle yazılmış ilanlar) şartı hâlâ cümleden okur; kalip.py'nin 11, 12 ve
# 13. kuralları cümleyi onların kalıbına getirir. Bir kalıp, daha görülmemiş bir yazımı yanlış anlayabilir ("en az altı ay ertelemiş
# olmak"). O üç kural bu yüzden yalnızca ikinci, bağımsız okuma da aynı şeyi söylüyorsa çalışır; tanık yoksa okuma olduğu gibi kalır.

# Elle yazılmış okumaların ikinci okuması yoktur. Bunların askerlik ve öğrenim sözleri ilanlarından tek tek okundu (2026-12-25): askerlik
# şartı olağan, yalnız P94 / P93 isteyen kadrolarda "en az" ya da "üst öğrenimi bitirenler" sözü yok. Yeni elle yazılan ilan, aynı şekilde
# okunduktan sonra eklenir.
ELLE = {"408e8ca32bd9aba06d47",     # Devlet Arşivleri
        "cccadd8389388fb80c3b",     # Trabzon Üniversitesi
        "85bf9ac883451ee2b8c2",     # Kadıköy Belediyesi
        "954c84fdc20880b3dfb7",     # Sağlık Bakanlığı
        "f4206706cebd619f6714",     # Gelir İdaresi
        "dd006a9faf5ff611accd",     # Türkiye Uluslararası İslam, Bilim ve Teknoloji Üniversitesi
        "f197d319c79759858071"}     # TCDD


class ByHand:
    """Elle yazılmış ve sözleri okunmuş ilanın tanığı."""

    def usual_service(self, asked: bool) -> bool:
        return True

    def closed(self, i: int, p: dict) -> bool:
        return kalip.closed_to_higher(p)

    def born(self, i: int) -> set:
        return set()


class Witness:
    """İkinci okumanın (check'in temiz sonucu) kalıp kurallarına söylediği. posts: okumanın kadroları; ilk okumayla ayrıldığı için
    kuralsız kalan kadroda ikinci okuma tanık sayılmaz."""

    def __init__(self, clean: dict, posts: list):
        self.sartlar = {s["id"]: s for s in clean["sartlar"]}
        self.rows = {i: clean["kadrolar"].get(i) for i, p in enumerate(posts) if p.get("kural") or p.get("kural_denendi")}

    def of(self, i: int) -> list:
        return [self.sartlar[k] for k in self.rows.get(i) or [] if k in self.sartlar]

    def usual_service(self, asked: bool) -> bool:
        """İlanın hiçbir askerlik şartı, askerliğini ertelemiş olanı dışarıda bırakmıyor; süre istemiyor, "kontrol" de değil. asked:
        ilk okuma askerlik şartını adıyla yazıyor; o zaman bu okuma da ertelenmiş askerliği kabul eden bir şart yazmış olmalı."""
        seen = False
        for s in self.sartlar.values():
            ms = [m for y in s["yollar"] for m in y["hepsi"] if m["alan"] == "askerlik"]
            if not ms and s["baslik"] != "askerlik":
                continue
            if s["sinif"] == "kontrol" or any("TECILLI" not in m["degerler"] for m in ms) or \
                    kalip.ASKER_TERM.search(kalip.lower(s["metin"])) or not ms and kalip.service(s["metin"]) not in (None, "hepsi"):
                return False
            seen = seen or bool(ms)
        return seen or not asked

    def closed(self, i: int, p: dict) -> bool:
        """Kadro üst öğrenim mezununa kapalı: puan türü öyle diyor, ikinci okuma da başka bir öğrenim düzeyi ya da "en az" söylemiyor."""
        own = self.of(i)
        levels = {v for s in own for y in s["yollar"] for m in y["hepsi"] if m["alan"] == "ogrenim" for v in m["degerler"]}
        return bool(levels) and levels <= set(p.get("education") or []) and Compiler.closed(p, own)

    def born(self, i: int) -> set:
        """Kadronun "şu tarihten önce doğmuş olmak" şartının son günü ("1999-12-31")."""
        return {m["degerler"][0] for s in self.of(i) for y in s["yollar"] for m in y["hepsi"] if m["alan"] == "dogum" and m["ek"] == "ve_once"}


def witness(rec: dict, a: dict = None):
    """Okumanın tanığı. Kuralları okumaya bağlanmamış (ilk okumayla ayrılan, başka bir kadro listesi için yazılmış) yanıt tanık olmaz.
    a: yanıt; verilmezse ai/kural'daki."""
    if rec.get("korunsun"):
        return ByHand() if rec.get("id") in ELLE else None
    box = next((b for b in (rec.get("akademik") or {}, rec.get("result") or {}) if (b.get("kurallar") or {}).get("sartlar")), None)
    if not KURAL or box is None:
        return None
    if a is None:
        import kural_is  # burada: kural_is bu dosyayı içe aktarır
        a = kural_is.answer(rec.get("id"))
    if not a or not a.get("yanit") or a.get("imza") != fingerprint(rec):
        return None
    posts = box.get("rows") or box.get("positions") or []
    return Witness(check(a["yanit"], len(posts))[0], posts)
