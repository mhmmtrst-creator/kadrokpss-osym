"""Kadronun görev ili (2026-12-30). Telefon bir kadronun ilini yalnız iki yerden bilir: görev yerinde yazan il adı (TrText.citiesIn) ve kurumun adındaki il
(TrText.cityOfInstitution). "MUCUR BELEDİYE BAŞKANLIĞI" gibi ilçe belediyelerinde ikisi de yoktur: yalnız İstanbul ve Kocaeli'yi seçmiş kişiye Kırşehir'deki
kadro "%100 Tam Uygun" görünüyordu. İli kesin olan kadronun yerine ilin adı da yazılır, "Mucur Belediye Başkanlığı (Kırşehir)"; telefon onu kendisi tanır ve
"Tercih ettiğiniz il dışında" der. Uygulama güncellemesi ve ücretli okuma gerekmez.

İl nereden gelir (find): sozluk/iller.json'daki elle yazılmış ilan ya da kurum; belediye ve kaymakamlıkta ilanın kendi metni ("Kırşehir ili Mucur …") ve ilçe
çizelgesi (decide). İkisi birbirini tutmuyorsa ya da ad iki ilde varsa ve metin söylemiyorsa il yazılmaz: yer uydurulmaz. Karar okumanın "gorev_ili" alanında
durur, metin bir kez indirilir. Akademik ilanlara dokunulmaz (telefon onlarda il sormaz).

Okumanın kendi yazdığı yer "yer_ilan"da kalır; kuralların imzası ona bakar (kural.posts_text), kurallar yeniden okutulmaz. Kapatmak için IL = False.
Birkaç ilden biri olabilecek kadroda iller virgülle yazılır. Hangi ilanın ili bilinmiyor: python -I il.py"""
from __future__ import annotations

import io
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import okuyucu  # noqa: E402

IL = True
FILE = Path(__file__).resolve().parent / "sozluk" / "iller.json"
PER_RUN = 6         # bir çalıştırmada en çok bu kadar ilanın metni indirilir
PAUSE = 1.0
TIMEOUT = 30        # portal yavaşsa okuma beklemesin
_table: dict = {}
_UP = str.maketrans({"i": "İ", "ı": "I", "â": "A", "î": "İ", "û": "U", "Â": "A", "Î": "İ", "Û": "U"})
WORD = re.compile(r"[^\W\d_]+")
TOWN = re.compile(r"^(.+?)\s+(?:İLÇE\s+)?(?:BELEDİYE|BELEDİYESİ|KAYMAKAMLIĞI|KAYMAKAMLIK)\b")
OTHER = {"HAKKARİ": "Hakkari", "AFYON": "Afyonkarahisar", "URFA": "Şanlıurfa", "İÇEL": "Mersin"}      # metinde geçen öteki yazılışlar


def upper(s) -> str:
    return " ".join(str(s or "").translate(_UP).upper().split())


def table() -> dict:
    if not _table:
        t = json.loads(FILE.read_text(encoding="utf-8"))
        _table.update(ilan=t["ilan"], kurum={upper(k): v for k, v in t["kurum"].items()}, il={upper(k): k for k in t["ilce"]},
                      ilce={k: {upper(x) for x in v} for k, v in t["ilce"].items()})
    return _table


def provinces(s) -> list:
    """Telefonun bir yerde gördüğü iller (TrText.citiesIn): bütün sözcüğü ilin adı olanlar, geçiş sırasıyla."""
    names = table()["il"]
    return list(dict.fromkeys(names[w] for w in WORD.findall(upper(s)) if w in names))


def in_text(text: str) -> tuple:
    """Belgede özel ad olarak geçen iller: ("… ili" diye söylenenler, hepsi). "ordu", "van", "batman" gibi küçük yazılmış sözcükler il değildir."""
    names, said, seen = {**table()["il"], **OTHER}, [], []
    flat = " ".join(text.split())
    for m in WORD.finditer(flat):
        il = names.get(upper(m[0])) if m[0][0].isupper() else None
        if il:
            seen.append(il)
            if re.match(r"\s+(?:ili|İli|İLİ)\b", flat[m.end():m.end() + 6]):
                said.append(il)
    return list(dict.fromkeys(said)), list(dict.fromkeys(seen))


def town(institution: str):
    """Belediyenin ya da kaymakamlığın adındaki yer ("MUCUR"); başka kurumda None."""
    m = TOWN.match(upper(re.sub(r"\([^)]*\)", " ", institution or "")))
    return re.sub(r"^T\.?\s*C\.?\s+", "", m[1]).strip() if m else None


def decide(name: str, text: str):
    """[name] adlı ilçenin ya da beldenin ili; kesin değilse None. text: ilanın kendi metni (taranmış belgede boş)."""
    own = [il for il, x in table()["ilce"].items() if name in x]
    said, seen = in_text(text)
    for pool in (said, seen):
        hit = [il for il in pool if il in own]
        if len(hit) == 1:
            return hit[0]
    if len(said) == 1:
        return said[0]      # belde: adı ilçe çizelgesinde yok ya da başka bir ilin ilçesiyle aynı
    return own[0] if len(own) == 1 and not seen else None


