"""İŞKUR e-Şube kamu işçi ilanlarını Mac'te okur ve ai/iskur/liste.json olarak yayımlar (2026-12-18).

Telefonlar (Android ve iPhone uygulaması) önce bu dosyayı indirir (~50 KB, sıkıştırılmış), İŞKUR'u kendileri yalnızca dosya
yoksa, eskiyse ya da bozuksa okur (5-6 MB). İŞKUR sayfasını yine değiştirirse düzeltme burada yapılır, uygulama
güncellemesi gerekmez. Ayrıştırma uygulamalardaki IskurParser'ın birebir karşılığıdır (Android
app/.../data/IskurRepository.kt, iPhone kmp/core/.../data/Iskur.kt); iki taraftaki uyum testi (IskurMacParityTest) aynı
kaydedilmiş sayfalarla bunu dener.

Her çalıştırma (yapay_zeka.sh içinde, okuma ve denetimden sonra, 15 dakikada bir):
  1. Hafif kontrol: arama sayfası + kamu araması (1. sayfa, "Toplam Kayıt"), kayıtlı listeyle karşılaştırılır.
  2. Toplam ya da 1. sayfadaki ilanlar değiştiyse veya son tam okuma 6 saatten eskiyse bütün sayfalar okunur.
  3. Sayfası (ayrıntısı) henüz okunmamış ilanların sayfaları okunur, en çok 40, son günü yakın olan önce.
Okunmuş ayrıntılar ilan numarasıyla saklanır, yeniden okunmaz. İstekler sırayla ve 0,7 sn arayla gider.

Hiçbir hata dışarı taşmaz (çıkış kodu hep 0): bu betik okuma işinin içinde çalışır ve onu asla durdurmamalı. Okuma
başarısızsa önceki liste.json olduğu gibi kalır, neden ai/iskur/saglik.json'a yazılır.

Çalıştırma: python -I iskur/oku.py [--sure 180] [--yeniden]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I ile çalışır: uygunluk.py buradan bulunur
OUT = ROOT / "ai" / "iskur"
LISTE = OUT / "liste.json"
SAGLIK = OUT / "saglik.json"

ESUBE = "https://esube.iskur.gov.tr"
KAMU_SEARCH = ESUBE + "/Istihdam/AcikIsIlanAra.aspx"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36 KadroKPSS"

V = 1
MAX_PAGES = 150         # telefonun kendi okuması 20 sayfada durur (IskurParser.MAX_PAGES); Mac toplu alımda (binlerce ilan) da okur
PACE = 0.7              # saniye, IskurRepository PACE_MS
FULL_READ_HOURS = 6     # bu kadar saatte bir, hafif kontrol ne derse desin, bütün liste
RETRY_MINUTES = 30      # listedeki ilan sayısı e-Şube'nin sayısını tutmuyorsa bütün liste bu kadar dakika sonra yeniden okunur
MAX_DETAILS = 80        # bir çalıştırmada en çok bu kadar ilan sayfası (süre biterse kalanı sonraki çalıştırmada)
PULSE_HOURS = 2         # saglik.json en az bu kadar saatte bir yazılır (nabız)
SAVE_EVERY = 10         # ilan sayfası okunurken liste bu kadar sayfada bir kaydedilir

# Mac'e özel ilan ayrıntıları (2026-12-19): telefonların bilmediği alanlar liste.json'a yazılmaz (iki uygulamadaki
# IskurMacParityTest "Mac yalnızca telefonun alan adlarını yazar" der), ayrinti.json'da ilan numarasıyla saklanır.
#   experienceMonths  ilan sayfasının "meslekte deneyim süresi" alanı, ay olarak (yıl × 12 + ay); aranmıyorsa yok
#   programs          ilan sayfasının "öğrenim / bölüm" tablosu, sayfadaki sırayla, tekrarsız: [{"level": "Lisans", "name":
#                     "İŞLETME"}, …] (düzey o satırda yoksa ""); tablo yoksa yok
#   detailVersion     sayfayı okuyan ayrıştırıcının sürümü; DETAIL_V'den eskiyse sayfa bir kez yeniden okunur (sayfa
#                     okunana kadar saklanan ayrıntılar yerinde kalır; normal sıra ve MAX_DETAILS sınırıyla)
AYRINTI = OUT / "ayrinti.json"
DETAIL_V = 3            # 1: deneyim alanı okunmadan (2026-12-18), 2: deneyim süresiyle, 3: bölüm tablosuyla (2026-12-19)
MAC_ONLY = ("experienceMonths", "programs", "detailVersion")

# Java'nın \d ve \s'i yalnızca ASCII'dir (Kotlin Regex); Python'unkiler Unicode. Aynı olsun diye açık yazılır.
D = "[0-9]"
S = "[ \t\n\x0b\f\r]"


# ---------------------------------------------------------------- Jsoup'un text()'i

# Jsoup'un blok etiketleri (Tag.blockTags) ve blok olup satır içi biçimlenenler (formatAsInlineTags); Ksoup aynısı.
_BLOCK = set("""html head body frameset script noscript style meta link title frame noframes section nav aside hgroup header
footer p h1 h2 h3 h4 h5 h6 ul ol pre div blockquote hr address figure figcaption form fieldset ins del dl dt dd li table
caption thead tfoot tbody colgroup col tr th td video audio canvas details menu plaintext template article main svg math
center dir applet marquee listing""".split())
_FORMAT_INLINE = set("title a p h1 h2 h3 h4 h5 h6 pre address li th td script style ins del s button".split())
_INLINE = set("""object base font tt i b u big small em strong dfn code samp kbd var cite abbr time acronym mark ruby rt rp rtc
a img br wbr map q sub sup bdo iframe embed span input select textarea label optgroup option legend datalist keygen output
progress meter area param source track summary command device basefont bgsound menuitem data bdi s strike nobr rb text mi mo
msup mn mtext""".split())
_PRESERVE = {"pre", "plaintext", "title", "textarea"}


def _format_as_block(name: str) -> bool:
    if name in _BLOCK:
        return name not in _FORMAT_INLINE
    return name not in _INLINE  # bilinmeyen etiket: Jsoup'ta formatAsBlock varsayılanı


def _is_text(node) -> bool:
    from bs4 import NavigableString, Comment, Declaration, Doctype, ProcessingInstruction
    from bs4.element import Script, Stylesheet, TemplateString
    if not isinstance(node, NavigableString):
        return False
    return not isinstance(node, (Comment, Declaration, Doctype, ProcessingInstruction, Script, Stylesheet, TemplateString))


def _preserve(node) -> bool:
    p = node.parent
    for _ in range(6):
        if p is None or getattr(p, "name", None) is None:
            return False
        if p.name in _PRESERVE:
            return True
        p = p.parent
    return False


def text(el) -> str:
    """Element.text() of Jsoup: whitespace (and the no-break space) collapsed, a space at <br> and around block elements,
    no comments or scripts, trimmed. Both apps read every field through it."""
    from bs4 import Tag
    out: list = []

    def last_ws() -> bool:
        return bool(out) and out[-1].endswith(" ")

    def add_text(node) -> None:
        s = str(node)
        if _preserve(node):
            if s:
                out.append(s)
            return
        strip_leading = last_ws()
        last_white = reached = False
        buf = []
        for ch in s:
            if ch in " \t\n\f\r\u00a0":
                if (strip_leading and not reached) or last_white:
                    continue
                buf.append(" ")
                last_white = True
            elif ch not in "\u200b\u00ad":
                buf.append(ch)
                last_white = False
                reached = True
        if buf:
            out.append("".join(buf))

    def walk(node) -> None:
        for child in node.children:
            if isinstance(child, Tag):
                name = child.name
                if out and (name in _BLOCK or name == "br") and not last_ws():
                    out.append(" ")
                walk(child)
                nxt = child.next_sibling
                if name in _BLOCK and (_is_text(nxt) or (isinstance(nxt, Tag) and not _format_as_block(nxt.name))) and not last_ws():
                    out.append(" ")
            elif _is_text(child):
                add_text(child)

    walk(el)
    return re.sub(r"^[\x00-\x20]+|[\x00-\x20]+$", "", "".join(out))


def to_int(s):
    """Kotlin's toIntOrNull: an optional sign and digits that fit in an Int."""
    if s is None or not re.fullmatch(r"[+-]?[0-9]+", s):
        return None
    v = int(s)
    return v if -2**31 <= v < 2**31 else None


