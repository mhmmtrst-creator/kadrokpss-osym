#!/usr/bin/env python3
"""
Yeni kamu ilanlarını Claude ile okur (GitHub Actions, .github/workflows/yapay-zeka.yml).

Her çalıştırmada:
  1. Daha önce gönderilmiş toplu işlerin (batch) sonuçları toplanır ve ilan başına ai/ilan/<kimlik>.json yazılır.
  2. Portalda (kamuilan.sbb.gov.tr) henüz okunmamış ilanlar indirilip yeni bir toplu işle Claude'a gönderilir.
     Sonuçları bir sonraki çalıştırmada gelir. Toplu işlem yarı fiyatınadır, çoğu bir saatten kısa sürer.

Kimlik, uygulamanın KamuIlanClient.contentId'siyle aynıdır: sha1("kurum|başlık|tarih aralığı")'nın ilk 10 baytı.
Uygulamalar bu dosyayı indirir. Dosya yoksa ya da indirilemezse telefon ilanı kendi okuyucusuyla okur.
Uygunluk karşılaştırması telefonda yapılır: buraya hiçbir kişisel bilgi gelmez, yalnızca herkese açık ilan belgeleri okunur.

Ortam: ANTHROPIC_API_KEY (GitHub'ın gizli ayarlarında). Yoksa hiçbir şey yapmadan çıkar.
Yerel deneme: python yapay_zeka/okuyucu.py --kuru   (portalı okur, ne gönderileceğini yazar, Claude'a bir şey göndermez)
"""
import argparse
import base64
import copy
import datetime as dt
import hashlib
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
from html import unescape
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I betiğin klasörünü yola eklemez (sozluk.py)
import akademik  # noqa: E402  akademik kadro okuması (2026-12-19); akademik.AKADEMIK = False iken hiçbir şey değişmez
import kredi  # noqa: E402  Claude kredisi yenilenene kadar yetsin (2026-12-31); kredi.ON = False iken hesaba katılmaz
import sira  # noqa: E402  tıkanan toplu iş sırası (2026-12-30); sira.ON = False iken paketler eskisi gibi beklenir

try:
    from zoneinfo import ZoneInfo
    TR = ZoneInfo("Europe/Istanbul")
except Exception:  # saat dilimi verisi yoksa: Türkiye 2016'dan beri yıl boyu UTC+3
    TR = dt.timezone(dt.timedelta(hours=3), "TRT")

BASE = "https://kamuilan.sbb.gov.tr/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "ai"
RESULTS = OUT / "ilan"
STATE = OUT / "durum.json"

MODEL = "claude-sonnet-5-5"
# Okuma sıraları (2026-12-30, sira.py): ilki tıkanınca ilanlar sıradakine gider. Üçünün de fiyatı aynıdır (2 $ / 10 $, toplu işte yarısı).
QUEUES = (MODEL, "claude-sonnet-5-6", "claude-sonnet-5")
# 2 (2026-11-23): a post offered in many places is written once with "places" (İçişleri 1170: one row per place
# went past the output limit). The apps read 1 and 2.
SCHEMA_VERSION = 2
# Talimat sürümü. Büyüdüğünde bütün açık ilanlar yeni talimatla bir kez daha okunur.
# 2 (2026-11-23, kullanıcı: "ne isteniyorsa o başlık altında yazsın", "tümü için geçerli"): ek tablolardaki bölüm ve
# belge adları tek tek yazılır, "Tablo-2'ye göre" gibi gönderme yasak; diğer şartlardaki 8 madde sınırı kalktı.
# 3 (2026-11-27, kullanıcı: "Evet, ekle"): ilanın bütün kadrolar için koyduğu genel şartlar (askerlik, güvenlik
# soruşturması, öğrenci yasağı, ikamet …) general_conditions alanına yazılır. Telefon ilanı PDF'i inmeden yalnızca bu
# okumayla değerlendirdiğinde (AiReading.alone) genel şartları buradan alır; yoksa askerliğini yapmamış bir adaya önce
# %100, PDF inince %90 deniyordu. Elle yazılmış ya da yeniden okunması riskli okumalar "korunsun" ile dışarıda kalır.
READING_VERSION = 3
# Aynı gün (yeniden okuma yapılmadan, yalnız yeni ilanlar için): iki yolla başvurulan kadro iki satır yazılır, başvuru
# evrakı "Belge:" diye yazılmaz (Jandarma 9000 elle düzeltildikten sonra, kullanıcı: "böyle sorunlar yaşamayalım").
# Dolar / milyon token, toplu işlem yarı fiyat (claude-api belgesindeki tablo, 2026-11-03).
PRICE = {"in": 2.0, "out": 10.0, "cache_read": 0.10, "cache_write": 2.5}
BATCH_DISCOUNT = 0.5
MONTHLY_LIMIT_USD = 100.0      # bu ay bu kadar harcandıysa yeni ilan gönderilmez (kullanıcı 2026-11-27: "40 değil 100 dolarlık apimiz var")
MAX_PER_RUN = 60               # bir çalıştırmada gönderilecek en çok ilan
MAX_PDF_BYTES = 25_000_000     # API sınırı 32 MB (base64 ile büyür)
MAX_ATTEMPTS = 4               # indirilemeyen ya da okunamayan bir ilan en çok bu kadar denenir
# Yanıtı sınırda (max_tokens) kesilen ilan bir kez daha, kısa yanıt istenerek gönderilir (request_params, cut); ikinci
# kesilmede bırakılır ve telefon kendisi okur (2026-12-15, Neon 22; önceden tek kesilme yetiyordu).
MAX_CUTS = 2
KEEP_DAYS = 45                 # portaldan kalkmış ilanların sonuçları bu kadar gün sonra silinir
# Akademik kadrolar (öğretim üyesi, araştırma görevlisi) uygulamada ayrı okunuyor; şimdilik maliyeti yarıya indirmek için atlanır.
SKIP_ACADEMIC = True
KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")
ACADEMIC = re.compile(r"ÖĞRETİM\s+(?:ÜYESİ|ELEMANI|GÖREVLİSİ)|ARAŞTIRMA\s+GÖREVLİSİ|AKADEMİK\s+PERSONEL", re.I)

SYSTEM = """You read Turkish public-sector job announcements (kamu personel alım ilanları) from kamuilan.sbb.gov.tr and extract every post they offer, exactly as the document states it, for an app that checks whether a candidate is eligible. Candidates pay to rely on this, so completeness and accuracy matter more than anything.

Rules:
1. Read every page and every table completely. A table may continue over several pages; a header repeated on a new page is not a row.
2. Every post with its own number of posts (pozisyon / kadro sayısı) must be read; never drop one. A merged cell (for example a position title, an education level or a qualification spanning several görev yeri rows) applies to each row it spans.
2a. One entry per kind of post (same title, specialty and conditions). When that post is offered in more than one place, list every place with its own number in places (one item per row or cell, in the document's order) and leave the entry's place and count null. When it is offered in one place only, use place and count and leave places empty.
2b. Some tables put the places in rows and the posts in columns (header rows with the post groups, their specialties and a KPSS puan türü row; then one row per il / birim with a number or "-" per column and total columns). Each non-empty cell is that column's post in that row's place: read every column of every row and every page; skip the total columns.
2c. A post that can be applied to in two ways (for example with a KPSS score and the listed bölüms, or without KPSS with a document such as an ustalık, kalfalık or MYK belgesi) is written as two entries: first the KPSS route; then the same title with ", KPSS'SİZ BELGE İLE" added before its closing parenthesis (or at its end), count null (the quota is shared), kpss_types empty, min_score null, any_department true when that route asks no bölüm, and that route's documents in other_conditions.
2d. The same when a post is open to the listed bölüms OR to any graduate who holds a certificate instead ("…bölümlerinden mezun olmak veya en az lise ve dengi okul mezunu olup daktilo ya da bilgisayar sertifikasına sahip olmak"): first the bölüm route (its bölüms, without the certificate); then the same title with ", SERTİFİKA İLE" added, count null (the quota is shared), the same education levels and KPSS types, departments empty, any_department true, and the certificate as a "Belge:" line in other_conditions. Never put such a certificate on the bölüm route.
3. When the announcement has no table, take the posts from the text ("5 adet Büro Personeli", numbered groups, "A) ... için:" headings).
4. title: the position name as written (unvan / pozisyon adı), with its specialty in parentheses when the document gives one, e.g. "MÜHENDİS (MAKİNE)". place: the row's görev yeri / birim / il, or null.
5. count: the number of posts of that row as an integer; null only when the document gives none.
6. education: the levels the row accepts: ORTAOGRETIM (lise, ortaöğretim and equivalents), ONLISANS, LISANS, YUKSEK_LISANS, DOKTORA. List several when several are accepted.
7. kpss_types: KPSS score types written as P3, P93, P94, P1, P10, P48 and so on ("KPSSP3", "KPSS P3", "KPSS-P3" all mean P3). Empty when no KPSS score is asked.
8. department_kpss: when the accepted score type depends on the bölüm (for example İktisat P14-P16, İşletme P24-P26), one entry per bölüm with its own types; otherwise empty.
9. min_score: the lowest KPSS score accepted for the row, from the row or from the general conditions; else null. kpss_year: the year the KPSS score must come from.
10. departments: every bölüm / program / alan name the row accepts, one per item, copied as written. When the names stand in an annex table or list (Tablo-2, EK-1, "ekli listede yer alan programlar"), copy them from there: never write a reference such as "Tablo-2'deki programlar" instead of the names, however many there are. When a table marks with X (or ✓) which posts accept which program, give each post exactly the programs marked in its own column, from every page of the table and from every such table (lisans, ön lisans, ortaöğretim). Leave out level and length notes such as "(Lisans 4 Yıllık)" or "(Önlisans 2 Yıllık)" and write a program that is listed twice only once. any_department: true only when the row accepts any program of its level ("herhangi bir lisans programından mezun olmak"); departments is then empty.
11. gender: ERKEK or KADIN only when the row is open to one gender only; else null.
12. age_years and age_rule: the upper age limit that applies to the row and its exact wording ("30 yaşını bitirmemiş olmak", "35 yaşından gün almamış olmak"); else null.
12a. age_ref_date: the day the age limits are counted on, as YYYY-MM-DD, only when the document names that day or words it so that it fixes one calendar day: "sınavın yapıldığı yılın ocak ayının birinci günü itibarıyla" is 1 January of the exam year when the document gives the exam's date or year; "son başvuru tarihi itibarıyla" is the last application day; "sınav tarihi itibarıyla" is the exam day when the document writes it. On the result when it holds for every post, on a post when that post's own day differs; else an empty string. Never guess a year.
13. license_classes: driving licence classes asked ("B", "C", "D", "E"); when two must be held together ("D ve C birlikte") write "D+C"; list alternatives separately.
14. other_conditions: every other requirement of the row, each as one short Turkish sentence that states the requirement itself, so that the candidate never has to open the announcement: certificates, licences and documents the candidate must already hold, with their exact names, each starting with "Belge: " ("Belge: Elektrik Tesisatçılığı ustalık belgesi"), experience, military service, language, health, height and weight with their numbers. Never write a reference ("Tablo-5'e göre", "ilanda belirtilen", "ekteki listede yer alan") without its content: copy the content instead. When the row may also be applied to with a document instead of KPSS (belge ile başvuru), write that route too and name every accepted document. Application paperwork (dilekçe, özgeçmiş, fotoğraf, başvuru formu, SGK hizmet dökümü, adli sicil kaydı, diploma or kimlik fotokopisi, taahhütname) is not a condition of the post: leave it out. Never write this schema's field names (departments, other_conditions) in the text. No limit on the number of items.
14a. Every condition the announcement sets for a post belongs to that post, in a field or in other_conditions: read the annexes (EK, Tablo, liste) a post refers to and bring their content into the post. Do not shorten or summarize lists to save space; the output limit is large.
14b. experience: null unless the post asks, as a condition to apply, for a minimum time of paid work (iş deneyimi, mesleki tecrübe, "… işlerinde en az 140 gün çalışmış olmak", "en az 2 yıl sigortalı çalışmış olmak"). It is not: how long a driving licence or a certificate has been held, the hours of a course, a rule about service after the appointment, or experience that only earns a higher pay or is "tercih sebebi" without being required. The sentence itself still goes into other_conditions as before. Fields: min_days: the minimum in SGK premium days: the number as written when it is in days, 30 for each month, 360 for each year (140 gün is 140, 6 ay is 180, 1 yıl is 360, 3 yıl is 1080); when the minimum differs by route, the lowest one that lets a candidate apply. jobs: every kind of work that counts toward the minimum, one or more of temizlik, garson (garson, servis), asci (aşçı, mutfak), boya (boya, badana), insaat (duvar, sıva, kalıp, demir, inşaat işleri), fayans (fayans, seramik, mermer, karo), elektrik, tesisat (su tesisatı, doğalgaz, ısıtma, iklimlendirme), kaynak (kaynak, metal), marangoz (marangoz, doğrama, mobilya), sofor (şoför: yolcu, yük, servis), is_makinesi (iş makinesi operatörü), guvenlik (güvenlik, bekçi, koruma), bahce (bahçe, peyzaj, tarım, orman işleri), bakim (hasta, yaşlı, çocuk bakımı), buro (büro, sekreter, veri giriş), muhasebe (muhasebe, finans), satis (satış, kasa, mağaza), depo (depo, yükleme, lojistik), uretim (üretim, fabrika, makine operatörü), tekstil (tekstil, dikiş), bilisim (yazılım, ağ, sistem, bilgi işlem), saglik, egitim (eğitim, öğretmenlik), oto (oto tamir, bakım); herhangi alone when any insured work counts whatever the job; diger alone when the work asked fits none of these. A narrow trade none of these names (CNC, freze or torna tezgâhı operatörlüğü) is diger with its job_text when the announcement lists no SGK codes for it, never a broad heading such as uretim or kaynak. When the announcement names several kinds ("badana, boya ve duvar işleri"), list each that fits (boya, insaat). job_text: the work itself as the announcement words it, a short Turkish noun phrase without the words tecrübe, deneyim or çalışmak ("temizlik işleri", "şoförlük", "aşçılık", "badana, boya ve duvar işleri", "yazılım geliştirme"). sgk_codes: the SGK meslek kodları the announcement lists for this work, every one, each exactly as written ("9112.06"); empty when it lists none. sector: KAMU when only work in public institutions counts, OZEL when only private-sector work counts, HEPSI when the announcement says both count; an empty string when it does not say. proof: the documents the announcement accepts as proof of the work, as a short Turkish phrase ("SGK hizmet dökümü ve işe giriş bildirgesi"); an empty string when it names none. cutoff_ref: the day by which the time must be complete: "ilan" for the announcement's publication day ("ilanın yayımlandığı tarihten önce", "ilan tarihi itibarıyla"), "ilk" for the first application day, "son" for the last application day ("son başvuru tarihi itibarıyla"); an empty string when it does not say. cutoff: that day as YYYY-MM-DD only when the announcement writes a calendar date for it; else an empty string. instead: when the announcement accepts something else in place of the experience (a certificate, a diploma, a degree: "… en az 6 ay tecrübe veya MEB onaylı … belgesine sahip olmak"), that alternative as a short Turkish phrase; else an empty string.
15. declared_total: the total number of posts the announcement itself states ("181 sözleşmeli personel alınacaktır"); else null.
16. academic: true when the posts are academic staff (öğretim üyesi, öğretim görevlisi, araştırma görevlisi).
17. apply_start and apply_end: application dates as YYYY-MM-DD when stated; else null. When applying has stages (ön başvuru, then nihai başvuru), they are the dates of the first stage every candidate must complete; write each later stage with its dates in notes.
17a. general_conditions: every condition the announcement sets for ALL its posts in its general part ("Genel şartlar", "Başvuru şartları", the items of 657/48-A when they are written out, askerlik, güvenlik soruşturması / arşiv araştırması, the ban on being a student, residence, the KPSS year and the lowest score asked of everyone, the lower age limit …), each as one short Turkish sentence that states the requirement itself, as in other_conditions. Only what decides who may apply. Never the exam or selection procedure (the exam's date or place, how many candidates are called, the oral or written exam's pass mark, ranking and tie rules), how many places a candidate may choose, the identity documents to bring to the exam, or application paperwork; and never a condition that belongs to one post's own row. Empty when the announcement has no general part.
17b. apply_end_hour: the closing hour of the last application day as HH:MM (Türkiye time) when the document gives one ("18 Aralık 2026 saat 16.00" → "16:00"); else an empty string. Office hours that bind only those who apply in person or by post ("mesai günlerinde saat 09:00-17:00 arasında") are not the closing hour when candidates may also apply by e-mail or online without an hour: leave it empty then.
18. Never invent a value the document does not give. When the document holds no posts (a link to an outside guide, a cancellation), return no positions and say so in notes. Put any doubt, in short Turkish, in notes."""


def nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def strict_object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


# Sigortalı çalışma şartı (2026-12-11, kullanıcı: "sigortalı çalıştığı zaman dilimi … kodlar meselesi"): telefon profildeki
# çalışma geçmişinden gün sayısını hesaplar (EligibilityAnalyzer.special, WorkHistory). İş başlıkları uygulamadaki
# listeyle aynıdır (WorkJobs); yeni alanı eski uygulama sürümleri yok sayar (ignoreUnknownKeys).
JOBS = ["temizlik", "garson", "asci", "boya", "insaat", "fayans", "elektrik", "tesisat", "kaynak", "marangoz", "sofor", "is_makinesi",
        "guvenlik", "bahce", "bakim", "buro", "muhasebe", "satis", "depo", "uretim", "tekstil", "bilisim", "saglik", "egitim", "oto",
        "herhangi", "diger"]
EXPERIENCE = strict_object({
    "min_days": {"type": "integer"},
    "jobs": {"type": "array", "items": {"type": "string", "enum": JOBS}},
    "job_text": {"type": "string"},
    "sgk_codes": {"type": "array", "items": {"type": "string"}},
    # These five take "" where they have no value, and restore_nulls makes them null again before anything is written:
    # the API takes at most 16 nullable (union-typed) fields, and with these five as nullable there were 17, so every
    # reading failed from 2026-12-11 21:12 to 2026-12-14 ("Schemas contains too many parameters with union types").
    "sector": {"type": "string", "enum": ["KAMU", "OZEL", "HEPSI", ""]},
    "proof": {"type": "string"},
    "cutoff_ref": {"type": "string", "enum": ["ilan", "ilk", "son", ""]},
    "cutoff": {"type": "string"},
    "instead": {"type": "string"},
})
EXPERIENCE_BLANKS = ("sector", "proof", "cutoff_ref", "cutoff", "instead")


def hour(value):
    """"16.00", "16:00", "9:00" → "16:00", "09:00"; başka her şey (boş dahil) None."""
    m = re.fullmatch(r"\s*(\d{1,2})[.:](\d{2})\s*", value) if isinstance(value, str) else None
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return f"{int(m[1]):02d}:{m[2]}"


def day(value):
    """"2027-01-01" → "2027-01-01"; gerçek bir gün değilse (boş, "2027-02-30", "01.01.2027" dahil) None."""
    if not isinstance(value, str) or not re.fullmatch(r"\s*\d{4}-\d{2}-\d{2}\s*", value):
        return None
    try:
        return dt.date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        return None


def restore_nulls(result):
    """The experience fields the schema asks as "" when absent (EXPERIENCE) are null in every reading that is written.
    apply_end_hour (2026-12-15) is asked as "" too and written as "HH:MM" or null. age_ref_date (2026-12-15) is asked as
    "" on the result and on every post; it is written only when it is a real day, else the key is left out."""
    if isinstance(result, dict):
        if "apply_end_hour" in result:
            result["apply_end_hour"] = hour(result["apply_end_hour"])
        for d in [result] + [p for p in result.get("positions") or [] if isinstance(p, dict)]:
            if "age_ref_date" in d:
                if day(d["age_ref_date"]):
                    d["age_ref_date"] = day(d["age_ref_date"])
                else:
                    d.pop("age_ref_date")
        for p in result.get("positions") or []:
            e = p.get("experience") if isinstance(p, dict) else None
            if isinstance(e, dict):
                for k in EXPERIENCE_BLANKS:
                    if e.get(k) == "":
                        e[k] = None
    return result

POSITION = strict_object({
    "code": nullable({"type": "string"}),
    "title": {"type": "string"},
    "place": nullable({"type": "string"}),
    "count": nullable({"type": "integer"}),
    "places": {"type": "array", "items": strict_object({"place": {"type": "string"}, "count": {"type": "integer"}})},
    "education": {"type": "array", "items": {"type": "string", "enum": ["ORTAOGRETIM", "ONLISANS", "LISANS", "YUKSEK_LISANS", "DOKTORA"]}},
    "kpss_types": {"type": "array", "items": {"type": "string"}},
    "department_kpss": {"type": "array", "items": strict_object({"department": {"type": "string"}, "kpss_types": {"type": "array", "items": {"type": "string"}}})},
    "min_score": nullable({"type": "number"}),
    "departments": {"type": "array", "items": {"type": "string"}},
    "any_department": {"type": "boolean"},
    "gender": nullable({"type": "string", "enum": ["ERKEK", "KADIN"]}),
    "age_years": nullable({"type": "integer"}),
    "age_rule": nullable({"type": "string"}),
    # Yaşın sayıldığı gün (2026-12-15, kullanıcı onayı; talimatın 12a kuralı): "" ile istenir (16 birleşik tür sınırı, bkz.
    # EXPERIENCE), restore_nulls gerçek bir günü yazar, gerisinde alanı hiç yazmaz. Satırınki, okumanın genelindekinden önce gelir.
    "age_ref_date": {"type": "string"},
    "license_classes": {"type": "array", "items": {"type": "string"}},
    "other_conditions": {"type": "array", "items": {"type": "string"}},
    "experience": nullable(EXPERIENCE),
})

SCHEMA = strict_object({
    "declared_total": nullable({"type": "integer"}),
    "academic": {"type": "boolean"},
    "kpss_year": nullable({"type": "integer"}),
    "apply_start": nullable({"type": "string"}),
    "apply_end": nullable({"type": "string"}),
    # Son günün kapanış saati (2026-12-15, Neon 6): "" ile istenir (16 birleşik tür sınırı, bkz. EXPERIENCE), restore_nulls
    # "HH:MM" ya da null yazar. Telefonlar bilmedikleri alanı yok sayar; motorun kullanması ayrı bir uygulama güncellemesidir.
    "apply_end_hour": {"type": "string"},
    # Bütün kadroların yaşının sayıldığı gün (2026-12-15): satırda yoksa telefon bunu kullanır (bkz. POSITION).
    "age_ref_date": {"type": "string"},
    "positions": {"type": "array", "items": POSITION},
    "general_conditions": {"type": "array", "items": {"type": "string"}},
    "notes": {"type": "string"},
})


# ---------------------------------------------------------------- portal

def opener():
    o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    o.addheaders = [("User-Agent", "Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile"), ("Referer", BASE)]
    return o


def squash(s: str) -> str:
    """Jsoup'un text() / ownText() gibi: boşluk dizileri (bölünmez boşluk dahil) tek boşluk, baş ve son kırpılır."""
    return re.sub(r"[ \t\n\f\r ]+", " ", s or "").strip()


def content_id(institution: str, title: str, rng: str) -> str:
    """Uygulamanın KamuIlanClient.contentId'si."""
    return hashlib.sha1(f"{institution.strip()}|{title.strip()}|{rng.strip()}".encode("utf-8")).hexdigest()[:20]


def parse_timeline(html: str) -> list:
    """Uygulamanın KamuIlanClient.parseTimeline'ı gibi: ul#nav2 içindeki a.xx bağlantıları."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.select("ul#nav2 a.xx"):
        href = a.get("href") or ""
        if not href.startswith("ilanDetay"):
            continue
        p1 = a.select_one("p.alt_p1")
        p2 = a.select_one("p.alt_p2")
        institution = squash(p1.get_text()) if p1 else ""
        em = p2.find("em") if p2 else None
        rng = squash(em.get_text()).strip("() ") if em else ""
        title = squash("".join(p2.find_all(string=True, recursive=False))) if p2 else ""
        if not institution and not title:
            continue
        lid = content_id(institution, title, rng)
        if lid in seen:
            continue
        seen.add(lid)
        out.append({"id": lid, "href": href, "institution": institution, "title": title, "range": rng})
    return out


# ---------------------------------------------------------------- ilanın bağlantı verdiği belgeler
#
# Bazı ilanlarda kadrolar ilanın kendisinde değil, bağlantı verdiği bir kılavuzda ya da ektedir (2026-11-23: MSB astsubay
# temini "kılavuzu indirmek için tıklayınız", Sahil Güvenlik "www.sg.gov.tr adresindeki Bilgilendirme Kılavuzu"). İlk okuma
# hiç kadro bulamazsa ilan, bu belgeler bulunup eklenerek bir kez daha okunur.

MAX_LINKED = 2                 # bir ilana eklenecek en çok bağlantılı belge
MAX_LINKED_BYTES = 12_000_000  # bağlantılı bir belgenin en büyük boyutu
MAX_PAGES = 100                # bir istekteki toplam PDF sayfası
LINK_HOSTS = (".gov.tr", ".tsk.tr", ".edu.tr", ".bel.tr", ".pol.tr", ".k12.tr")
SKIP_HOSTS = {"kamuilan.sbb.gov.tr", "turkiye.gov.tr", "www.turkiye.gov.tr", "kariyerkapisi.gov.tr", "isealimkariyerkapisi.cbiko.gov.tr",
              "esube.iskur.gov.tr", "www.iskur.gov.tr", "resmigazete.gov.tr", "www.resmigazete.gov.tr", "www.osym.gov.tr", "ais.osym.gov.tr"}
URL_RE = re.compile(r"(?:https?://|www\.)[^\s\"'<>()\[\]]+", re.I)
GUIDE_WORDS = re.compile(r"k[ıi]lavuz|ilan|duyuru|\bek[-_ ]?\d|tablo|kontenjan|liste|dosyaindir|download|indir", re.I)
PAGE_LINK_WORDS = re.compile(r"memur|personel|al[ıi]m|ilan|k[ıi]lavuz|duyuru|temin|s[ıi]nav", re.I)
PAGE_WORDS = re.compile(r"kontenjan|kadro|tablo|\bek-?\s?\d|al[ıi]nacak|branş|unvan|pozisyon|say[ıi]s[ıi]", re.I)


def _norm(u: str) -> str:
    u = u.strip().rstrip(".,;:)")
    return "https://" + u if u.lower().startswith("www.") else u


def _allowed(u: str) -> bool:
    from urllib.parse import urlparse
    h = (urlparse(u).hostname or "").lower()
    return bool(h) and h.endswith(LINK_HOSTS) and h not in SKIP_HOSTS


def pdf_links(pdf: bytes) -> list:
    """Bir PDF'in bağlantıları: önce tıklanır bağlantıları ("tıklayınız"), sonra metninde yazan adresler; yalnız kamu siteleri."""
    import io
    from pypdf import PdfReader
    out = []
    try:
        r = PdfReader(io.BytesIO(pdf))
        for page in r.pages:
            for a in (page.get("/Annots") or []):
                act = a.get_object().get("/A")
                uri = act.get_object().get("/URI") if act else None
                if uri:
                    out.append(_norm(str(uri)))
        for page in r.pages:
            out += [_norm(u) for u in URL_RE.findall(page.extract_text() or "")]
    except Exception:
        return []
    return [u for u in dict.fromkeys(out) if _allowed(u)]


def _fetch(o, url: str):
    with o.open(url, timeout=60) as r:
        data = r.read(MAX_LINKED_BYTES + 1)
        ctype = r.headers.get("Content-Type", "") or ""
    return (None if len(data) > MAX_LINKED_BYTES else data), ctype


def _page_pdfs(o, url: str, html: bytes, depth: int) -> list:
    """Bir sayfadaki kılavuz/ek görünümlü PDF bağlantıları; yoksa (depth > 0) ilan/duyuru sayfalarına bir adım daha bakılır."""
    from urllib.parse import urljoin
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html.decode("utf-8", "replace"), "html.parser")
    pdfs, pages = [], []
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"]).split("#")[0]
        text = squash(a.get_text())
        if not _allowed(href):
            continue
        low = href.lower()
        if low.endswith(".pdf") or "dosyaindir" in low or "download" in low:
            if GUIDE_WORDS.search(text + " " + href):
                pdfs.append(href)
        elif depth > 0 and PAGE_LINK_WORDS.search(text):
            pages.append(href)
    out = list(dict.fromkeys(pdfs))
    if not out and depth > 0:
        for p in list(dict.fromkeys(pages))[:4]:
            try:
                data, ctype = _fetch(o, p)
            except Exception:
                continue
            if data and "html" in ctype.lower():
                out += _page_pdfs(o, p, data, depth - 1)
            if len(out) >= MAX_LINKED:
                break
    return out


def linked_documents(o, pdf: bytes) -> list:
    """İlanın bağlantı verdiği kılavuz ve ekler: (adres, PDF) çiftleri, en çok MAX_LINKED tane."""
    found = []
    for url in pdf_links(pdf)[:6]:
        if len(found) >= MAX_LINKED:
            break
        try:
            data, ctype = _fetch(o, url)
        except Exception:
            continue
        if not data:
            continue
        if data[:5] == b"%PDF-":
            found.append((url, data))
            continue
        if "html" not in ctype.lower():
            continue
        for href in _page_pdfs(o, url, data, depth=1)[:3]:
            if len(found) >= MAX_LINKED:
                break
            try:
                d2, _ = _fetch(o, href)
            except Exception:
                continue
            if d2 and d2[:5] == b"%PDF-" and all(d2 != f[1] for f in found):
                found.append((href, d2))
    return found


def page_count(pdf: bytes) -> int:
    import io
    from pypdf import PdfReader
    try:
        return len(PdfReader(io.BytesIO(pdf)).pages)
    except Exception:
        return 0