def posts(rec: dict) -> list:
    r = rec.get("result") if isinstance(rec, dict) else None
    return [] if not isinstance(r, dict) or r.get("academic") else [p for p in r.get("positions") or [] if isinstance(p, dict)]


def boxes(p: dict) -> list:
    """Kadronun yerinin yazıldığı kutular: birden çok yerde açılmışsa yerlerin her biri, değilse kadronun kendisi."""
    return [x for x in p.get("places") or [] if isinstance(x, dict)] or [p]


def unknown(rec: dict) -> bool:
    """Telefon ilanın bir kadrosunda ili bilmiyor: ne görev yeri ne kurumun adı söylüyor."""
    ps = posts(undone(json.loads(json.dumps(rec)))) if any("yer_ilan" in b for p in posts(rec) for b in boxes(p)) else posts(rec)
    return bool(ps) and not provinces(rec.get("institution")) and any(not provinces(b.get("place")) for p in ps for b in boxes(p))


def undone(rec: dict) -> dict:
    """Yerler okumanın yazdığı gibi (aynı nesne)."""
    for p in posts(rec):
        for b in boxes(p):
            if "yer_ilan" in b:
                b["place"] = b.pop("yer_ilan")
    return rec


def as_read(p: dict) -> dict:
    """Kadronun okumadaki yeriyle kopyası (kuralların imzası için)."""
    q = json.loads(json.dumps(p))
    for b in boxes(q):
        if "yer_ilan" in b:
            b["place"] = b.pop("yer_ilan")
    return q


def placed(rec: dict) -> dict:
    """İli yazmayan yerlere ili ekler (aynı nesne). "gorev_ili" boşsa ya da il zaten yazıyorsa bir şey değişmez."""
    il = rec.get("gorev_ili") if isinstance(rec, dict) else None
    if not IL or not il:
        return rec
    name = town(rec.get("institution"))
    for p in posts(rec):
        for b in boxes(p):
            if "yer_ilan" not in b and not provinces(b.get("place")):
                was = b.get("place")
                where = " ".join(str(was or "").split()) or (written(name) if name else "")
                b["yer_ilan"], b["place"] = was, f"{where} ({il})" if where else il
    return rec


def written(name: str) -> str:
    """"MUCUR" → "Mucur"."""
    return " ".join(w[0] + w[1:].replace("İ", "i").replace("I", "ı").lower() for w in name.split())


def document(o, l: dict) -> str:
    """İlanın metni; taranmış ya da açılamayan PDF'te boş. Ağ hatası OSError, PDF yerine başka şey geldiyse ValueError."""
    import pypdf
    pdf = o.open(okuyucu.BASE + l["href"], timeout=TIMEOUT).read()
    if b"%PDF" not in pdf[:1024]:
        raise ValueError("PDF değil")
    try:
        return "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(pdf)).pages)
    except Exception:  # noqa: BLE001 - bozuk PDF: taranmış belge gibi, yalnız ilçe çizelgesine bakılır
        return ""


def find(listings: list, fetch=None) -> list:
    """Portaldaki okumaların görev ili: bulunan (ya da metni okunup bulunamayan: "") okumanın "gorev_ili" alanına yazılır. Değişenlerin kimlikleri."""
    if not IL:
        return []
    out, o, asked = [], None, 0
    for l in listings:
        rec = okuyucu.stored(l["id"])
        if not isinstance(rec, dict):
            continue
        by_hand = table()["ilan"].get(l["id"]) or table()["kurum"].get(upper(rec.get("institution")))
        if rec.get("gorev_ili") == by_hand if by_hand else "gorev_ili" in rec:
            continue
        if not unknown(rec):
            continue
        il, name = by_hand, town(rec.get("institution"))
        if not il:
            if not name or asked >= PER_RUN:
                continue
            asked += 1
            try:
                if fetch is None and o is None:
                    o = okuyucu.opener()
                    o.open(okuyucu.BASE, timeout=TIMEOUT).read()        # oturum çerezi
                time.sleep(PAUSE if fetch is None else 0)
                il = decide(name, (fetch or (lambda x: document(o, x)))(l)) or ""
            except Exception as e:  # noqa: BLE001 - belge alınamadıysa sonraki çalıştırmada yeniden denenir
                print(f"Görev ili: belge alınamadı: {rec.get('institution')} - {okuyucu.clean(str(e))[:120]}")
                asked = PER_RUN if isinstance(e, OSError) else asked      # site yanıt vermiyor: ötekiler de sonraki çalıştırmaya
                continue
        rec["gorev_ili"] = il
        okuyucu.write_atomic(okuyucu.RESULTS / f"{l['id']}.json", json.dumps(rec, ensure_ascii=False, indent=1))
        out.append(l["id"])
        print(f"Görev ili: {rec.get('institution')} → {il or 'bulunamadı'}")
    return out


def main() -> None:
    rows = json.loads((okuyucu.OUT / "portal.json").read_text(encoding="utf-8"))["ilanlar"]
    for l in rows:
        rec = okuyucu.stored(l["id"])
        if rec and unknown(rec):
            print(f"{l['id'][:8]} | {rec.get('gorev_ili', 'bakılmadı') or 'bulunamadı'} | {l['institution']} | {l['title'][:60]} | {l.get('range')}")


if __name__ == "__main__":
    main()