def kt_trim(s: str) -> str:
    """Kotlin's String.trim(): Char.isWhitespace at both ends."""
    return s.strip()


def parse(html: str):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html, "html.parser")


def _ends(tag: str, suffix: str) -> str:
    return f'{tag}[id$="{suffix}"]'


# ---------------------------------------------------------------- IskurParser'ın karşılığı

def fold(s: str) -> str:
    """TrText.fold: Türkçe küçük harf, sonra harf işaretleri atılır."""
    s = s.replace("İ", "i").replace("I", "ı").lower()
    for a, b in (("ç", "c"), ("ğ", "g"), ("ı", "i"), ("ö", "o"), ("ş", "s"), ("ü", "u"), ("â", "a"), ("î", "i"), ("û", "u")):
        s = s.replace(a, b)
    return s


def iso_date(t: str | None) -> str | None:
    """"6.10.2026" → "2026-10-06"; olmayan tarih ("31.02.2026") None."""
    if t is None:
        return None
    m = re.search(rf"({D}{{1,2}})[./]({D}{{1,2}})[./]({D}{{4}})", t)
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    except ValueError:
        return None


def detail_key(address: str) -> str:
    m = re.search(r"[?&]uiID=([^&#']+)", address)
    if not m:
        return ""
    raw = m.group(1)
    if not re.fullmatch(r"[A-Za-z0-9%._~+/=-]+", raw):
        return ""
    return raw.replace("+", "%2B").replace("/", "%2F").replace("=", "%3D")