def trimmed(pdf: bytes, room: int) -> bytes:
    """Sayfa sınırına sığmayan bir kılavuzun kadro tablolarının geçtiği sayfaları (ilk iki sayfa da), en çok [room] sayfa."""
    import io
    from pypdf import PdfReader, PdfWriter
    r = PdfReader(io.BytesIO(pdf))
    if len(r.pages) <= room:
        return pdf
    keep = [i for i, p in enumerate(r.pages) if i < 2 or PAGE_WORDS.search(p.extract_text() or "")][:room]
    w = PdfWriter()
    for i in keep:
        w.add_page(r.pages[i])
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- Kariyer Kapısı
# Bazı kurumlar portala yalnızca genel metni koyuyor; kadrolar Cumhurbaşkanlığı Kariyer Kapısı'ndaki ilan sayfasında
# (Karayolları 14 sözleşmeli, 2026-12-03: belgede tek kadro yoktu, yalnızca bağlantı vardı). Belgesinde kadro bulunamayan
# alım ilanı, Kariyer Kapısı'nın açık ilan listesinde aynı kurum ve tarihlerle aranır (günde en çok bir kez); bulunursa
# o sayfanın metni ilanla birlikte bir kez okunur. Sayfa metni sonradan yüklediği için sitenin açık verisi kullanılır.
KK_API = "https://api.kariyerkapisi.gov.tr/api"
KK_PAGE = "https://kariyerkapisi.gov.tr/IlanDetay?i="
AYLAR = {"ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7, "agustos": 8,
         "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12}
_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
NOT_HIRING = re.compile(r"\b(iptal|duzeltme|sonuc|ertele|degisiklik|zeyilname)", re.I)


def fold(s: str) -> str:
    """Harf farkları kalkar: 'KARAYOLLARI GENEL MÜDÜRLÜĞÜ' → 'karayollari genel mudurlugu' ('T.C.' baştan atılır)."""
    s = (s or "").replace("İ", "i").replace("I", "ı").lower().translate(_FOLD)
    return re.sub(r"^t c ", "", re.sub(r"[^a-z0-9]+", " ", s).strip())


# Süre uzatımı (2026-12-15): "SÜRE UZATIM İLANI", "başvuru süresi … uzatılmıştır", "süre uzatma". Olumsuzu ("başvuru süresi
# uzatılmayacaktır", "uzatılmaz", "uzatılamaz") sayılmaz.
EXTENDED = re.compile(r"\buzat\w*")
NOT_EXTENDED = re.compile(r"uzatil(?:ma[yzm]|amaz|amay)")


def names_extension(text: str) -> bool:
    return any(not NOT_EXTENDED.match(w) for w in EXTENDED.findall(fold(text)))


def kk_post(path: str, body: dict):
    req = urllib.request.Request(KK_API + path, data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "Content-Type": "application/json", "Origin": "https://kariyerkapisi.gov.tr", "Referer": "https://kariyerkapisi.gov.tr/",
        "User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read(5_000_000).decode("utf-8"))


def kk_listings() -> list:
    """Kariyer Kapısı'ndaki açık ilanlar (guid, kurumAdi, ilanBaslik, basTarih, bitTarih). Alınamazsa boş liste."""
    try:
        d = kk_post("/ilan/GetIseAlimPage", {"krM_ID": 0, "searchText": "", "il": "0", "ilanTuru": "0"})
    except Exception as e:
        print(f"Kariyer Kapısı listesi alınamadı ({type(e).__name__})")
        return []
    rows = d.get("searchIlan") if isinstance(d, dict) else None
    return [x for x in rows if isinstance(x, dict) and x.get("guid")] if isinstance(rows, list) else []


def range_days(rng: str):
    """'3 Aralık - 17 Aralık' → ((12, 3), (12, 17)); okunamazsa None."""
    found = re.findall(r"(\d{1,2})\s+([^\W\d_]+)", rng or "")[:2]
    days = [(AYLAR.get(fold(m)), int(d)) for d, m in found]
    return tuple(days) if len(days) == 2 and all(m for m, _ in days) else None


def kk_match(l: dict, rows: list):
    """Portaldaki ilanın Kariyer Kapısı'ndaki eşi: aynı kurum (biri ötekini içerir), aynı son gün, ayrıca aynı ilk gün ya da
    başlıkta aynı kişi sayısı. Birden çok aday kalırsa hiçbiri seçilmez: yanlış ilanı okumaktansa okumamak."""
    days = range_days(l.get("range", ""))
    want = fold(l.get("institution", ""))
    if not days or not want:
        return None
    n = re.match(r"\s*(\d+)", l.get("title", ""))
    found = []
    for x in rows:
        k = fold(x.get("kurumAdi") or "")
        if not k or not (k == want or f" {k} " in f" {want} " or f" {want} " in f" {k} "):
            continue
        try:
            s = dt.date.fromisoformat(str(x.get("basTarih"))[:10])
            e = dt.date.fromisoformat(str(x.get("bitTarih"))[:10])
        except ValueError:
            continue
        same_count = bool(n) and re.search(rf"(?<!\d){n.group(1)}(?!\d)", x.get("ilanBaslik") or "") is not None
        if (e.month, e.day) == days[1] and ((s.month, s.day) == days[0] or same_count):
            found.append((same_count, x))
    if len(found) > 1:
        found = [f for f in found if f[0]]
    return found[0][1] if len(found) == 1 else None


def bbcode_text(s: str) -> str:
    """Kariyer Kapısı'nın BBCode metni → düz metin."""
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"\[url=([^\]]+)\](.*?)\[/url\]", r"\2 (\1)", s, flags=re.S)
    s = s.replace("[*]", "\n• ")
    s = unescape(re.sub(r"\[/?[a-zA-Z]+(=[^\]]*)?\]", "", s))
    s = re.sub(r"[ \t]+\n", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def kk_text(guid: str):
    """Kariyer Kapısı ilanının metni: genel metin, sonra her unvanın kontenjan yerleri, değerlendirmesi, nitelik ve özel
    şartları. Alınamazsa None."""
    try:
        a = kk_post("/ilan/GetIlanPreviewPublic", {"ilanGuid": guid})
        subs = kk_post("/altilan/GetAltIlanInfoByIlanIdPublic", {"ilanGuid": guid})
    except Exception as e:
        print(f"Kariyer Kapısı ilanı alınamadı ({type(e).__name__})")
        return None
    if not isinstance(a, dict) or not a.get("ilanMetni"):
        return None
    lines = [f"{a.get('kurumAdi') or ''} - {a.get('birimAdi') or ''}".strip(" -"),
             f"İlan: {a.get('ilanBaslik') or ''} ({a.get('ilN_NO') or ''}, {a.get('ilanTuru') or ''})",
             f"Başvuru: {str(a.get('basTarih') or '')[:10]} - {str(a.get('bitTarih') or '')[:16].replace('T', ' ')}",
             "", bbcode_text(a.get("ilanMetni")), "", "KADROLAR (Kariyer Kapısı'ndaki alt ilanlar):"]
    for i, s in enumerate(subs if isinstance(subs, list) else [], 1):
        if not isinstance(s, dict):
            continue
        lines += ["", f"{i}) {s.get('ilanBaslik') or ''}", f"Unvan: {s.get('unvan') or ''}"]
        for k in s.get("kontenjanList") or []:
            lines.append(f"Kontenjan: {k.get('il')}: {k.get('kontenjan')}")
        for d in s.get("degerlemeAsamaList") or []:
            lines.append(f"Değerleme: {d.get('asamaAdi')} %{d.get('agirlik')}")
        lines.append(bbcode_text(s.get("ilanMetni")))
    return "\n".join(lines)[:300_000]


# ---------------------------------------------------------------- Claude

def request_params(pdf: bytes, institution: str, title: str, extra: list = (), cut: int = 0) -> dict:
    """cut: bu ilanın yanıtı kaç kez sınırda kesildi. Kesilmiş ilanda yanıtın kendisi kısaltılır ki tamamı (yüzlerce
    bölüm adı) sınıra sığsın: bütün kadroların genel şartları satır satır tekrarlanmaz, notlar kısa tutulur (2026-12-15).
    Düşünme payı, model ve yanıt sınırı değişmez (aşağıya bakın); hiçbir kadro, yer ya da bölüm atlanmaz."""
    def doc(data) -> dict:
        if isinstance(data, str):  # Kariyer Kapısı'ndaki ilan sayfasının metni (kk_text)
            return {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": data}}
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(data).decode("ascii")}}
    content = [doc(pdf)]
    for url, data in extra:
        if isinstance(data, str):
            content.append({"type": "text", "text": f"İlanın Kariyer Kapısı'ndaki sayfası: {url}"})
        else:
            content.append({"type": "text", "text": f"İlanın bağlantı verdiği belge: {url}"})
        content.append(doc(data))
    ask = "Bu ilanı oku ve bütün kadro satırlarını şemaya göre çıkar."
    if extra:
        ask += (" İlk belge ilanın kendisi; ötekiler ilanın bağlantı verdiği kılavuz ve ekler. Kadrolar ilanda değil de bu"
                " belgelerdeyse onlardan çıkar. Bu ilana ait olmayan (başka yıl, başka alım) bir belgeyi kullanma ve notlarda söyle.")
    if any(isinstance(data, str) for _, data in extra):
        ask += (" Kariyer Kapısı sayfasında kadrolar metnin sonundaki alt ilanlardadır: her unvanın kontenjan yerleri,"
                " nitelik ve özel şartları orada yazar.")
    if cut:
        ask += (" Bu ilanın önceki okuması yanıt sınırında kesildi. Yanıtı kısa tut: bütün kadrolar için geçen şartları yalnızca"
                " bir kez, general_conditions içinde yaz, satırların other_conditions'ında tekrarlama; notes en çok iki kısa cümle"
                " olsun. Hiçbir kadroyu, yeri ya da bölümü atlama.")
    content.append({"type": "text", "text": f"Kurum: {institution}\nİlan başlığı: {title}\n{ask}"})
    config = {"format": {"type": "json_schema", "schema": SCHEMA}}
    # Düşünme payı azaltılmaz: orta ayarda Jandarma 9000'in 45 kadrosu 10'a indi, İçişleri 1170'te hiç kadro yazılmadı
    # (2026-11-23). Yanıt sınırı 128 bin; çok büyük tablolar (X işaretli bölüm tabloları) ayrıca okunur.
    return {
        "model": MODEL,
        "max_tokens": 128000,
        "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        "output_config": config,
        "messages": [{"role": "user", "content": content}],
    }


def for_queue(params: dict, model: str) -> dict:
    """İstek, gideceği sıranın modeline göre; asıl modelin isteği hiç değişmez. Yedekte düşünme payı açıkça "high" yazılır: Sonnet 5.6'da
    yazılmazsa "medium" olur (5.5'te "high"), orta ayarda ise Jandarma 9000'in 45 kadrosu 10'a inmişti (request_params)."""
    if model == MODEL:
        return params
    return {**params, "model": model, "output_config": {"effort": "high", **params["output_config"]}}


# Yanıt geldi ama okuma sayılmaz: reddedildi, sınırda kesildi ya da (Sonnet 5.6) şemaya uydurulamadı.
UNUSABLE = ("refusal", "max_tokens", "schema_enforcement_failed", "model_context_window_exceeded")


def text_of(msg) -> str:
    """Yanıtın metni. Son metin parçası alınır: Sonnet 5.6'da önce düşünme, sonra yarım kalmış bir metin gelebilir."""
    texts = [x.text for x in msg.content if x.type == "text"]
    if not texts:
        raise ValueError("yanıtta metin yok")
    return texts[-1]


def cost_of(usage) -> float:
    u = {"in": usage.input_tokens or 0, "out": usage.output_tokens or 0,
         "cache_read": usage.cache_read_input_tokens or 0, "cache_write": usage.cache_creation_input_tokens or 0}
    return sum(u[k] * PRICE[k] for k in u) / 1e6 * BATCH_DISCOUNT


# ---------------------------------------------------------------- sağlık

# 2026-12-11 21:12 – 12-14 15:15 Mac hiçbir ilanı okuyamadı (şema API'nin sınırını aştı) ve bunu kimse fark etmedi;
# okunamayan ilanlar 4 denemede "okunmayacak" sayılıp telefonların kendi okumasına kaldı. Bundan sonra:
#  - Şema, talimat ya da model değişince ilk toplu işten önce küçük bir deneme isteği (canary) gönderilir; okunamazsa
#    toplu iş gönderilmez.
#  - Bir toplu işte hiçbir ilan okunamazsa yine deneme isteği gönderilir. Deneme de okunamıyorsa sorun ilanlarda değil
#    bizde ya da API'dedir: ilanların deneme hakkı yanmaz, sorun düzelince kendiliğinden okunurlar. Geçici API hataları,
#    iptal ve süre dolması da hak yakmaz.
#  - Okuma üst üste FAILS_TO_ALERT çalıştırmada başarısızsa ai/saglik.json "bozuk" olur; GitHub (okuma-saglik.yml) hatanın
#    metniyle e-posta atar. Dosyadaki nabız PULSE_HOURS saatte bir tazelenir; eskirse (Mac kapalı, internetsiz, GitHub'a
#    ulaşamıyor) GitHub yine e-posta atar.
HEALTH = OUT / "saglik.json"
FAILS_TO_ALERT = 3
PULSE_HOURS = 2
TRANSIENT = {"overloaded_error", "api_error", "rate_limit_error", "timeout_error"}
CANARY_TEXT = ("Kurum: DENEME KURUMU\nİlan başlığı: 1 TEMİZLİK PERSONELİ ALACAK\n"
               "İlan metni: Temizlik personeli (1 kişi), en az ilköğretim mezunu, temizlik işlerinde en az 140 gün sigortalı"
               " çalışmış olmak. Başvurular 15-19 Aralık 2026.\nBu ilanı oku ve bütün kadro satırlarını şemaya göre çıkar.")


def clean(s: str) -> str:
    """Kayda ve ai/saglik.json'a (herkese açık depo) giden hata metni: anahtar asla, en çok 300 harf."""
    return KEY.sub("[ANAHTAR]", re.sub(r"\s+", " ", s or "")).strip()[:300]


def config_key() -> str:
    """Okuma isteğinin biçimini belirleyen her şey; biri değişince ilk toplu işten önce deneme isteği gönderilir."""
    return hashlib.sha1(json.dumps([MODEL, SYSTEM, SCHEMA], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def canary(client, state: dict, model: str = MODEL):
    """Okuyucunun kendi modeli (ya da yedek sıranınki), talimatı ve şemasıyla küçük bir doğrudan istek (yaklaşık 0,03 $; reddedilen
    istek ücretsiz). Okunursa None, okunamazsa nedeni."""
    p = for_queue(request_params(b"", "DENEME KURUMU", "1 TEMİZLİK PERSONELİ ALACAK"), model)
    p["max_tokens"] = 4000
    p["messages"] = [{"role": "user", "content": [{"type": "text", "text": CANARY_TEXT}]}]
    try:
        msg = client.messages.create(**p)
    except Exception as e:  # noqa: BLE001 - her hata okumayı durdurur, metni kayda geçer
        return clean(f"{type(e).__name__}: {e}")
    state["spent"][month()] = round(state["spent"].get(month(), 0.0) + cost_of(msg.usage) / BATCH_DISCOUNT, 4)
    try:
        r = restore_nulls(json.loads(text_of(msg)))
    except ValueError as e:
        return clean(f"deneme yanıtı bozuk ({msg.stop_reason}): {e}")
    return None if isinstance(r, dict) and r.get("positions") else "deneme ilanında kadro bulunamadı"


def result_error(r) -> tuple:
    """Okunamayan bir toplu iş sonucunun türü ve API'nin mesajı."""
    t = r.result.type
    if t == "succeeded":
        return r.result.message.stop_reason or t, ""
    if t == "errored":
        e = getattr(r.result, "error", None)
        inner = getattr(e, "error", None) or e
        return getattr(inner, "type", None) or t, clean(str(getattr(inner, "message", "") or ""))
    return t, ""


# Bu çalıştırmadaki başarısızlıklar (run başında sıfırlanır; health(ok=False) sayar).
_run_failures = 0


def health(state: dict, ok: bool, error: str = "", read: bool = True) -> None:
    """Okumanın sonucu: başarısızlıklar üst üste sayılır, bir başarı sıfırlar. read=False: hiçbir şey okunmadı ama okuma
    yolu sağlam (portal açıldı, bekleyen iş ve hata yok): son_okuma değişmez (run)."""
    global _run_failures
    if os.environ.get("GITHUB_ACTIONS"):
        return
    h = state.setdefault("saglik", {})
    if ok:
        h.update(hatali=0, hata="", ilk_hata="")
        if read:
            h["son_okuma"] = now_iso()
    else:
        _run_failures += 1
        if not h.get("hatali"):
            h["ilk_hata"] = now_iso()
        h["hatali"] = h.get("hatali", 0) + 1
        h["hata"] = clean(error)


def write_health(state: dict, warnings=None) -> None:
    """ai/saglik.json yalnızca durum ya da uyarılar değişince veya nabız eskiyince yazılır: her yazış GitHub'a bir yüklemedir.
    warnings: elle bakılması gereken ama okumayı durdurmayan durumlar (Türkçe, "uyarilar"); None: dosyadakiler kalır."""
    if os.environ.get("GITHUB_ACTIONS"):
        return
    h = state.get("saglik") or {}
    status = "bozuk" if h.get("hatali", 0) >= FAILS_TO_ALERT else "iyi"
    try:
        old = json.loads(HEALTH.read_text(encoding="utf-8"))
        old = old if isinstance(old, dict) else {}
    except (OSError, ValueError):
        old = {}
    try:
        at = dt.datetime.fromisoformat(old["nabiz"].replace("Z", "+00:00"))
        age = (dt.datetime.now(dt.timezone.utc) - at).total_seconds() / 3600
    except (ValueError, KeyError, AttributeError, TypeError):
        age = 99.0
    warn = list(old.get("uyarilar") or []) if warnings is None else list(warnings)
    if old.get("durum") == status and age < PULSE_HOURS and list(old.get("uyarilar") or []) == warn:
        return
    bad = status == "bozuk"
    record = {
        "durum": status, "hata": h.get("hata", "") if bad else "", "hata_baslangici": h.get("ilk_hata", "") if bad else "",
        "son_okuma": h.get("son_okuma", ""), "nabiz": now_iso(),
    }
    if warn:
        record["uyarilar"] = warn
    # Başka işlerin alanları (denetim, note_health) olduğu gibi kalır.
    record.update({k: v for k, v in old.items() if k not in record and k != "uyarilar"})
    write_atomic(HEALTH, json.dumps(record, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- dosya yazımı ve durum

def write_atomic(path, text) -> None:
    """Dosyayı yarım bırakmadan yazar (2026-12-15): aynı klasörde geçici dosya, flush + fsync, sonra os.replace. Yazma
    yarıda kesilirse (Mac uykusu, elektrik, launchd zaman aşımı) eski dosya olduğu gibi kalır; hiçbir okuyan yarım JSON
    görmez. Okuyucunun ve denetimin yazdığı her JSON buradan geçer. Geçici dosyalar (.*.tmp) .gitignore'dadır.
    text: metin (UTF-8 yazılır) ya da bayt (olduğu gibi: git'ten geri konan durum dosyası, restore_state)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8") if isinstance(text, str) else text
    if not isinstance(data, bytes):
        raise TypeError(f"write_atomic: metin ya da bayt bekleniyordu, {type(text).__name__} geldi")
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class BozukDurum(Exception):
    """Bir durum dosyası (ai/durum.json, ai/denetim_durum.json) okunamıyor (2026-12-15). Yeni boş bir durumla devam
    edilmez: aylık harcama, deneme hakları ve bekleyen toplu işler kaybolur, aynı ilanlar yeniden ücretli okunurdu. Canlı
    çalıştırmada dosya git'teki son sürümüyle onarılır (restore_state; kullanıcı 2026-12-15: "kendini onarsın") ve o
    çalıştırma durur; onarılamazsa iş, dosya elle düzeltilene kadar her çalıştırmada açık bir hatayla durur."""

    def __init__(self, path, why: str, short: str = ""):
        super().__init__(why)
        self.path = Path(path)
        self.short = short or why  # onarım iletisindeki kısa hali ("… yok, bozuk kopyası kenarda (…)")


def set_aside_copies(path) -> list:
    """Bir durum dosyasının kenara alınmış bozuk kopyaları, en yenisi sonda (ai/durum.bozuk-20261215T101500Z.json)."""
    path = Path(path)
    return sorted(path.parent.glob(f"{path.stem}.bozuk-*{path.suffix}"))


def read_state_file(path, fresh: dict) -> dict:
    """Bir durum dosyası. Yoksa [fresh] (ilk çalıştırma). Okunamıyorsa, ya da kendisi yokken kenarda bozuk kopyası
    duruyorsa (önceki çalıştırma kenara aldı, kimse geri koymadı) BozukDurum."""
    path = Path(path)
    name = f"{path.parent.name}/{path.name}"
    if not path.exists():
        old = set_aside_copies(path)
        if old:
            short = f"{name} yok, bozuk kopyası kenarda ({old[-1].name})"
            raise BozukDurum(path, f"{short}: dosyanın son iyi sürümü (git) elle geri konmadan bu iş çalışmaz", short)
        return fresh
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:  # UnicodeDecodeError de ValueError'dır
        raise BozukDurum(path, f"{name} okunamadı ({clean(f'{type(e).__name__}: {e}')[:160]})") from None
    if not isinstance(data, dict):
        raise BozukDurum(path, f"{name} bir JSON nesnesi değil")
    return data


def aside_path(path) -> Path:
    """Bozuk kopyanın adı: aynı klasörde, zaman damgalı (ai/durum.bozuk-20261215T101500Z.json; .gitignore'dadır, yayımlanmaz)."""
    path = Path(path)
    return path.with_name(f"{path.stem}.bozuk-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{path.suffix}")


def set_aside(path) -> Path:
    """Bozuk durum dosyasını kenara alır (taşır): dosya yerinde kalmaz."""
    target = aside_path(path)
    os.replace(path, target)
    return target


def keep_aside(path, data: bytes) -> Path:
    """Bozuk durum dosyasının bir kopyasını kenara yazar; dosyanın kendisi yerinde kalır (restore_state onun üzerine yazar)."""
    target = aside_path(path)
    write_atomic(target, data)
    return target


# ---------------------------------------------------------------- bozuk durum dosyasının onarımı (2026-12-15)
# Mac'teki sarmalayıcı (yapay_zeka.sh, deponun dışında) her çalıştırmada önce "git pull --rebase" yapar, sonra okuyucu.py'yi
# ve (okuyucunun çıkış kodu ne olursa olsun) denetim.py'yi çalıştırır, en sonda "git add ai" ile değişenleri, silinenler
# dahil, kaydedip gönderir. Bozuk dosya yalnızca kenara alınsaydı bir sonraki gönderim ai/durum.json'u depodan SİLER, okuma da
# biri dosyayı elle geri koyana kadar her çalıştırmada dururdu; kullanıcı uyarı e-postalarını izlemiyor. Bu yüzden canlı
# çalıştırmada (restore_state):
#  1. Bozuk dosya git'teki sürümünden farklıysa zaman damgalı adla kenara kopyalanır (yayımlanmaz).
#  2. Git'teki son sürümü (HEAD) okunabilir bir JSON nesnesiyse dosyanın yerine yazılır: depoda hiçbir şey silinmez. Bu
#     çalıştırma sağlığı "bozuk" yazıp 1 koduyla durur; sonraki çalıştırma geri konan dosyayla kendiliğinden sürer ve
#     sağlık bilinen kuralla "iyi"ye döner.
#  3. HEAD'deki sürüm de bozuksa dosya HEAD'deki haliyle bırakılır (ne silme ne değişiklik gönderilir) ve iş durur. HEAD'de
#     hiç yoksa ya da git çalışmazsa eskisi gibi kenara alınır (HEAD'de olmayan dosyanın kaldırılması silme göndermez) ve iş
#     durur. İkisinde de dosyayı bir kişinin düzeltmesi gerekir.
# Neler kaybolur: HEAD'den sonra yazılanlar, yani sarmalayıcının kaydedemediği son çalıştırmanın değişiklikleri (sarmalayıcı
# her çalıştırmanın sonunda kaydeder). Aylık harcama o kadar eksik sayılır, deneme hakları o kadar geri gelir. Tek pahalı kayıp
# o çalıştırmada gönderilmiş bir toplu iştir: kaydı kaybolursa sonucu hiç toplanmaz ve aynı ilanlar bir kez daha gönderilir
# (en kötü durumda bir toplu iş, en çok MAX_PER_RUN ilan, bir kez daha ödenir). Bunu önlemek için bozuk metinde bekleyen ama
# HEAD'de olmayan toplu işler (kimliği ve ilanları okunabilenler) geri konan duruma eklenir (lost_batches): sonraki
# çalıştırma onları toplar ve ilanlarını yeniden göndermez. Kimliği okunamayan toplu iş için yapılacak bir şey yoktur.
GIT_TIMEOUT = 20
BATCH_ID = re.compile(r'"batch"\s*:\s*"(msgbatch_[A-Za-z0-9_\-]{8,})"')
LISTING_ID = re.compile(r'"([0-9a-f]{20})"')


def head_copy(path) -> tuple:
    """Dosyanın git'teki son sürümü: (baytlar, "") ya da (None, neden). Yalnızca yerel "git show HEAD:<dosya>": ağ yok,
    kabuk yok, kısa süre sınırı. Yol dosyanın kendi klasörüne göredir: HEAD:./durum.json, deponun ai/durum.json'udur."""
    path = Path(path)
    git = shutil.which("git") or "/usr/bin/git"
    try:
        p = subprocess.run([git, "show", f"HEAD:./{path.name}"], cwd=str(path.parent), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return None, clean(f"git çalışmadı: {type(e).__name__}")
    if p.returncode != 0:
        lines = p.stderr.decode("utf-8", "replace").strip().splitlines()
        return None, clean(lines[-1] if lines else f"git çıkış kodu {p.returncode}")[:160]
    return p.stdout, ""


def object_of(data):
    """Baytlar bir JSON nesnesiyse o nesne, değilse None."""
    try:
        obj = json.loads(data.decode("utf-8"))
    except (AttributeError, ValueError):  # UnicodeDecodeError de ValueError'dır
        return None
    return obj if isinstance(obj, dict) else None


def lost_batches(text: str, state: dict) -> list:
    """Bozuk durum metninde bekleyen ("pending") ama geri konan durumda olmayan toplu işler, hoşgörülü düzenli ifadeyle:
    kimliği tırnağıyla tam, ilanları (kesik listede o ana kadarkiler) okunabilenler. Kimliği ya da hiçbir ilanı
    okunamayan toplu iş eklenmez (bkz. yukarıdaki açıklama: en kötü durumda bir kez daha ödenir)."""
    start = text.find('"pending"')
    if start < 0:
        return []
    known = {p.get("batch") for p in state.get("pending") or [] if isinstance(p, dict)}
    hits = list(BATCH_ID.finditer(text, start))
    out = []
    for i, m in enumerate(hits):
        if m[1] in known:
            continue
        part = text[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(text)]
        ids = re.search(r'"ids"\s*:\s*\[([^\]]*)', part)
        found = list(dict.fromkeys(LISTING_ID.findall(ids[1]))) if ids else []
        if not found:
            continue
        sent = re.search(r'"sent"\s*:\s*"([0-9TZ:+\-]{10,30})"', part)
        known.add(m[1])
        more = {k: v[1] for k in ("iptal", "kip", "model") if (v := re.search(rf'"{k}"\s*:\s*"([\w:.\-]{{3,40}})"', part))}  # akademik mi, hangi sırada
        out.append({"batch": m[1], "ids": found, "sent": sent[1] if sent else now_iso(), "kurtarildi": now_iso(), **more})
    return out


def restore_state(e: BozukDurum, batches: bool = False) -> tuple:
    """Canlı çalıştırmada okunamayan durum dosyasının onarımı (yukarıdaki açıklama). (True, ileti): git'teki son sürümü
    geri kondu; bu çalıştırma yine durur, sonraki kendiliğinden sürer. (False, ileti): geri konamadı, iş durur.
    batches: okuyucunun dosyası; bozuk metindeki kayıp toplu işler geri konan duruma eklenir (lost_batches)."""
    path, folder = e.path, e.path.parent.name
    head, why = head_copy(path)
    if head is None:
        if not path.exists():  # dosya yok, bozuk kopyası kenarda: ileti zaten "elle geri konmadan bu iş çalışmaz" der
            return False, f"{e}; git'te de iyi bir sürümü yok (git: {why})"
        try:
            msg = f"{e}; kenara alındı: {set_aside(path).name}"
        except OSError as err:
            msg = f"{e}; kenara alınamadı ({type(err).__name__})"
        return False, f"{msg}; git'te iyi bir sürümü de yok, elle geri konmadan bu iş çalışmaz (git: {why})"
    try:
        broken = path.read_bytes() if path.exists() else None
    except OSError:
        broken = None
    aside = ""
    if broken is not None and broken != head:
        try:
            aside = f"{folder}/{keep_aside(path, broken).name}"
        except OSError as err:
            aside = f"kenara alınamadı ({type(err).__name__})"
    elif broken is None and set_aside_copies(path):
        aside = f"{folder}/{set_aside_copies(path)[-1].name} (önceden)"
    good = object_of(head)
    if good is None:
        if broken != head:
            write_atomic(path, head)  # dosya git'teki haliyle kalır: "git add ai" ne silme ne değişiklik gönderir
        return False, (f"{e}; git'teki son sürümü de bozuk, elle düzeltilmeden bu iş çalışmaz (dosya git'teki haliyle"
                       f" bırakıldı" + (f"; bozuk kopya: {aside})" if aside else ")"))
    lost = lost_batches(broken.decode("utf-8", "replace"), good) if batches and broken else []
    if lost:
        good["pending"] = list(good.get("pending") or []) + lost
        write_atomic(path, json.dumps(good, ensure_ascii=False, indent=1, sort_keys=True))  # save_state ile aynı biçim
    else:
        write_atomic(path, head)
    note = f" Kurtarılan bekleyen toplu iş: {', '.join(p['batch'] for p in lost)}." if lost else ""
    return True, (f"{folder}/{path.name} bozuktu, son yayımlanan sürümü geri kondu; bozuk kopya: {aside or '-'}. Bu çalıştırma"
                  f" durdu, sonraki geri konan dosyayla sürer.{note} (Hata: {e.short})")


def broken_health(error: str) -> None:
    """Durum dosyası okunamadığında sağlık kaydı: sayaçlar o dosyadaydı, beklemeden "bozuk" yazılır. Dosya git'ten geri
    konduysa sonraki çalıştırma sağlığı bilinen kuralla "iyi"ye döndürür; konamadıysa dosya düzelene kadar "bozuk" kalır."""
    try:
        old = json.loads(HEALTH.read_text(encoding="utf-8"))
        old = old if isinstance(old, dict) else {}
    except (OSError, ValueError):
        old = {}
    first = old.get("hata_baslangici") if old.get("durum") == "bozuk" and old.get("hata_baslangici") else now_iso()
    write_health({"saglik": {"hatali": FAILS_TO_ALERT, "hata": error, "ilk_hata": first, "son_okuma": old.get("son_okuma", "")}})


def note_health(key: str, text: str) -> None:
    """ai/saglik.json'a başka bir işin kendi alanını yazar (denetim: "denetim"), yalnızca değişince; boş metin alanı siler.
    Okuyucunun alanlarına (durum, hata, nabız …) dokunmaz; write_health de bu alanları korur."""
    if os.environ.get("GITHUB_ACTIONS"):
        return
    try:
        old = json.loads(HEALTH.read_text(encoding="utf-8"))
        old = old if isinstance(old, dict) else {}
    except (OSError, ValueError):
        old = {}
    if (old.get(key) or "") == (text or ""):
        return
    new = dict(old)
    if text:
        new[key] = text
    else:
        new.pop(key, None)
    write_atomic(HEALTH, json.dumps(new, ensure_ascii=False, indent=1))


def load_state() -> dict:
    s = read_state_file(STATE, {"pending": [], "attempts": {}, "spent": {}, "listings": {}})
    for k, empty in (("pending", []), ("attempts", {}), ("spent", {}), ("listings", {})):
        s.setdefault(k, empty)
    return s


def published_at(rec):
    """Yayımlanmış bir okumanın read_at'i; okuma bir nesne değilse ya da read_at'i yoksa None. ai/liste.json'a yalnızca
    bunlar girer, portal.json'da da yalnızca bunlar "okundu"dur (ai_status): ikisi hiç çelişmez."""
    if isinstance(rec, dict) and rec.get("akademik_yalniz"):
        return None  # yalnızca akademik okuması olan dosya: eski telefonlar görmesin (akademik.py), durumu bugünkü gibi "okunmayacak"
    at = rec.get("read_at") if isinstance(rec, dict) else None
    return at if isinstance(at, str) and at else None


def save_state(state: dict) -> None:
    write_atomic(STATE, json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True))
    # Uygulamaların her eşitlemede bir kez indirdiği küçük liste: hangi ilanın okuması var, ne zaman okundu.
    # Telefon yalnızca listede olan ve kendisinde daha yenisi olmayan ilanların dosyasını indirir.
    index = {}
    for f in sorted(RESULTS.glob("*.json")) if RESULTS.exists() else []:
        at = published_at(stored(f.stem))
        if at:
            index[f.stem] = at
    # The list's own format has not changed: it stays 1 (a file's format is in the file).
    write_atomic(OUT / "liste.json", json.dumps({"schema": 1, "ilanlar": index}, ensure_ascii=False, sort_keys=True))
    akademik.write_index()  # ai/akademik.json, yalnızca akademik.AKADEMIK açıkken


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def tr_now() -> dt.datetime:
    """Türkiye saati. Bütün "bugün"ler ondan (okuyucu, denetim, telefonlar ve ilan.js aynı günü sayar; 2026-12-15, Neon 28:
    okuyucu UTC, denetim Mac'in yerel saatini kullanıyordu). Kayıt zamanları (now_iso) UTC kalır."""
    return dt.datetime.now(TR)


def today() -> str:
    return tr_now().strftime("%Y-%m-%d")


def month() -> str:
    return tr_now().strftime("%Y-%m")


def previous(lid: str):
    """Bu ilanın kayıtlı okuması (yoksa None)."""
    try:
        return json.loads((RESULTS / f"{lid}.json").read_text(encoding="utf-8"))["result"]
    except Exception:
        return None


def posts_and_total(r: dict) -> tuple:
    rows = r.get("positions") or []
    total = sum((p.get("count") or 0) + sum((x.get("count") or 0) for x in (p.get("places") or [])) for p in rows)
    return len(rows), total


def worse(new: dict, old: dict) -> bool:
    """Yeni okuma eskisinden belirgin biçimde eksik mi: kadro sayısı yarıdan aza indi ya da açıklanan toplamı tutturan eski
    okumanın yerine tutturamayan geldi."""
    n_new, t_new = posts_and_total(new)
    n_old, t_old = posts_and_total(old)
    if n_old and n_new * 2 < n_old:
        return True
    declared = new.get("declared_total") or old.get("declared_total")
    return bool(declared) and t_old == declared and t_new != declared


def stored(lid: str):
    """Bir ilanın yayımlanmış okuma dosyası (bütün kayıt), yoksa ya da bozuksa None."""
    try:
        return json.loads((RESULTS / f"{lid}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def protected(lid: str) -> bool:
    """ "korunsun": true olan okuma yeniden okunmaz, üzerine de yazılmaz: elle yazılmış (Jandarma 9000, 72 satır) ya da
    yeniden okunması riskli (İçişleri 1170, 40 kadro / 750 yer) okumalar. Yeni talimat sürümü onları eskitmez."""
    r = stored(lid)
    return bool(r and r.get("korunsun"))


def postless(l: dict, state: dict) -> bool:
    """Okunmuş ama kadro bulunmamış, bağlantılı belgeleri henüz denenmemiş ilan."""
    if state["listings"].get(l["id"], {}).get("ekler_denendi"):
        return False
    r = stored(l["id"])
    if not r or r.get("korunsun") or not isinstance(r.get("result"), dict):
        return False
    return not r["result"].get("positions") and not r["result"].get("academic")


def kk_due(l: dict, state: dict) -> bool:
    """Okunmuş ama kadro bulunmamış alım ilanı: Kariyer Kapısı'nda günde en çok bir kez aranır. Bulunup sayfasıyla okunan
    (meta "kk") bir daha aranmaz. İptal, düzeltme ve sonuç duyuruları aranmaz: onların kadrosu zaten yoktur."""
    meta = state["listings"].get(l["id"], {})
    if meta.get("kk") or meta.get("kk_bakildi") == today() or NOT_HIRING.search(fold(l.get("title", ""))):
        return False
    r = stored(l["id"])
    if not r or r.get("korunsun") or not isinstance(r.get("result"), dict):
        return False
    return not r["result"].get("positions") and not r["result"].get("academic")


# ---------------------------------------------------------------- süre uzatım ilanı (2026-12-15)
# İçişleri 1170'in uzatma ilanı (e5525407, 14 Aralık) kadrosuz okundu; telefonlar ilanı kadrosuz gösterdi ve okuma elle
# yazıldı. Yeni okunan kadrosuz bir uzatma ilanı, aynı kurumun son EXTENSION_DAYS günde okunmuş ilanlarından konusu tutan
# TEK bir ilan varsa onun kadroları ve şartlarıyla, kendi tarihleriyle yazılır ("korunsun", "asil_ilan"). Aday yoksa ya da
# birden çoksa okuma olduğu gibi kalır ve ai/saglik.json'daki "uyarilar"a yazılır (extension_warnings).
EXTENSION_DAYS = 120
# Başlığın konusu sayılmayan kelimeler ("1170 SÖZLEŞMELİ PERSONEL ALACAK" → sözleşmeli, personel).
TITLE_STOP = {"alacak", "alinacak", "alim", "alimi", "ilani", "ilan", "ve", "ile", "icin", "temin", "edilecek", "edilecektir",
              "yapilacak", "yapilacaktir"}


def is_extension(rec: dict) -> bool:
    """Kadrosuz okunmuş süre uzatım ilanı: başlığı ya da okumanın notları süre uzatımı söylüyor."""
    r = rec.get("result") if isinstance(rec, dict) else None
    if not isinstance(r, dict) or r.get("positions") or r.get("academic"):
        return False
    return names_extension(f"{rec.get('title', '')} {r.get('notes') or ''}")


def subject_words(title: str) -> list:
    return [w for w in fold(title).split() if not w.isdigit() and w not in TITLE_STOP]


def extension_original(rec: dict, now=None) -> tuple:
    """Uzatma ilanının asıl ilanı: (asıl ilanın kaydı, "") ya da (None, neden). Aday: aynı kurum, son EXTENSION_DAYS günde
    okunmuş, kadrolu, kendisi uzatma ilanı olmayan, başvuru bitişi uzatmanınkinden geç olmayan ve başlığının konusu
    (sayı ve "alacak" gibi kelimeler dışındaki her kelime) uzatma ilanının başlığında ya da notlarında geçen okuma. Birden
    çok aday kalırsa başlığındaki sayı uzatma metninde geçenler seçilir. Tek aday kalmazsa hiçbiri."""
    r = rec.get("result") or {}
    text = fold(f"{rec.get('title', '')} {r.get('notes') or ''} {' '.join(r.get('general_conditions') or [])}")
    words = set(text.split())
    end = r.get("apply_end")
    if not end:
        return None, "uzatma ilanının son başvuru günü okunmadı"
    since = ((now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=EXTENSION_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = []
    for f in sorted(RESULTS.glob("*.json")) if RESULTS.exists() else []:
        if f.stem == rec.get("id"):
            continue
        o = stored(f.stem)
        orr = o.get("result") if isinstance(o, dict) else None
        if not isinstance(orr, dict) or not orr.get("positions") or o.get("asil_ilan") or names_extension(o.get("title", "")):
            continue
        if fold(o.get("institution", "")) != fold(rec.get("institution", "")) or (published_at(o) or "") < since:
            continue
        if orr.get("apply_end") and orr["apply_end"] > end:
            continue
        subject = subject_words(o.get("title", ""))
        if subject and all(any(x.startswith(w[:5]) for x in words) if len(w) >= 5 else w in words for w in subject):
            found.append(o)
    if len(found) > 1:
        numbered = [o for o in found if (re.match(r"\s*(\d+)", o.get("title", "")) or [None, None])[1] in words]
        found = numbered if len(numbered) == 1 else found
    if len(found) == 1:
        return found[0], ""
    if not found:
        return None, "aynı kurumun son okumalarında konusu tutan ilan yok"
    return None, "birden çok aday: " + ", ".join(o["id"] for o in found)


def extended_record(rec: dict, orig: dict) -> dict:
    """Uzatma ilanının okuması: asıl ilanın kadroları ve şartları, uzatma ilanının tarihleri."""
    notice, res = rec["result"], copy.deepcopy(orig["result"])
    res["apply_start"] = notice.get("apply_start") or res.get("apply_start")
    res["apply_end"] = notice["apply_end"]
    if "apply_end_hour" in notice or "apply_end_hour" in res:
        res["apply_end_hour"] = notice.get("apply_end_hour")  # asıl ilanın saati değil, uzatmanınki
    # Yaş "son başvuru tarihi itibarıyla" sayılıyorsa (age_ref_date asıl ilanın son günü) uzatmanın son gününe kayar.
    old_end = day(str(orig["result"].get("apply_end") or "")[:10])
    for d in [res] + [p for p in res.get("positions") or [] if isinstance(p, dict)]:
        if old_end and d.get("age_ref_date") == old_end:
            d["age_ref_date"] = notice["apply_end"][:10]
    end = dt.date.fromisoformat(notice["apply_end"][:10]).strftime("%d.%m.%Y")
    res["notes"] = (f"Süre uzatım ilanı: kadrolar ve şartlar asıl ilanın okumasından ({orig['id']}) alındı, son başvuru {end}."
                    f" Uzatma ilanının notu: {notice.get('notes') or ''} Asıl ilanın notu: {res.get('notes') or ''}").strip()
    out = dict(rec, result=res, korunsun=True, asil_ilan=orig["id"])
    out["reading_note"] = (f"Otomatik ({today()}): süre uzatım ilanı; kadrolar ve şartlar asıl ilanın okumasından ({orig['id']}) alındı,"
                           f" başvuru bitişi {end}.")
    return out


def extension_warnings(listings: list) -> list:
    """Portaldaki, asıl ilanı bulunamamış (kadrosuz kalmış) uzatma ilanları: ai/saglik.json "uyarilar" (Türkçe)."""
    out = []
    for l in listings:
        rec = stored(l["id"])
        if not isinstance(rec, dict) or rec.get("korunsun") or not is_extension(rec):
            continue
        _, why = extension_original(rec)
        out.append(f"Süre uzatım ilanı kadrosuz kaldı, asıl ilanı seçilemedi ({why}): {l['id']} | {l['institution']} | {l['title']}")
    return out


# ---------------------------------------------------------------- ÖSYM merkezi yerleştirme duyurusu (2026-12-17)
# Ege (2afbd308) ve Pamukkale (b832300e) KPSS-2026/2 kılavuzundaki kendi kadrolarını portala sıradan ilan gibi koydu. Ekli ÖSYM
# tablolarında şartlar yalnızca nitelik kodu olarak yazıyor: okuma satırlara öğrenim düzeyinden başka bir şey yazamadı ve
# telefonlar her lise mezununa "%100 Tam Uygun" dedi. İkisi elle düzeltildi (inceleme/osym-2026-2/ilan-duzeltme, B seçeneği).
# Bundan sonra okunan bir ilan yayındaki tercih döneminin (osym_tercih.json) bir kurumunun duyurusundan ibaretse okuması,
# Claude'a yeniden gitmeden, elle düzeltmedeki gibi turun kendi satırlarından yazılır ("korunsun"). Tanıma sıkıdır
# (round_match): ya okunan bütün kadro kodları turda o kuruma ait kodlardır ve ilanın toplamı kurumun turdaki toplamıdır, ya da
# hiç kod okunmamışsa kurum turda, toplam aynı, ilanın tarihleri tercih döneminin içinde ve okuma turu anıyor. Tercih dönemi
# dışında, korunan okumada ve tur dosyası yokken hiçbir şey yapılmaz. Okuma sonrası (take_results) ve her çalıştırmada portaldaki
# okunmuş ilanlar için (round_sweep: tur dosyası okumadan sonra yayımlanmış olabilir) denenir. Kural hata verirse okuma
# olduğu gibi kalır. Kapatmak için ROUND_COPY = False. Kopya en üst düzeyde "osym_round": "<turun adı>" taşır: uygulamalar
# o ilanı sıradan ilanlar arasında göstermez (2026-12-17). Elle düzeltilmiş (korunan) okumalara kural bu işareti eklemez.
ROUND_COPY = True
ROUND_FILE = ROOT / "osym_tercih.json"
# Kılavuz tercihten önce yayımlanır, kurum ilanı o gün koyabilir: ilan (ve bu kural) en erken tercihin ilk gününden bu kadar
# gün önce başlar. Son gün her zaman tercihin son günüdür.
ROUND_LEAD_DAYS = 14
ROUND_LEVEL = {"O": "ORTAOGRETIM", "N": "ONLISANS", "L": "LISANS"}
# "Herhangi bir alan / program" kodları (kılavuz: 2001 ortaöğretim, 3001 ön lisans, 4001 lisans).
ROUND_ANY = {"2001", "3001", "4001"}
ROUND_TITLE = " (ÖSYM MERKEZİ ATAMA)"
ROUND_CODE = re.compile(r"(?<!\d)\d{9}(?!\d)")


def load_round(path=None):
    """Yayındaki tercih dönemi (osym_tercih.json); yoksa, okunamıyorsa ya da gerekli alanları eksikse None."""
    try:
        o = json.loads(Path(path or ROUND_FILE).read_text(encoding="utf-8"))
        start, end = dt.date.fromisoformat(o["tercih"]["start"][:10]), dt.date.fromisoformat(o["tercih"]["end"][:10])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    ok = isinstance(o.get("round"), str) and o["round"].strip() and isinstance(o.get("rows"), list) and o["rows"] \
        and isinstance(o.get("scoreTypes"), dict) and start <= end
    return o if ok else None


def round_window(rnd: dict) -> tuple:
    return dt.date.fromisoformat(rnd["tercih"]["start"][:10]), dt.date.fromisoformat(rnd["tercih"]["end"][:10])


def round_days(rng: str, near: dt.date):
    """Portalın tarih aralığı ("17 Aralık - 24 Aralık", yılsız) gün olarak: her gün [near]'a en yakın yıla konur. Okunamazsa None."""
    days = range_days(rng)
    if not days:
        return None
    out = []
    for m, d in days:
        found = []
        for y in (near.year - 1, near.year, near.year + 1):
            try:
                found.append(dt.date(y, m, d))
            except ValueError:
                pass
        if not found:
            return None
        out.append(min(found, key=lambda x: abs((x - near).days)))
    return tuple(out) if out[0] <= out[1] else None


def round_code(p: dict) -> str:
    """Satırın kadro kodu: içinde tek bir 9 haneli sayı varsa o, yoksa yazıldığı gibi (boşluksuz)."""
    c = str(p.get("code") or "").strip()
    found = ROUND_CODE.findall(c)
    return found[0] if len(found) == 1 else c


def announced_total(rec: dict):
    """İlanın açıkladığı kişi sayısı: okumanın declared_total'ı, yoksa başlığın başındaki sayı ("273 SÖZLEŞMELİ …"); yoksa None."""
    t = (rec.get("result") or {}).get("declared_total")
    if isinstance(t, int) and not isinstance(t, bool):
        return t
    m = re.match(r"\s*(\d+)(?!\d)", rec.get("title") or "")
    return int(m[1]) if m else None


def names_round(rec: dict, rnd: dict) -> bool:
    """Okuma (başlık, notlar, şartlar) bu tercih dönemini anıyor mu: dönemin adı ("KPSS-2026/2", "KPSS 2026-2") ya da
    "tercih" ile birlikte ÖSYM / merkezi yerleştirme."""
    r = rec.get("result") or {}
    text = " ".join([rec.get("title") or "", r.get("notes") or ""] + [str(x) for x in r.get("general_conditions") or []]
                    + [str(c) for p in r.get("positions") or [] if isinstance(p, dict) for c in p.get("other_conditions") or []])
    t = f" {fold(text)} "
    return f" {fold(rnd['round'])} " in t or (" tercih" in t and (" osym " in t or " merkezi yerlestirme" in t or " merkezi atama" in t))


def inside(day, lo: dt.date, hi: dt.date) -> bool:
    return day is not None and lo <= day <= hi


def round_match(rec: dict, rnd, today: dt.date) -> tuple:
    """Okuma, yayındaki tercih döneminin bir kurumunun duyurusu mu: (kurumun tur satırları, nasıl tanındı) ya da (None, neden).
    Hepsi gerekir:
      - tur dosyası var; bugün tercih döneminde (ilk günden ROUND_LEAD_DAYS önce ile son gün arası);
      - okuma korunmuyor (korunsun, uzatma kopyası), akademik değil; kurumun (fold edilmiş adı aynı) turda satırı var;
      - ilanın tarihleri: portal aralığı ve okunmuşsa apply_start / apply_end tercih döneminin içinde (ilk gün en çok
        ROUND_LEAD_DAYS önce olabilir; kodsuz yolda hiç olamaz), en az biri okunabilmiş;
      - kod yolu: her satırın kodu turda bu kuruma ait bir kadro kodu; ilanın toplamı kurumun turdaki toplamı (toplam
        okunmamışsa okunan kodlar kurumun bütün kodları);
      - kodsuz yol (hiçbir satırda tur kodu yok): toplam okunmuş ve kurumun turdaki toplamı; ilanın tarihleri tercih
        döneminin tam içinde; okuma dönemi anıyor (names_round); okunan her satırın unvanı kurumun bir tur unvanı.
    Kodların bir kısmı turdaysa (karışık okuma) hiçbiri değildir: kurumun kendi kadroları silinmesin."""
    if not rnd:
        return None, "tur dosyası yok"
    r = rec.get("result") if isinstance(rec, dict) else None
    if not isinstance(r, dict):
        return None, "okuma yok"
    if rec.get("korunsun") or rec.get("asil_ilan"):
        return None, "korunan okuma"
    if r.get("academic"):
        return None, "akademik"
    start, end = round_window(rnd)
    lead = start - dt.timedelta(days=ROUND_LEAD_DAYS)
    if not inside(today, lead, end):
        return None, "tercih dönemi dışında"
    kurum = fold(rec.get("institution") or "")
    rows = [x for x in rnd["rows"] if isinstance(x, dict) and kurum and fold(x.get("kurum") or "") == kurum]
    if not rows:
        return None, "kurum turda yok"
    if any(x.get("level") not in ROUND_LEVEL or x.get("level") not in rnd["scoreTypes"] or not x.get("kod")
           or not isinstance(x.get("adet"), int) or isinstance(x.get("adet"), bool) for x in rows):
        return None, "kurumun tur satırlarından biri eksik"
    total = sum(x["adet"] for x in rows)
    announced = announced_total(rec)
    raw = r.get("positions") or []
    posts = [p for p in raw if isinstance(p, dict)]
    if len(posts) != len(raw):
        return None, "bozuk satır"
    by_code = {str(x.get("kod")): x for x in rnd["rows"] if isinstance(x, dict)}
    codes = [round_code(p) for p in posts]
    portal = round_days(rec.get("range") or "", start)
    read = [day(str(r.get(k) or "")[:10]) for k in ("apply_start", "apply_end")]
    read = [dt.date.fromisoformat(d) if d else None for d in read]
    if posts and all(c in by_code for c in codes):
        if any(fold(by_code[c].get("kurum") or "") != kurum for c in codes):
            return None, "kodlardan biri başka kurumun"
        if announced is not None and announced != total:
            return None, f"ilanın toplamı {announced}, kurumun turdaki toplamı {total}"
        if announced is None and set(codes) != {str(x["kod"]) for x in rows}:
            return None, "toplam okunmadı ve okunan kodlar kurumun bütün kodları değil"
        first = [d for d in (portal[0] if portal else None, read[0]) if d]
        last = [d for d in (portal[1] if portal else None, read[1]) if d]
        if not (first or last) or not all(inside(d, lead, end) for d in first) or not all(inside(d, start, end) for d in last):
            return None, "ilanın tarihleri tercih döneminin dışında"
        return rows, f"okunan {len(set(codes))} kadro kodu turda bu kurumun, ilanın toplamı ({total}) kurumun turdaki toplamı"
    if any(c in by_code for c in codes):
        return None, "kodların bir kısmı turda, bir kısmı değil"
    if announced != total:
        return None, f"kod yok ve ilanın toplamı ({announced}) kurumun turdaki toplamı ({total}) değil"
    if not portal or not all(inside(d, start, end) for d in list(portal) + [d for d in read if d]):
        return None, "kod yok ve ilanın tarihleri tercih döneminin tam içinde değil"
    if not names_round(rec, rnd):
        return None, "kod yok ve okuma tercih dönemini anmıyor"
    unvans = {fold(x.get("unvan") or "") for x in rows}
    if any(fold(p.get("title") or "") not in unvans for p in posts):
        return None, "kod yok ve okunan bir unvan kurumun tur unvanlarında yok"
    return rows, (f"kod okunmadı; kurum turda, ilanın toplamı ({total}) kurumun turdaki toplamı, tarihleri tercih döneminin"
                  " içinde ve okuma dönemi anıyor")


def round_rows(rows: list) -> list:
    """Satır sırası elle düzeltmedeki gibi: düzeyler kılavuz sırasıyla (ortaöğretim, ön lisans, lisans); her düzeyde önce
    "herhangi bir alan / program" isteyenler (ek kodu az olan önce), sonra kişi sayısı büyükten küçüğe, eşitse kılavuz sırası.
    Puanlar eşitken telefon kartta o düzeyin ilk satırını gösterir (Posts.cardLine): en çok kişinin seçebileceği satır olsun."""
    def key(x):
        any_ = bool(ROUND_ANY & set(x.get("codes") or []))
        return "ONL".index(x["level"]), not any_, len(x.get("codes") or []) if any_ else 0, -x["adet"]
    return sorted(rows, key=key)


def round_post(x: dict, rnd: dict) -> dict:
    """Turun bir satırı okuma satırı olarak. Lise satırının öğrenim düzeyi boştur: nitelik kodları (alan) okunmadığı için
    telefon "Kısmen – Öğrenim şartı okunamadı" der, "Tam Uygun" demez (elle düzeltmenin B seçeneği). Puan türü düzeyden,
    cinsiyet yalnız 1101 / 1103 kodundan; başka hiçbir kod bir alana çevrilmez."""
    codes = [str(c) for c in x.get("codes") or []]
    gender = "ERKEK" if "1101" in codes else "KADIN" if "1103" in codes else None
    other = [f"{rnd['round']} merkezi yerleştirme kadrosudur: başvuru ÖSYM tercihiyle yapılır, uygunluğunuzu ÖSYM Merkezi Atama"
             " bölümünden görün."]
    # Ayrı madde: uygulama "kpss" geçen bir maddedeki her yılı KPSS yılı sayar (AiReading.severalKpssYears), kodlar
    # (2023, 2027 …) dönemin adıyla aynı maddede durmasın.
    if codes:
        other.append("Şartları ÖSYM nitelik kodlarıyla belirlenir: " + ", ".join(codes) + ".")
    ilce = (x.get("ilce") or "").strip()
    return {
        "code": str(x["kod"]), "title": f"{x.get('unvan') or ''}{ROUND_TITLE}", "place": f"{x.get('il') or ''} / {ilce}" if ilce else (x.get("il") or None),
        "count": x["adet"], "places": [], "education": [] if x["level"] == "O" else [ROUND_LEVEL[x["level"]]],
        "kpss_types": [rnd["scoreTypes"][x["level"]]], "department_kpss": [], "min_score": None, "departments": [],
        "any_department": False, "gender": gender, "age_years": None, "age_rule": None, "license_classes": [],
        "other_conditions": other, "experience": None,
    }


def round_record(rec: dict, rnd: dict, rows: list, how: str) -> dict:
    """Turdan yazılmış okuma: kadrolar, toplam, puan yılı, tarihler turdan; okumanın kendisinden yalnızca son günün saati
    (okunan son gün tercihin son günüyse). Genel şartlar boş, notlar turun özeti. korunsun: bir daha okunmaz, üzerine yazılmaz."""
    out = copy.deepcopy(rec)
    res = out["result"]
    rows = round_rows(rows)
    start, end = rnd["tercih"]["start"][:10], rnd["tercih"]["end"][:10]
    name = rnd["round"]
    years = sorted({y for ys in (rnd.get("scoreYears") or {}).values() for y in ys or []})
    hour_ok = str(res.get("apply_end") or "")[:10] == end
    res["declared_total"] = sum(x["adet"] for x in rows)
    res["kpss_year"] = years[0] if len(years) == 1 else None
    res["apply_start"], res["apply_end"] = start, end
    res["apply_end_hour"] = hour(res.get("apply_end_hour")) if hour_ok else None
    res.pop("age_ref_date", None)  # yaş günü belgeden okunmuş olabilir; turun kendi kuralı var, telefon tahmin etmesin
    res["positions"] = [round_post(x, rnd) for x in rows]
    res["general_conditions"] = []
    levels = {"O": "ortaöğretim", "N": "ön lisans", "L": "lisans"}
    by = {}
    for x in rows:
        by.setdefault(x["level"], []).append(x["adet"])
    parts = ", ".join(f"{levels[k]} {len(v)} kadro / {sum(v)} kişi" for k, v in by.items())
    res["notes"] = (f"{name} merkezi yerleştirme (ÖSYM tercih kılavuzu) kadroları: {parts}. Başvuru ÖSYM tercihiyle yapılır "
                    f"({start} - {end}). Şartlar ÖSYM nitelik kodlarıyla belirlenir; her kadronun kodları kendi satırında yazıyor.")
    out["read_at"] = now_iso()
    out["korunsun"] = True
    # Dönem işareti (2026-12-17, kullanıcının kararı): uygulamalar bu okumanın ilanını sıradan ilanlar arasında göstermez,
    # kişi kadroları "ÖSYM Merkezi Atama" bölümünde görür. Değeri kopyalanan tur dosyasının adı.
    # Bilmeyen (eski) uygulamalar alanı okumaz; satırlar onlar için yine turdan yazılır.
    out["osym_round"] = name
    school = "O" in by
    if school:
        # Öğrenim düzeyi boş satırları uygulamanın motoru (denetim.jar) lisans adayıyla dener ve şüpheli bulur (elle
        # düzeltmede ölçüldü): satırlar belgeden değil turdan yazıldı, denetim onları sorun saymaz.
        out["denetim_tamam"] = True
    types = "/".join(dict.fromkeys(rnd["scoreTypes"][k] for k in by))
    out["reading_note"] = (
        f"Otomatik ({today()}): {name} tercih kılavuzundaki {len(rows)} satır ({res['declared_total']} kişi) osym_tercih.json'dan"
        f" yazıldı; ilan bu dönemin ÖSYM merkezi yerleştirme duyurusu ({how}). Unvanlara \"{ROUND_TITLE.strip()}\" eklendi;"
        f" puan türü düzeyden ({types}), cinsiyet 1101/1103 kodundan; nitelik kodları bölüme çevrilmedi"
        + ("; ortaöğretim satırlarının öğrenim düzeyi boş (telefon \"Tam Uygun\" demesin); denetim_tamam: motor öğrenim düzeyi"
           " boş satırları değerlendiremez." if school else ".")
        + f" osym_round ({name}): uygulama ilanı sıradan ilanlar arasında göstermez, kadrolar ÖSYM Merkezi Atama bölümünde.")
    return out


def round_copy(rec: dict, rnd=None, now: dt.date = None):
    """Okuma tercih döneminin bir duyurusuysa turdan yazılmış hali, değilse None (bkz. round_match). rnd verilmezse dosyadan."""
    if not ROUND_COPY:
        return None
    rnd = load_round() if rnd is None else rnd
    rows, how = round_match(rec, rnd, now or dt.date.fromisoformat(today()))
    return round_record(rec, rnd, rows, how) if rows else None


def round_sweep(listings: list, rnd=None, now: dt.date = None) -> list:
    """Portaldaki okunmuş (korunmayan) ilanlardan tercih döneminin duyurusu olanlar turdan yazılır: tur dosyası okumadan sonra
    gelmiş olabilir. Bir ilanın hatası ötekileri durdurmaz. Yazılanların kimlikleri."""
    if not ROUND_COPY:
        return []
    rnd = load_round() if rnd is None else rnd
    if not rnd:
        return []
    done, failed, error = [], [], ""
    for l in listings:
        try:
            rec = stored(l["id"])
            if not isinstance(rec, dict) or rec.get("korunsun"):
                continue
            new = round_copy(rec, rnd, now)
            if new:
                write_atomic(RESULTS / f"{l['id']}.json", json.dumps(new, ensure_ascii=False, indent=1))
                done.append(l["id"])
                print(f"ÖSYM tercih dönemi duyurusu, okuma turdan yazıldı: {l['id']} | {l.get('institution', '')} | {l.get('title', '')}")
        except Exception as e:  # noqa: BLE001 - kuralın hatası okumayı ve yüklemeyi durdurmaz
            failed.append(str(l.get("id")))
            error = clean(f"{type(e).__name__}: {e}")[:160]
    if failed:
        # Tek satır: bozuk kural her çalıştırmada her ilan için kayda yazmasın.
        print(f"ÖSYM tur kuralı {len(failed)} ilanda çalışmadı ({error}): {', '.join(failed[:5])}{' …' if len(failed) > 5 else ''}")
    return done


def stale(l: dict) -> bool:
    """Eski talimatla okunmuş ilan: yeni talimatla bir kez daha okunur (korunanlar hariç)."""
    r = stored(l["id"])
    return bool(r) and not r.get("korunsun") and r.get("reading", 1) < READING_VERSION


def collect(client, state: dict, quiet: bool = False) -> None:
    """Biten toplu işlerin sonuçlarını yazar; bitmeyenler bir sonraki çalıştırmaya kalır.
    Biten her toplu iş toplanır toplanmaz bekleyenlerden çıkarılır ve durum kaydedilir. Toplama yarıda kalırsa (ağ hatası)
    toplanan sonuçlar toplu işin kaydında durur (toplanan, cevaplanan, basarisiz) ve sonraki çalıştırma kaldığı yerden
    sürer: harcama iki kez sayılmaz, okuma dosyaları yeni read_at ile yeniden yazılmaz (2026-12-15, Neon 25)."""
    for p in list(state["pending"]):
        try:
            b = client.messages.batches.retrieve(p["batch"])
        except Exception as e:  # noqa: BLE001 - yalnızca aşağıdaki tek durum yutulur, gerisi eskisi gibi yükselir
            if p.get("kurtarildi") and getattr(e, "status_code", None) == 404:
                # Bozuk durum dosyasından kurtarılmış (lost_batches) ama API'nin tanımadığı toplu iş okumayı kilitlemez.
                print(f"Kurtarılan toplu iş API'de yok, bırakıldı: {p['batch']}")
                state["pending"].remove(p)
                save_state(state)
                continue
            raise
        if b.processing_status != "ended":
            if not quiet:
                print(f"Toplu iş sürüyor: {len(p['ids'])} ilan, gönderildi {p['sent']}")
            continue
        try:
            got, answered, failed = (akademik.take_results if p.get("kip") == "akademik" else take_results)(client, state, p)
        finally:
            save_state(state)  # yarıda kalsa da toplananlar kayıtlı (main ayrıca kaydeder)
        print(f"Toplu iş bitti: {got} / {len(p.get('birakilan') or p['ids'])} ilan okundu" + (" (sırası tıkanmıştı, iptal edildi)" if p.get("iptal") else ""))
        err = None
        if failed and not answered:
            # Hiçbir ilan okunamadı: sorun ilanlarda mı, bizde ya da API'de mi? Deneme isteği söyler.
            model = p.get("model") or MODEL
            err = canary(client, state, model)
            if err:
                print(f"Deneme isteği de okunamadı; ilanların deneme hakkı yanmadı, sorun düzelince okunacaklar: {err}")
                if model != MODEL:
                    sira.jammed(state, model, now_iso())  # yedek sıra isteğimizi kabul etmiyor: sonraki iş oraya gitmesin
        for lid in failed:
            if err:
                sira.undo(state, p, lid)  # bağlantılı belgeleriyle yeniden gönderilebilsin
            elif not sira.unable(state, p, lid, QUEUES):
                state["attempts"][lid] = state["attempts"].get(lid, 0) + 1
        if answered:
            sira.flows(state, p, QUEUES)
        if answered or (failed and not err):
            health(state, True)
        elif err or not p.get("iptal"):  # sırası tıkandığı için iptal ettiğimiz paket başarısızlık değildir: ilanları öteki sıraya gider
            health(state, False, err or "toplu işte hiçbir ilan okunamadı (geçici API hatası, iptal ya da süre doldu)")
        state["pending"].remove(p)
        save_state(state)


def take_results(client, state: dict, p: dict) -> tuple:
    """Bir toplu işin sonuçları; daha önce toplananlar atlanır. (bu turda yazılan okuma, cevaplanan, başarısızlar)."""
    done = set(p.get("toplanan", []))
    got, answered, failed = 0, p.get("cevaplanan", 0), list(p.get("basarisiz", []))
    try:
        for r in client.messages.batches.results(p["batch"]):
            lid = r.custom_id
            if lid in done:
                continue
            # Önce işaretlenir: bu sonucun işlenmesi hata verirse sonraki çalıştırma onu yeniden işlemez (sonsuz döngü yok).
            done.add(lid)
            p.setdefault("toplanan", []).append(lid)
            meta = state["listings"].get(lid, {})
            if r.result.type in sira.UNSENT:
                sira.returned(state, p, lid, QUEUES, r.result.type)
                print(f"Modele gitmeden döndü ({r.result.type}), yeniden gönderilecek: {meta.get('institution', lid)} - {meta.get('title', '')}")
                continue
            ok = r.result.type == "succeeded" and r.result.message.stop_reason not in UNUSABLE
            if r.result.type == "succeeded":
                answered += 1
                state["spent"][month()] = round(state["spent"].get(month(), 0.0) + cost_of(r.result.message.usage), 4)
            if not ok:
                kind, why = result_error(r)
                if r.result.type == "succeeded":
                    # Yanıt geldi ama ilan bu haliyle okunamıyor (reddedildi ya da sınırda kesildi): ilanın kendi sorunu.
                    if not sira.unable(state, p, lid, QUEUES):
                        state["attempts"][lid] = state["attempts"].get(lid, 0) + 1
                        if r.result.message.stop_reason == "max_tokens":
                            meta["kesildi"] = meta.get("kesildi", 0) + 1
                elif r.result.type == "errored" and kind not in TRANSIENT:
                    failed.append(lid)  # hakkı aşağıda, toplu işin geri kalanına ve deneme isteğine göre yanar
                else:
                    sira.undo(state, p, lid)  # geçici hata: bağlantılı belgeleriyle yeniden gönderilebilsin (ekler_denendi)
                # Asıl model Kariyer Kapısı sayfasıyla okuyamadıysa ertesi gün yeniden aranıp denenir (kk_due); geçici hatada ve yedek
                # modelde işaret geri alındı (sira.undo), sonraki çalıştırma dener.
                meta.pop("kk", None)
                print(f"Okunamadı ({kind}{': ' + why if why else ''}): {meta.get('institution', lid)} - {meta.get('title', '')}")
                continue
            if sira.superseded(p, lid, (stored(lid) or {}).get("read_at")):
                continue
            try:
                result = restore_nulls(json.loads(text_of(r.result.message)))
                if not isinstance(result, dict) or not isinstance(result.get("positions"), list):
                    raise ValueError("şemaya uymayan yanıt")
            except ValueError as e:  # bir ilanın bozuk yanıtı ötekileri durdurmaz
                if not sira.unable(state, p, lid, QUEUES):
                    state["attempts"][lid] = state["attempts"].get(lid, 0) + 1
                print(f"Okunamadı (yanıt bozuk: {e}): {meta.get('institution', lid)} - {meta.get('title', '')}")
                continue
            sira.forget(state, lid)
            if protected(lid):
                # Gönderildikten sonra korumaya alınmış: eldeki okuma kalır.
                print(f"Korunan okuma, üzerine yazılmadı: {meta.get('institution', lid)} - {meta.get('title', '')}")
                state["attempts"].pop(lid, None)
                continue
            old = previous(lid)
            if old is not None and worse(result, old):
                # Yeni okuma eskisinden belirgin biçimde eksik (Jandarma 9000'de 45 kadro 10'a inmişti): eskisi kalır.
                print(f"Yeni okuma eskisinden eksik, eskisi kaldı: {meta.get('institution', lid)} - {meta.get('title', '')}")
                state["attempts"].pop(lid, None)
                # Eski okuma bu talimat sürümüyle denenmiş sayılır; yoksa her çalıştırmada yeniden gönderilirdi (stale).
                # read_at değişmez: telefonlar aynı dosyayı yeniden indirmez.
                kept = stored(lid)
                if kept and kept.get("reading", 1) < READING_VERSION:
                    kept["reading"] = READING_VERSION
                    write_atomic(RESULTS / f"{lid}.json", json.dumps(kept, ensure_ascii=False, indent=1))
                continue
            record = {
                "schema": SCHEMA_VERSION, "id": lid, "institution": meta.get("institution", ""), "title": meta.get("title", ""),
                "range": meta.get("range", ""), "read_at": now_iso(), "model": r.result.message.model, "result": result,
                "reading": READING_VERSION,
            }
            if meta.get("ekler"):
                record["ekler"] = meta["ekler"]  # the guides and annexes read with it
            if meta.get("kk"):
                record["kariyer_kapisi"] = KK_PAGE + meta["kk"]  # the posts came from the Kariyer Kapısı page
            if is_extension(record):
                orig, why = extension_original(record)
                if orig:
                    record = extended_record(record, orig)
                    print(f"Süre uzatım ilanı: kadrolar ve şartlar asıl ilandan ({orig['id']}) alındı: {meta.get('institution', lid)}")
                else:
                    print(f"Süre uzatım ilanı kadrosuz kaldı ({why}): {meta.get('institution', lid)} - {meta.get('title', '')}")
            try:
                copied = round_copy(record)
            except Exception as e:  # noqa: BLE001 - kural hata verirse okuma olduğu gibi yazılır, öteki sonuçlar sürer
                copied = None
                print(f"ÖSYM tur kuralı çalışmadı ({clean(f'{type(e).__name__}: {e}')[:160]}): {meta.get('institution', lid)}")
            if copied:
                record = copied
                print(f"ÖSYM tercih dönemi duyurusu, okuma turdan yazıldı: {meta.get('institution', lid)} - {meta.get('title', '')}")
            write_atomic(RESULTS / f"{lid}.json", json.dumps(record, ensure_ascii=False, indent=1))
            state["attempts"].pop(lid, None)
            got += 1
    finally:
        p["cevaplanan"], p["basarisiz"] = answered, failed
    return got, answered, failed


def submit(client, state: dict, listings: list, dry: bool) -> None:
    pending = {i for p in state["pending"] for i in p["ids"]}

    todo = [
        l for l in listings
        if (not (RESULTS / f"{l['id']}.json").exists() or postless(l, state) or stale(l) or kk_due(l, state)) and l["id"] not in pending
        and state["attempts"].get(l["id"], 0) < MAX_ATTEMPTS and not (SKIP_ACADEMIC and ACADEMIC.search(l["title"]))
        and state["listings"].get(l["id"], {}).get("kesildi", 0) < MAX_CUTS
    ][:MAX_PER_RUN]
    # Akademik kadrolar ayrı toplu işte, kalan yerle (akademik.py; anahtar kapalıyken hiçbir şey yapmaz).
    akademik.submit(client, state, listings, dry, MAX_PER_RUN - len(todo), {l["id"] for l in todo})
    if not todo:
        print("Okunacak yeni ilan yok")
        return
    spent = state["spent"].get(month(), 0.0)
    if spent >= MONTHLY_LIMIT_USD:
        print(f"Bu ayın sınırı doldu ({spent:.2f} $ / {MONTHLY_LIMIT_USD} $): yeni ilan gönderilmedi")
        health(state, False, f"bu ayın harcama sınırı doldu ({spent:.2f} $ / {MONTHLY_LIMIT_USD} $)")
        return
    kk_rows = None  # Kariyer Kapısı'nın açık ilanları: gerekince bir kez alınır
    if dry:
        for l in todo:
            note = ""
            if (RESULTS / f"{l['id']}.json").exists() and kk_due(l, state):
                kk_rows = kk_listings() if kk_rows is None else kk_rows
                hit = kk_match(l, kk_rows)
                note = f" | Kariyer Kapısı: {hit['ilanBaslik']}" if hit else " | Kariyer Kapısı'nda eşi yok"
            print(f"  aday: {l['id']} | {l['institution']} | {l['title']} | {l['range']}{note}")
        print(f"Kuru çalıştırma: {len(todo)} ilan aday")
        return
    if state.get("config") != config_key():
        # Şema, talimat ya da model değişti: önce küçük bir deneme isteği (2026-12-11'deki gibi her okuma hata vermesin).
        err = canary(client, state)
        if err:
            print(f"Yeni okuma ayarıyla deneme isteği okunamadı, toplu iş gönderilmedi: {err}")
            health(state, False, err)
            return
        state["config"] = config_key()
        print("Yeni okuma ayarı denendi: çalışıyor")
    o = opener()
    o.open(BASE, timeout=60).read()  # oturum çerezi
    requests, undo = [], {}
    for l in todo:
        back = sira.recent(state["listings"].get(l["id"], {}))  # gönderilmişken tıkanan sıradan alındı: indirilemezse hakkı yanmaz
        try:
            pdf = o.open(BASE + l["href"], timeout=120).read()
        except Exception as e:  # bir ilanın hatası ötekileri durdurmaz
            if not back:
                state["attempts"][l["id"]] = state["attempts"].get(l["id"], 0) + 1
            print(f"İndirilemedi: {l['institution']} - {e}")
            continue
        if b"%PDF" not in pdf[:1024] or len(pdf) > MAX_PDF_BYTES:
            if not back:
                state["attempts"][l["id"]] = state["attempts"].get(l["id"], 0) + 1
            print(f"PDF değil ya da çok büyük: {l['institution']} - {l['title']}")
            continue
        meta = state["listings"].setdefault(l["id"], {})
        meta.update({"institution": l["institution"], "title": l["title"], "range": l["range"], "seen": today()})
        marks = {k: meta.get(k) for k in ("ekler_denendi", "ekler", "kk", "kk_bakildi")}
        extra = []
        has_reading = (RESULTS / f"{l['id']}.json").exists()
        if has_reading and (postless(l, state) or meta.get("ekler")):
            # İlk okuma kadro bulamadı: ilanın bağlantı verdiği kılavuz ve ekler bulunup birlikte okunur (bir kez denenir).
            meta["ekler_denendi"] = True
            room = MAX_PAGES - page_count(pdf)
            size = len(pdf)
            for url, data in linked_documents(o, pdf):
                if room <= 0:
                    break
                data = trimmed(data, room)
                # The request carries the PDFs in base64 (a third larger); the API takes at most 32 MB.
                if size + len(data) > 22_000_000:
                    continue
                room -= page_count(data)
                size += len(data)
                extra.append((url, data))
            meta["ekler"] = [u for u, _ in extra]
            if extra:
                print(f"Bağlantılı belgelerle yeniden okunacak: {l['institution']} - {l['title']} ({len(extra)} belge)")
        if has_reading and (kk_due(l, state) or meta.get("kk")):
            # Kadrolar ne ilanda ne bağlantılı belgelerde: Kariyer Kapısı'ndaki eşinin sayfası (yeniden okumada aynı sayfa).
            guid = meta.get("kk")
            if not guid:
                meta["kk_bakildi"] = today()
                kk_rows = kk_listings() if kk_rows is None else kk_rows
                hit = kk_match(l, kk_rows)
                guid = hit["guid"] if hit else None
            text = kk_text(guid) if guid else None
            if text:
                meta["kk"] = guid
                extra.append((KK_PAGE + guid, text))
                print(f"Kariyer Kapısı'ndaki sayfasıyla okunacak: {l['institution']} - {l['title']}")
        if any(meta.get(k) != v for k, v in marks.items()):
            undo[l["id"]] = marks
        if back and len(extra) < meta.get("belge", 0):
            sira.undo(state, {"geri": undo}, l["id"])
            print(f"Ek belgeleri şu an açılmıyor, sonraki çalıştırmada yeniden denenecek: {l['institution']} - {l['title']}")
            continue
        if extra:
            meta["belge"] = len(extra)
        if has_reading and not extra and not stale(l):
            undo.pop(l["id"], None)
            print(f"Kadro yok; bağlantılı belge ya da Kariyer Kapısı'nda eşi de yok: {l['institution']} - {l['title']}")
            continue
        requests.append({"custom_id": l["id"], "params": request_params(pdf, l["institution"], l["title"], extra, meta.get("kesildi", 0))})
        time.sleep(1.5)
    if not requests:
        return

    def sent(p: dict) -> None:
        marks = {lid: undo.pop(lid) for lid in p["ids"] if lid in undo}
        state["pending"].append({**p, **({"geri": marks} if marks else {})})
        save_state(state)  # hemen yazılır: beklerken kapanan Mac'te aynı ilanlara yeniden para ödenmesin
        print(f"Toplu iş gönderildi: {len(p['ids'])} ilan" + (f" (yedek sıra: {p['model']})" if p["model"] != MODEL else ""))

    try:
        sira.send(client, state, QUEUES, requests, for_queue, sent)
    finally:
        for lid in list(undo):  # gönderilemedi (Claude'a ulaşılamadı): işaretleri kalırsa bir daha hiç gönderilmezdi
            sira.undo(state, {"geri": undo}, lid)


def prune(state: dict, on_portal: set) -> None:
    """Portaldan kalkalı KEEP_DAYS günü geçen ilanların sonuçları silinir."""
    cutoff = (tr_now() - dt.timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    for lid, meta in list(state["listings"].items()):
        if lid in on_portal:
            meta["seen"] = today()
            continue
        if meta.get("seen", today())[:10] < cutoff:
            (RESULTS / f"{lid}.json").unlink(missing_ok=True)
            sira.forget(state, lid)
            sira.forget(state, lid, akademik.key(lid))
            state["listings"].pop(lid, None)
            state["attempts"].pop(lid, None)


def ai_status(l: dict, state: dict) -> str:
    """Bir ilanın okuma durumu, telefonlar için (2026-11-27, "Mac'in okuması öncelikli"): "okundu" (okuması yayımlandı),
    "okunuyor" (sırada ya da toplu işte; telefon en çok bir saat bekler), "okunmayacak" (akademik, yanıtı iki kez kesilmiş,
    denemeleri tükenmiş, ayın sınırı dolmuş ya da okuma "bozuk": telefon beklemeden kendisi okur).
    "okundu" yalnızca okuma dosyası çözülebiliyor ve ai/liste.json'a giriyorsa (published_at): dosyanın var olması yetmez
    (2026-12-15; yarım yazılmış bir dosya için telefonlar uyandırılıyor, okumayı ise listede bulamıyordu). Çözülemeyen
    dosya "okunmayacak"tır: Mac onu yeniden okumaz, telefon kendisi okur."""
    lid = l["id"]
    if published_at(stored(lid)):
        return "okundu"
    if (RESULTS / f"{lid}.json").exists():
        return "okunmayacak"
    if any(lid in p.get("ids", []) for p in state.get("pending", []) if p.get("kip") != "akademik"):
        return "okunuyor"
    if (state.get("saglik") or {}).get("hatali", 0) >= FAILS_TO_ALERT:
        # Okuma üst üste FAILS_TO_ALERT çalıştırmadır başarısız (deneme isteği geçmiyor, API yok): yeni ilanlar beklemez,
        # telefonlar uyandırılır ve kendileri okur (macliste.js "okunuyor"u saymaz; 2026-12-15, Neon 25).
        return "okunmayacak"
    if SKIP_ACADEMIC and ACADEMIC.search(l["title"]):
        return "okunmayacak"
    if state.get("listings", {}).get(lid, {}).get("kesildi", 0) >= MAX_CUTS or state.get("attempts", {}).get(lid, 0) >= MAX_ATTEMPTS:
        return "okunmayacak"
    if state.get("spent", {}).get(month(), 0.0) >= MONTHLY_LIMIT_USD:
        return "okunmayacak"
    return "okunuyor"


def write_portal(listings: list, state: dict) -> None:
    """Portaldaki bütün ilanlar (akademikler ve okunmayanlar da), her birinin okuma durumuyla ("ai", bkz. ai_status):
    GitHub'daki sunucu telefonları bu listeye göre uyandırır (macliste.js), çünkü portal yurt dışındaki sunuculara 403
    veriyor; telefonlar da hangi ilanı Mac'in okumayacağını buradan öğrenir. Dosya yalnızca liste ya da bir durum
    değişince değişir; boş bir okuma (hata sayfası) son iyi listenin yerine yazılmaz."""
    if not listings or not RESULTS.parent.exists():
        return
    rows = sorted(({"id": l["id"], "institution": l["institution"], "title": l["title"], "range": l["range"], "ai": ai_status(l, state),
                    **akademik.portal_fields(l, state)} for l in listings), key=lambda r: r["id"])
    text = json.dumps({"schema": 1, "ilanlar": rows}, ensure_ascii=False, indent=0, sort_keys=True)
    path = OUT / "portal.json"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        write_atomic(path, text)


def stop_broken(e: BozukDurum, live: bool) -> None:
    """Okunamayan durum dosyası (2026-12-15; önceden load_state() try bloğunun dışında çöküyor, sağlık bile yazılmıyor ve
    okuma sessizce duruyordu). Canlı çalıştırmada dosya git'teki son sürümüyle onarılır (restore_state), sağlık bu
    çalıştırma için "bozuk" yazılır ve iş 1 koduyla durur. --kuru ve --sayfa hiçbir dosyaya dokunmaz, yalnızca söyler."""
    msg = str(e)
    if live:
        _, msg = restore_state(e, batches=True)
    print(f"Okuma durduruldu: {msg}")
    if live:
        broken_health(msg)
    sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true", help="Claude'a bir şey göndermeden ne yapılacağını yazar")
    ap.add_argument("--sayfa", help="portal yerine kaydedilmiş bir liste sayfası (deneme)")
    ap.add_argument("--bekle", type=int, default=0, metavar="DAKİKA", help="gönderilen toplu işi en çok bu kadar dakika bekleyip sonuçları aynı çalıştırmada topla")
    a = ap.parse_args()
    try:
        read_and_publish(a)
    except BozukDurum as e:
        stop_broken(e, live=not a.sayfa and not a.kuru)


def read_and_publish(a) -> None:
    """main'in işi: portal, durum, okuma, yayın."""
    try:
        html = Path(a.sayfa).read_text(encoding="utf-8") if a.sayfa else opener().open(BASE, timeout=60).read().decode("utf-8", "replace")
    except OSError as e:  # urllib.error.URLError / HTTPError, zaman aşımı
        # Portal yurt dışındaki sunuculara (GitHub) 403 veriyor: orada sağlık yazılmaz (health, write_health).
        why = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else clean(f"{type(e).__name__}: {e}")
        print(f"Portal açılmadı ({why}): bu çalıştırmada ilan okunamadı")
        if not a.sayfa and not a.kuru:
            state = load_state()
            health(state, False, f"kamuilan portalı açılmadı ({why})")
            save_state(state)
            write_health(state)
        return
    listings = parse_timeline(html)
    print(f"Portalda {len(listings)} ilan")
    state = load_state()
    if not listings and not a.sayfa and not a.kuru:
        # Portal açıldı ama sayfasında tek ilan yok: sayfanın yazılışı değişmiş ya da yarım gelmiştir. Sessiz kalırsa yeni ilanlar günlerce
        # okunmazdı (2026-12-26); açılmayan portal gibi sayılır, sürerse GitHub e-posta atar (okuma-saglik.yml).
        print("Portal sayfasında ilan bulunamadı: bu çalıştırmada ilan okunamadı")
        health(state, False, "kamuilan portalının sayfasında ilan bulunamadı (sayfa değişmiş olabilir)")
        save_state(state)
        write_health(state)
        return
    if not a.sayfa and not a.kuru:
        # Önce bilinen durumla; okuma bitince (run) son durumla bir kez daha yazılır.
        write_portal(listings, state)
    if a.kuru:
        submit(None, state, listings, dry=True)
        return
    key_file = Path.home() / ".kadrokpss" / "anthropic_api_key.txt"
    raw = os.environ.get("ANTHROPIC_API_KEY") or (key_file.read_text(encoding="utf-8") if key_file.exists() else "")
    # Only the key itself: a file or secret may hold more pasted text (2026-11-23 a "curl" example under the key
    # made the header illegal, the run failed and the error printed the key into the log).
    m = KEY.search(raw)
    if not m:
        print("ANTHROPIC_API_KEY yok: hiçbir şey okunmadı")
        if not a.sayfa:
            health(state, False, "Claude API anahtarı bulunamadı (~/.kadrokpss/anthropic_api_key.txt)")
            save_state(state)
            write_portal(listings, state)  # okuma "bozuk"sa okunmamış ilanlar "okunmayacak" olur (ai_status)
            write_health(state)
        return
    os.environ["ANTHROPIC_API_KEY"] = m.group(0)
    import anthropic
    client = anthropic.Anthropic(api_key=m.group(0), max_retries=6)
    try:
        run(client, state, listings, a.bekle, portal=not a.sayfa)
        dictionary_pass(state)
        if not a.sayfa:
            rule_pass(client, state, listings)
    except Exception as e:  # the message never carries the key
        print("Okuma yarıda kaldı:", KEY.sub("[ANAHTAR]", f"{type(e).__name__}: {e}")[:300])
        health(state, False, f"okuma yarıda kaldı: {type(e).__name__}: {e}")
        save_state(state)
        if not a.sayfa:
            write_portal(listings, state)
            write_health(state)
        sys.exit(1)


def dictionary_pass(state: dict) -> list:
    """Sözlük kuralı (sozluk.py, 2026-12-17): okumaların bölüm adları telefonun sözlüğüne çevrilir; değişen okuma yeni
    read_at alır, ai/liste.json yeniden yazılır. Kuralın hatası okumayı ve yüklemeyi durdurmaz. Değişenlerin kimlikleri."""
    try:
        import sozluk
        changed = sozluk.sweep()
    except Exception as e:  # noqa: BLE001
        print(f"Sözlük kuralı çalışmadı: {clean(f'{type(e).__name__}: {e}')[:160]}")
        return []
    if changed:
        save_state(state)
        print(f"Sözlük: {len(changed)} okuma telefonun kelimelerine çevrildi")
    return changed


def rule_pass(client, state: dict, listings: list) -> bool:
    """Kural dili (kural_is.py, 2026-12-25): ilanın şartları ikinci, bağımsız okumayla kural olarak yazılır ve okumaya bağlanır;
    kural.KURAL kapalıyken hiçbir şey yapmaz. Hatası okumayı ve yüklemeyi durdurmaz. Okuma dosyası değiştiyse True."""
    try:
        import kural_is
        changed = kural_is.step(client, listings, state["listings"])
    except Exception as e:  # noqa: BLE001
        print(f"Kural işi çalışmadı: {KEY.sub('[ANAHTAR]', clean(f'{type(e).__name__}: {e}'))[:160]}")
        return False
    if changed:
        save_state(state)
    return changed


def unblock(client, state: dict) -> None:
    """Sırada takılmış paketleri iptal ettirir (sira.py); dönen ilanları submit öteki sıraya gönderir."""
    sira.unblock(client, state, QUEUES, sira.LATE, lambda: collect(client, state, quiet=True), lambda: save_state(state),
                 lambda p: state["spent"].get(month(), 0.0) < MONTHLY_LIMIT_USD)


def run(client, state: dict, listings: list, wait_minutes: int, portal: bool = True) -> None:
    global _run_failures
    _run_failures = 0
    waiting = {i for p in state["pending"] for i in p["ids"]}
    for l in listings:
        # Bozuk durumdan kurtarılan paketin (lost_batches) ilan kaydı yoktur: okuması kurumsuz, başlıksız yazılmasın.
        if l["id"] in waiting and not state["listings"].get(l["id"], {}).get("title"):
            state["listings"].setdefault(l["id"], {}).update({"institution": l["institution"], "title": l["title"], "range": l["range"], "seen": today()})
    kredi.mark(state)
    collect(client, state)
    unblock(client, state)
    before = {p.get("batch") for p in state["pending"]}
    submit(client, state, listings, dry=False)
    # Yalnız bu çalıştırmada gönderilen iş beklenir, çoğu birkaç dakikada biter. Önceki çalıştırmadan kalan (Claude'da takılmış) iş
    # beklenirken her çalıştırma sonuna kadar durur, o arada açılan ilan görülmezdi (2026-12-26); o iş her çalıştırmanın başında toplanır.
    mine, packets, moved = {p.get("batch") for p in state["pending"]} - before, list(state["pending"]), set()
    for p in packets:
        p.pop("donen", None)  # önceki çalıştırmada dönenler: yukarıdaki submit onlara baktı
    deadline = time.time() + wait_minutes * 60
    while any(p.get("batch") in mine for p in state["pending"]) and time.time() < deadline:
        time.sleep(30)
        collect(client, state, quiet=True)
        unblock(client, state)
        back = {lid for p in packets for lid in p.get("donen", [])} - moved
        if back:
            # Sıra bu çalıştırmada tıkandı (2026-12-30): ilanlar beklemeden öteki sıraya. Her ilan çalıştırmada bir kez taşınır.
            moved |= back
            before = {p.get("batch") for p in state["pending"]}
            try:
                submit(client, state, [l for l in listings if l["id"] in back], dry=False)
            except Exception as e:  # noqa: BLE001 - portal o an kapalıysa sonraki çalıştırma gönderir; gelen okumalar bu çalıştırmada yayımlansın
                print(f"Öteki sıraya şimdi gönderilemedi: {clean(f'{type(e).__name__}: {e}')[:160]}")
            mine |= {p.get("batch") for p in state["pending"]} - before
            deadline = time.time() + sira.LATE * 60
    if portal:
        try:
            round_sweep(listings)  # tur dosyası okumadan sonra gelmiş olabilir (bkz. ROUND_COPY)
        except Exception as e:  # noqa: BLE001 - kuralın hatası okumayı ve yüklemeyi durdurmaz
            print(f"ÖSYM tur kuralı çalışmadı: {clean(f'{type(e).__name__}: {e}')[:160]}")
    if any(p.get("ids") for p in state["pending"]):  # iptali sürüyor, ilanları öteki sırada olan paket beklenmez
        print("Toplu iş henüz bitmedi; sonuçlar bir sonraki çalıştırmada toplanacak")
    elif portal and listings and not _run_failures and (state.get("saglik") or {}).get("hatali"):
        # Portal açıldı, bekleyen toplu iş ve bu çalıştırmada hata yok: okuma yolu sağlam. Yeni ilan gelmese de sağlık
        # "iyi"ye döner (2026-12-15, Neon 25: kısa bir portal kesintisinden sonra günlerce "bozuk" kalıyordu).
        health(state, True, read=False)
    prune(state, {l["id"] for l in listings})
    save_state(state)
    if portal:
        write_portal(listings, state)
        write_health(state, extension_warnings(listings))
        note_health("sira", sira.report(state, QUEUES))
        note_health("kredi", kredi.report(state))
    print(f"Bu ay harcanan: {state['spent'].get(month(), 0.0):.2f} $")


if __name__ == "__main__":
    main()