def new_job(**kw) -> dict:
    j = {"id": "", "occupation": "", "employer": "", "period": "", "workType": "", "openings": None, "scope": "", "il": "",
         "ilce": "", "deadline": None, "minEducation": None, "maxEducation": None, "method": "UNKNOWN", "scoreType": None,
         "specialTerms": None, "detailLoaded": False, "detailKey": "",
         "kind": None, "reading": None, "kodlu": None, "kod": None,  # bu dördü: uygunluk.py (kapalıyken hep boş, yazılmaz)
         "experienceMonths": None, "programs": None, "detailVersion": None}  # Mac'e özel (MAC_ONLY): liste.json'a değil ayrinti.json'a
    j.update(kw)
    return j


def _job(row) -> dict | None:
    link = row.select_one('a[onclick*="PopupJobDetails"]')
    if link is None:
        return None
    m = re.search(r"PopupJobDetails\('([^']*)'", link.get("onclick", ""))
    first = m.group(1) if m else ""
    number = re.compile(f"{D}+")
    if number.fullmatch(first):
        id_ = first
    else:
        m2 = re.search(f"flag_({D}+)$", link.get("id", ""))
        id_ = m2.group(1) if m2 else None
        if id_ is None:
            id_ = next((kt_trim(text(a)) for a in row.select('a[href*="PopupJobDetails"]') if number.fullmatch(kt_trim(text(a)))), None)
        if id_ is None:
            return None
    key = first if number.fullmatch(first) else detail_key(first)

    def span(suffix: str) -> str:
        e = row.select_one(_ends("span", suffix))
        return kt_trim(text(e)) if e is not None else ""

    place = span("ctlCalismaYeriDL")
    where = re.search(rf"Çalışma Yeri:{S}*([^/)]+)/?{S}*([^)]*)\)", place)
    om = re.search(rf"({D}+){S}*Açık Pozisyon", text(row))
    return new_job(
        id=id_,
        occupation=kt_trim(text(link)),
        employer=span("ctlIsverenDL"),
        period=span("ctlCalismaPeriyotDL"),
        workType=span("ctlCalismaSekliDL"),
        openings=to_int(om.group(1)) if om else None,
        scope=kt_trim(place.split("(", 1)[0]),
        il=kt_trim(where.group(1)) if where else "",
        ilce=kt_trim(where.group(2)) if where else "",
        deadline=iso_date(span("ctlSonBasvuruTarihi")),
        detailKey=key,
    )


def jobs(doc) -> list[dict]:
    grid = doc.select_one(_ends("table", "ctlGridAcikIslerListeDetail"))
    if grid is None:
        return []
    seen, out = set(), []
    for row in grid.select("tr"):
        j = _job(row)
        if j is not None and j["id"] not in seen:
            seen.add(j["id"])
            out.append(j)
    return out


def pager(doc) -> dict | None:
    box = doc.select_one(_ends("input", "ctlDataPagerDetay_txtCurrentPage"))
    if box is None:
        return None
    t = text(box.parent) if box.parent is not None else ""
    a = doc.select_one('a[id$="ctlDataPagerDetay_btnNext"][href]')
    nxt = None
    if a is not None and "aspnetdisabled" not in [c.lower() for c in (a.get("class") or [])]:
        m = re.search(r"__doPostBack\('([^']+)'", a.get("href", ""))
        nxt = m.group(1) if m else None

    def num(pattern: str):
        m = re.search(pattern, t)
        return to_int(m.group(1)) if m else None

    page = kt_trim(box.get("value", ""))
    return {
        "page": to_int(page),
        "pages": num(rf"/{S}*({D}+)"),
        "total": num(rf"Toplam Kayıt:{S}*({D}+)"),
        "next": nxt,
    }


def first_page(doc) -> dict:
    p = pager(doc)
    complete = p is None or p["next"] is None or (p["pages"] is not None and p["pages"] <= 1)
    return {"jobs": jobs(doc), "complete": complete, "total": p["total"] if p else None}


def kamu_pages(first, next_page, time_left=lambda: 1e9) -> dict:
    """IskurParser.kamuPages: bütün sayfalar, "Sonraki Sayfa" ile. Sayfa sayısında, MAX_PAGES'te, yeni ilan getirmeyen
    ya da açılamayan sayfada durur; complete yalnızca son sayfaya varınca. time_left: süre biterse eksik döner."""
    found: dict = {}
    total = (pager(first) or {}).get("total")

    def add(page) -> int:
        n = 0
        for j in jobs(page):
            if j["id"] not in found:
                found[j["id"]] = j
                n += 1
        return n

    def done(complete: bool) -> dict:
        return {"jobs": list(found.values()), "complete": complete, "total": total}

    add(first)
    page, read = first, 1
    while True:
        p = pager(page)
        if p is None:
            return done(True)
        target = p["next"]
        if target is None or (p["pages"] is not None and read >= p["pages"]):
            return done(True)
        if read >= MAX_PAGES or time_left() <= 0:
            return done(False)
        try:
            page = next_page(page, target)
        except Exception:  # noqa: BLE001 - açılamayan sayfa okumayı keser, okunanlar kalır
            return done(False)
        if add(page) == 0:
            return done(False)
        read += 1


def short(read: dict) -> bool:
    """Okunan ilan e-Şube'nin kendi sayısından az: sayfalar okunurken liste kaymış."""
    return read["total"] is not None and len(read["jobs"]) < read["total"]


def method(terms: str) -> str:
    t = fold(terms)
    if re.search(r"kpss.{0,60}(puan|sira)|puan sira.{0,40}kpss", t) and "kura ve kurum sinavina tabi" not in t:
        return "KPSS"
    if "kura ve kurum sinavina tabi" in t or "noter kura" in t or "noter huzurunda" in t:
        return "LOTTERY"
    if "kpss" in t:
        return "KPSS"
    if "sinav" in t or "mulakat" in t:
        return "OTHER"
    return "UNKNOWN"


def score_type(terms: str) -> str | None:
    m = re.search(rf"\bKPSS{S}*[-–]?{S}*(P{S}?{D}{{1,3}})\b|\b(P(?:3|93|94)){S}*puan", terms, re.IGNORECASE)
    if not m:
        return None
    return (m.group(1) or m.group(2)).upper().replace(" ", "")


def _char_eq(a: str, b: str) -> bool:
    """Kotlin's Char.equals(ignoreCase = true): the same, or the same in upper case, or in lower case (one char each)."""
    if a == b:
        return True

    def up(c):
        u = c.upper()
        return u if len(u) == 1 else c

    def low(c):
        if c == "İ":
            return "i"
        lo = c.lower()
        return lo if len(lo) == 1 else c

    return up(a) == up(b) or low(up(a)) == low(up(b))


def _index_ignore_case(s: str, sub: str) -> int:
    n, m = len(s), len(sub)
    for i in range(0, n - m + 1):
        if all(_char_eq(s[i + k], sub[k]) for k in range(m)):
            return i
    return -1


def special_terms(terms: str) -> str | None:
    marker = "yasal işlem yapma hakları saklıdır."
    i = _index_ignore_case(terms, marker)
    own = terms[i + len(marker):] if i >= 0 else terms
    own = kt_trim(own)
    return own if len(own) > 3 else None


def experience(doc) -> int | None:
    """Meslekte deneyim süresi, ay olarak: her meslek satırında "<span …ctlMeslekDeneyimSuresiLabel>5</span> Yıl" ve
    "<span …ctlMeslekDeneyimSuresiLabelAy></span>" (ay); boş ya da sayısız ("aranmıyor") alan 0 sayılır. Birden çok meslekte
    en uzunu. Hiç deneyim aranmıyorsa (ya da akla yatmayan bir değer, 50 yıldan uzun) None."""
    def num(e) -> int:
        m = re.search(f"{D}+", text(e)) if e is not None else None
        return int(m.group(0)) if m else 0
    best = 0
    for y in doc.select(_ends("span", "ctlMeslekDeneyimSuresiLabel")):
        row = y.find_parent("tr") or y.parent
        ay = row.select_one(_ends("span", "ctlMeslekDeneyimSuresiLabelAy")) if row is not None else None
        best = max(best, num(y) * 12 + num(ay))
    return best if 0 < best <= 600 else None


def programs(doc) -> list | None:
    """Aranan öğrenim ve bölümler: her tablo satırında "<span …ctlGenelBolumAdiLabel>İŞLETME</span>" ve aynı satırda
    "<span …ctlGenelOgrenimSeviyesiLabel>Lisans</span>". Sayfadaki sırayla, tekrarsız; bölüm adı boş satır atlanır, düzeyi
    olmayan satırın düzeyi "". Hiç bölüm yoksa None."""
    out: list = []
    for b in doc.select(_ends("span", "ctlGenelBolumAdiLabel")):
        name = " ".join(text(b).split())
        if not name:
            continue
        row = b.find_parent("tr") or b.parent
        lv = row.select_one(_ends("span", "ctlGenelOgrenimSeviyesiLabel")) if row is not None else None
        rec = {"level": " ".join(text(lv).split()) if lv is not None else "", "name": name}
        if rec not in out:
            out.append(rec)
    return out or None


def detail(job: dict, doc) -> dict:
    """IskurParser.detail: ilanın kendi sayfasındaki alanlar (telefonla birebir; Mac'e özel alanlar mac_detail'de)."""
    def span(suffix: str) -> str | None:
        e = doc.select_one(_ends("span", suffix))
        v = kt_trim(text(e)) if e is not None else ""
        return v or None

    terms = span("ctlGenelSartlar") or ""
    occ = ", ".join(kt_trim(text(e)) for e in doc.select(_ends("span", "ctlMeslekLabel")))
    j = dict(job)
    j.update(
        occupation=occ if occ.strip() else job["occupation"],
        minEducation=span("ctlOgrenimAsgari"),
        maxEducation=span("ctlOgrenimAzami"),
        method=method(terms),
        scoreType=score_type(terms),
        specialTerms=special_terms(terms),
        detailLoaded=True,
    )
    return j


def mac_detail(job: dict, doc) -> dict:
    """detail + Mac'e özel alanlar (MAC_ONLY): pipeline sayfayı bununla okur."""
    j = detail(job, doc)
    j.update(experienceMonths=experience(doc), programs=programs(doc), detailVersion=DETAIL_V)
    return j


def stale(j: dict) -> bool:
    """Sayfası okunmuş ama eski bir ayrıştırıcıyla (DETAIL_V'den önce): bir kez yeniden okunur."""
    return bool(j.get("detailLoaded")) and (j.get("detailVersion") or 1) < DETAIL_V


def is_job_page(doc) -> bool:
    """İlanın kendi sayfası mı (hata ya da arama sayfası değil): Mac boş bir sayfayı "okundu" diye saklamasın."""
    return any(doc.select_one(_ends("span", s)) is not None for s in ("ctlGenelSartlar", "ctlMeslekLabel", "ctlOgrenimAsgari"))


def detail_url(key: str) -> str:
    return f"{ESUBE}/Istihdam/AcikIsIlanDetay.aspx?uiID={key}&isyeriTuru=Kamu"


# ---------------------------------------------------------------- e-Şube oturumu

class Site:
    """Bir tarayıcı ziyareti gibi tek oturum (çerezler), sırayla ve aralıklı istekler. traffic: ağda giden ve gelen bayt."""

    def __init__(self, timeout: float = 40.0):
        import httpx
        self.http = httpx.Client(headers={"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"}, timeout=timeout,
                                 follow_redirects=True)
        self.traffic = 0
        self.requests = 0

    def close(self):
        self.http.close()

    def _done(self, r):
        r.read()
        self.requests += 1
        self.traffic += (r.num_bytes_downloaded or 0) + len(r.request.content or b"")
        if r.status_code >= 400:
            raise IOError(f"HTTP {r.status_code}")
        return parse(r.text)

    def get(self, url: str):
        return self._done(self.http.get(url))

    def post_back(self, url: str, page, extra: dict):
        """ASP.NET WebForms sayfasını tarayıcı gibi gönderir: sayfanın bütün alanları + extra."""
        fields: dict = {}
        for i in page.select("input[name]"):
            t = (i.get("type") or "").lower()
            if t in ("hidden", "text", ""):
                fields[i["name"]] = i.get("value", "")
            elif t in ("radio", "checkbox"):
                if i.has_attr("checked"):
                    fields[i["name"]] = i.get("value", "") or "on"
        for s in page.select("select[name]"):
            o = s.select_one("option[selected]") or s.select_one("option")
            fields[s["name"]] = o.get("value", "") if o is not None else ""
        fields.update(extra)
        return self._done(self.http.post(url, data=fields, headers={"Referer": url, "Origin": ESUBE}))

    def search_kamu(self, extra: dict | None = None):
        page = self.get(KAMU_SEARCH)
        time.sleep(PACE)
        result = self.post_back(KAMU_SEARCH, page, {
            **(extra or {}),
            "ctl04$IsyeriTuruRadios": "kamuRadio",
            "__EVENTTARGET": "ctl04$ctlAcikIsPageCommand$CommandItem_Search",
            "__EVENTARGUMENT": "",
        })
        if result.select_one(_ends("table", "ctlGridAcikIslerListeDetail")) is None and \
                result.select_one('[id$="ctlAcikIsPageCommand_CommandItem_Search"]') is None:
            raise IOError("beklenmeyen sayfa yanıtı")
        return result

    def next_page(self, shown, target: str):
        time.sleep(PACE)
        return self.post_back(KAMU_SEARCH, shown, {"__EVENTTARGET": target, "__EVENTARGUMENT": ""})


# ---------------------------------------------------------------- dosyalar

def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def hour(t: dt.datetime) -> str:
    return iso(t.replace(minute=0, second=0, microsecond=0))


def parse_iso(s) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else None
    except ValueError:
        return None


def write_atomic(path: Path, data: str) -> None:
    """Yarım dosya kalmaz: aynı klasörde geçici dosya (.*.tmp, .gitignore'da), fsync, os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data.encode("utf-8"))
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


def out_job(j: dict) -> dict:
    """Yayımlanan ilan: uygulamaların IskurJob alanları, boş (null) olanlar yazılmaz; firstSeen telefonun kendisinindir."""
    return {k: v for k, v in j.items() if v is not None and k != "firstSeen" and k not in MAC_ONLY}


def dumps_list(doc: dict) -> str:
    """Anahtarlar sıralı, her ilan tek satırda, ilanlar numara sırasında: git farkları küçük kalır."""
    head = {k: v for k, v in doc.items() if k != "jobs"}
    lines = ["{"]
    keys = sorted(list(head) + ["jobs"])
    for n, k in enumerate(keys):
        comma = "," if n < len(keys) - 1 else ""
        if k == "jobs":
            items = [json.dumps(out_job(j), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                     for j in sorted(doc["jobs"], key=lambda x: x["id"])]
            lines.append('"jobs": [')
            lines.extend(s + ("," if i < len(items) - 1 else "") for i, s in enumerate(items))
            lines.append("]" + comma)
        else:
            lines.append(f"{json.dumps(k)}: {json.dumps(head[k], ensure_ascii=False)}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def load_json(path: Path):
    try:
        v = json.loads(path.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def load_list() -> dict | None:
    v = load_json(LISTE)
    if not v or v.get("v") != V or not isinstance(v.get("jobs"), list):
        return None
    side = load_side()
    allowed = [k for k in new_job() if k not in MAC_ONLY]
    jl = [new_job(**{k: x[k] for k in x if k in allowed}) for x in v["jobs"] if isinstance(x, dict) and x.get("id")]
    for j in jl:
        if j["detailLoaded"]:
            j.update(side.get(j["id"]) or {})
    v["jobs"] = jl
    return v


def load_side() -> dict:
    """ayrinti.json: {ilan no: {MAC_ONLY alanları}}; yoksa ya da bozuksa boş (o zaman okunmuş sayfalar bir kez yeniden okunur)."""
    v = load_json(AYRINTI) or {}
    jobs = v.get("jobs") if v.get("v") == 1 else None
    out = {}
    for i, x in (jobs or {}).items() if isinstance(jobs, dict) else ():
        if not isinstance(x, dict):
            continue
        rec = {}
        if isinstance(x.get("detailVersion"), int) and not isinstance(x.get("detailVersion"), bool):
            rec["detailVersion"] = x["detailVersion"]
        if isinstance(x.get("experienceMonths"), int) and not isinstance(x.get("experienceMonths"), bool) and x["experienceMonths"] > 0:
            rec["experienceMonths"] = x["experienceMonths"]
        ps = x.get("programs")
        if isinstance(ps, list) and ps and all(isinstance(p, dict) and set(p) == {"level", "name"} and isinstance(p["level"], str)
                                               and isinstance(p["name"], str) and p["name"].strip() for p in ps):
            rec["programs"] = [{"level": p["level"], "name": p["name"]} for p in ps]
        if rec:
            out[i] = rec
    return out


def dumps_side(jobs: list) -> str:
    """Sayfası okunmuş ilanların Mac'e özel alanları, numara sırasında, ilan başına bir satır."""
    rows = []
    for j in sorted(jobs, key=lambda x: x["id"]):
        rec = {k: j.get(k) for k in MAC_ONLY if j.get(k) is not None}
        if j.get("detailLoaded") and rec:
            rows.append(f"{json.dumps(j['id'])}: {json.dumps(rec, ensure_ascii=False, sort_keys=True, separators=(',', ':'))}")
    body = ",\n".join(rows)
    return '{"v": 1, "jobs": {\n' + body + ("\n" if rows else "") + "}}\n"


def same_jobs(a: list, b: list) -> bool:
    def canon(js):
        return sorted(json.dumps(out_job(j), ensure_ascii=False, sort_keys=True) for j in js)
    return canon(a) == canon(b)


def keep_details(listed: list, prev: list) -> list:
    """IskurParser.merge gibi: sayfası okunmuş ilan saklanan haliyle, listenin son günü, kişi sayısı ve anahtarıyla."""
    known = {j["id"]: j for j in prev if j.get("detailLoaded")}
    out = []
    for j in listed:
        old = known.get(j["id"])
        if old is None:
            out.append(j)
        else:
            k = dict(old)
            k["deadline"] = j["deadline"] if j["deadline"] is not None else old.get("deadline")
            k["openings"] = j["openings"] if j["openings"] is not None else old.get("openings")
            k["detailKey"] = j["detailKey"] or old.get("detailKey", "")
            out.append(k)
    return out


def needs_full(prev: dict | None, last_full: dt.datetime | None, first: dict, now: dt.datetime) -> bool:
    if prev is None or not prev.get("complete") or last_full is None:
        return True
    age = (now - last_full).total_seconds()
    if age >= FULL_READ_HOURS * 3600 or age < 0 or first["complete"]:
        return True
    if first["total"] is None or first["total"] != prev.get("total"):
        return True
    known = {j["id"] for j in prev["jobs"]}
    if any(j["id"] not in known for j in first["jobs"]):
        return True
    if len(prev["jobs"]) != first["total"] and age >= RETRY_MINUTES * 60:
        return True
    return any(not j.get("detailKey") for j in prev["jobs"])


def clean_error(e) -> str:
    s = f"{type(e).__name__}: {e}" if isinstance(e, BaseException) else str(e)
    return re.sub(r"\s+", " ", s).strip()[:300]


def write_health(ok: bool, error: str, last_full: dt.datetime | None, now: dt.datetime) -> None:
    """saglik.json yalnızca durum, hata ya da son tam okuma değişince veya nabız PULSE_HOURS'tan eskiyse yazılır."""
    old = load_json(SAGLIK) or {}
    durum = "iyi" if ok else "hata"
    start = "" if ok else (old.get("hata_baslangici") if old.get("durum") == "hata" and old.get("hata_baslangici") else iso(now))
    rec = {"durum": durum, "hata": "" if ok else error, "hata_baslangici": start,
           "son_tam_okuma": iso(last_full) if last_full else old.get("son_tam_okuma", ""), "nabiz": iso(now)}
    pulse = parse_iso(old.get("nabiz"))
    fresh = pulse is not None and 0 <= (now - pulse).total_seconds() < PULSE_HOURS * 3600
    if fresh and all(old.get(k) == rec[k] for k in ("durum", "hata", "hata_baslangici", "son_tam_okuma")):
        return
    write_atomic(SAGLIK, json.dumps(rec, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def ek_side() -> Path:
    """Resmî ilandan eklenen ilanların e-Şube'deki kendi kayıtları (ek.kept)."""
    return LISTE.with_name("ek-sayfa.json")


def shut(raw: dict | None, prev: dict | None, now: dt.datetime) -> None:
    """e-Şube kapalıyken: açık resmî ilan ekleri son iyi listeyle yayımlanır (ek.py). Ek yoksa liste olduğu gibi kalır."""
    import ek
    d = ek.outage(raw, prev, parse_iso((load_json(SAGLIK) or {}).get("hata_baslangici")), now, hour, load_json(ek_side()))
    if d is None:
        return
    d["changed"] = iso(now) if not same_jobs(d["jobs"], raw["jobs"]) else (raw.get("changed") or iso(now))
    text_ = dumps_list(d)
    if LISTE.read_text(encoding="utf-8") != text_:
        write_atomic(LISTE, text_)


# ---------------------------------------------------------------- çalıştırma

class TimeUp(Exception):
    pass


def run(limit: float, again: bool = False, site_factory=Site, clock=now_utc, log=print) -> dict:
    """Bir kontrol. Sonucu döner (testler ve kayıt için): {"ok", "full", "jobs", "details", "requests", "bytes", "error"}."""
    t0 = time.monotonic()
    left = lambda: limit - (time.monotonic() - t0)  # noqa: E731
    now = clock()
    import ek
    raw = load_list()
    prev = ek.without(raw, new_job, load_json(ek_side()))  # resmî ilandan eklenen ilanlar okuyucunun durumuna girmez (ek.py)
    health = load_json(SAGLIK) or {}
    last_full = parse_iso(health.get("son_tam_okuma"))
    if again and prev is not None:
        prev["jobs"] = [new_job(**{k: j[k] for k in ("id", "occupation", "employer", "period", "workType", "openings", "scope",
                                                       "il", "ilce", "deadline", "detailKey")}) for j in prev["jobs"]]
    site = site_factory()
    res = {"ok": False, "full": False, "jobs": 0, "details": 0, "requests": 0, "bytes": 0, "error": ""}
    try:
        first_doc = site.search_kamu()
        first = first_page(first_doc)
        full = needs_full(prev, last_full, first, now)
        if full:
            read = kamu_pages(first_doc, site.next_page, left)
            if not read["complete"]:
                raise IOError("liste yarıda kaldı (sayfa açılmadı ya da süre doldu)" if left() > 0 else "liste okunurken süre doldu")
            if not read["jobs"]:
                raise IOError("e-Şube'den ilan listesi okunamadı")
            if short(read):
                # 2026-12-28 00:31: sayfalar okunurken 78 yeni ilan girdi, 197 ilanın 120'si okundu. Bir kez daha, birleşerek; açılmazsa eski liste kalır.
                log(f"İŞKUR: {read['total']} ilanın {len(read['jobs'])} tanesi okundu, liste bir kez daha okunuyor")
                second = kamu_pages(site.search_kamu(), site.next_page, left)
                if not second["complete"]:
                    raise IOError("liste kaydı, ikinci okuma yarıda kaldı")
                if short(second):
                    here = {j["id"] for j in second["jobs"]}
                    second["jobs"] += [j for j in read["jobs"] if j["id"] not in here]
                read = second
            listed = keep_details(read["jobs"], prev["jobs"] if prev else [])
            if short(read) and prev:
                # Yine eksik: önceki listede olup başvurusu süren ilan kaldırılmış sayılmaz (needs_full yarım saat sonra yeniden okutur).
                here, day = {j["id"] for j in listed}, ek.today_tr(now)
                listed += [dict(j) for j in prev["jobs"] if j["id"] not in here and (j.get("deadline") or day) >= day]
            total = read["total"]
            last_full = now
        else:
            if not first["jobs"]:
                raise IOError("e-Şube'den ilan listesi okunamadı")
            listed = [dict(j) for j in prev["jobs"]]  # a copy: the job pages read below must not change prev
            total = prev.get("total")
        res["full"] = full
        doc = {"v": V, "checked": hour(now), "total": total, "complete": True, "jobs": listed}

        def save():
            side = load_json(ek_side())
            d = dict(ek.into(doc, now, side))
            d["changed"] = iso(clock()) if raw is None or not same_jobs(d["jobs"], raw["jobs"]) else (raw.get("changed") or iso(now))
            for path, text_ in ((AYRINTI, dumps_side(doc["jobs"])), (LISTE, dumps_list(d))):  # önce ayrıntılar: liste hep onlardan yeni
                try:
                    if path.read_text(encoding="utf-8") == text_:
                        continue
                except OSError:
                    pass
                write_atomic(path, text_)
            left_over = ek.kept(doc, now, side)
            if left_over != side and (side is not None or left_over["goruldu"]):
                write_atomic(ek_side(), json.dumps(left_over, ensure_ascii=False, sort_keys=True) + "\n")

        if raw is not None and raw.get("readings"):
            doc["readings"] = raw["readings"]  # okuma adımı bitmeden kesilirse öteki ilanların okumaları listede kalır
        save()  # önce liste
        res.update(ok=True, jobs=len(listed))
        # Önce hiç okunmamış sayfalar, sonra eski ayrıştırıcıyla okunmuşlar (stale; saklanan ayrıntıları yerinde kalır).
        queue = sorted((j for j in listed if (not j.get("detailLoaded") or stale(j)) and j.get("detailKey")),
                       key=lambda j: (bool(j.get("detailLoaded")), j.get("deadline") or "9999", j["id"]))[:MAX_DETAILS]
        at = {j["id"]: i for i, j in enumerate(listed)}
        n = 0
        for j in queue:
            if left() < 8:
                break
            time.sleep(PACE)
            try:
                page = site.get(detail_url(j["detailKey"]))
            except TimeUp:
                raise
            except Exception:  # noqa: BLE001 - açılamayan sayfa bir sonraki çalıştırmada yeniden denenir
                continue
            if not is_job_page(page):
                continue
            listed[at[j["id"]]] = mac_detail(j, page)
            n += 1
            if n % SAVE_EVERY == 0:
                save()
        import uygunluk
        if uygunluk.UYGUNLUK:
            try:
                got = uygunluk.apply(doc, prev, full=full, site=site, left=left, today=now.date(), log=log)
                res["uygunluk"] = got
            except TimeUp:
                raise
            except Exception as e:  # noqa: BLE001 - uygunluk okuması listeyi durdurmaz
                log("uygunluk: " + clean_error(e))
        else:
            uygunluk.strip(doc)
        save()
        res["details"] = n
        write_health(True, "", last_full, now)
    except TimeUp:
        # Liste yazıldıysa okuma iyidir; eksik ilan sayfaları bir sonraki çalıştırmada okunur.
        res["error"] = "süre doldu"
        try:
            write_health(res["ok"], "" if res["ok"] else "süre doldu", last_full if res["ok"] else None, now)
        except Exception:  # noqa: BLE001
            pass
    except Exception as e:  # noqa: BLE001 - hiçbir hata okuma işini durdurmaz
        res["error"] = clean_error(e)
        res["ok"] = False
        try:
            write_health(False, res["error"], None, now)
            shut(raw, prev, now)
        except Exception:  # noqa: BLE001
            pass
    finally:
        res["requests"], res["bytes"] = site.requests, site.traffic
        site.close()
    res["seconds"] = round(time.monotonic() - t0, 1)
    return res


def main(argv=None) -> int:
    try:
        ap = argparse.ArgumentParser(description="İŞKUR e-Şube kamu ilanlarını okur, ai/iskur/liste.json'a yazar.")
        ap.add_argument("--sure", type=float, default=180.0, help="en uzun çalışma süresi, saniye (varsayılan 180)")
        ap.add_argument("--yeniden", action="store_true", help="okunmuş ilan sayfalarını sil, yeniden oku (ayrıştırıcı düzelince)")
        a = ap.parse_args(argv)

        def alarm(*_):
            raise TimeUp()
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, alarm)
            signal.alarm(int(a.sure) + 20)  # bir istek takılırsa son çare
        try:
            r = run(a.sure, a.yeniden)
        finally:
            if hasattr(signal, "SIGALRM"):
                signal.alarm(0)
        mb = r["bytes"] / 1e6
        if r["ok"]:
            kind = "bütün liste okundu" if r["full"] else "hafif kontrol, değişiklik yok"
            print(f"İŞKUR: {kind}, {r['jobs']} ilan, {r['details']} ilan sayfası, {r['requests']} istek, {mb:.2f} MB, {r['seconds']} sn"
                  + (f" | uygunluk: {r['uygunluk']['okunan']} yeni okuma, {r['uygunluk']['bekleyen']} bekleyen, türü bilinen {r['uygunluk']['tur']}" if r.get("uygunluk") else ""))
        else:
            print(f"İŞKUR okunamadı: {r['error']} ({r['requests']} istek, {mb:.2f} MB, {r['seconds']} sn); önceki liste kaldı")
    except BaseException as e:  # noqa: BLE001 - okuma işi asla durmaz
        if isinstance(e, KeyboardInterrupt):
            return 0
        try:
            print(f"İŞKUR betiği hata verdi: {clean_error(e)}")
        except Exception:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
