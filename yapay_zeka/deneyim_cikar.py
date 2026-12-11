#!/usr/bin/env python3
"""Eldeki okumalara yalnızca "experience" alanını ekler (2026-12-11, sigortalı çalışma geçmişi).

İlanı baştan okutmaz: yeni bir okuma öteki alanları (bölümler, puan türleri, kadro sayıları) değiştirebilir. Claude'a
ilanın belgesi ve eldeki okumanın kadro listesi (sıra numarası, unvan, yer) verilir; yalnızca deneyim isteyen kadroların
experience nesnesi istenir ve eldeki JSON'a sadece o alan yazılır. Başka hiçbir alan değişmez (yaz() bunu denetler).

Kullanım (deneme, hiçbir şey yayımlanmaz):
  python -I deneyim_cikar.py --kaynak ~/.kadrokpss/kadrokpss-osym/ai/ilan --hedef /tmp/deneme --id 3f77ce9414069bcb0dec
  --pdf ID=DOSYA   portalda artık olmayan bir ilanın belgesi (yoksa okumanın kendi cümlelerinden çıkarılır)
  --hepsi          deneyim cümlesi geçen bütün okumalar
  --portalda       yalnızca portalda hâlâ duran ilanlar (kapanmış ilanlara harcama yapılmaz)
  --kuru           Claude'a bir şey göndermeden hangi okumaların aday olduğunu yazar
Anahtar okuyucu.py'deki gibi yalnızca düzenli ifadeyle alınır, hiçbir yere yazdırılmaz.
"""
import argparse
import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import okuyucu  # noqa: E402
import denetim  # noqa: E402

# Okumanın cümlelerinde deneyim şartı geçiyor mu (aday seçimi; kararı Claude verir).
EXP = re.compile(r"deneyim|tecrübe|çalışmış\s+ol|çalışmış\s+bulun|hizmet\s+dökümü|meslek\s+kod|sigortalı\s+olarak", re.I)
CODE = re.compile(r"^\d{4}\.\d{2}$")
MAX_DAYS = 40 * 360
LIMIT_USD = 5.0  # bir çalıştırmada en çok bu kadar harcanır

RULE = okuyucu.SYSTEM.split("14b. experience:", 1)[1].split("\n15. declared_total", 1)[0].strip()

SYSTEM = (
    "You are given a Turkish public-sector job announcement (kamu personel alım ilanı) and the list of posts an earlier reading "
    "extracted from it (index, title, place). Your only task: for every post of that list that asks for work experience as a "
    "condition to apply, return its experience object. Read the whole document, its tables, notes and annexes: the condition "
    "may stand in the post's own row, in a footnote or in a general paragraph that names the post or its group (\"destek "
    "personeli (temizlik) pozisyonu için …\"). A condition set for a group of posts goes to each post of that group. Posts "
    "that ask for no work experience are left out of the answer. Use the index numbers exactly as given; never add a post.\n\n"
    "experience: " + RULE + "\n\n"
    "Never invent a value the document does not give. Put any doubt, in short Turkish, in notes."
)

SCHEMA = okuyucu.strict_object({
    "posts": {"type": "array", "items": okuyucu.strict_object({"index": {"type": "integer"}, "experience": okuyucu.EXPERIENCE})},
    "notes": {"type": "string"},
})


def candidate(rec: dict) -> bool:
    r = rec.get("result")
    if not isinstance(r, dict) or r.get("academic") or not r.get("positions"):
        return False
    return any(EXP.search(c) for p in r["positions"] for c in p.get("other_conditions") or []) or any(EXP.search(c) for c in r.get("general_conditions") or [])


def post_list(rec: dict) -> str:
    lines = []
    for i, p in enumerate(rec["result"]["positions"]):
        place = p.get("place") or ", ".join(x.get("place", "") for x in (p.get("places") or [])[:4])
        lines.append(f"{i}: {p.get('title', '')}" + (f" | {place}" if place else ""))
    return "\n".join(lines)


def params(rec: dict, pdf, extra) -> dict:
    content = []
    if pdf is not None:
        full = okuyucu.request_params(pdf, rec.get("institution", ""), rec.get("title", ""), extra)
        content = full["messages"][0]["content"][:-1]  # the documents, without the reader's own question
    else:
        # Belge yok (ilan portaldan kalkmış): okumanın kendi cümleleri belge yerine geçer.
        r = rec["result"]
        text = "Genel şartlar:\n" + "\n".join(f"- {c}" for c in r.get("general_conditions") or []) + "\n\nKadrolar:\n" + "\n".join(
            f"{i}: {p.get('title', '')}\n" + "\n".join(f"   - {c}" for c in p.get("other_conditions") or []) for i, p in enumerate(r["positions"]))
        content = [{"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": text}}]
    ask = (f"Kurum: {rec.get('institution', '')}\nİlan başlığı: {rec.get('title', '')}\nBaşvuru: {rec.get('range', '')}\n\n"
           "Önceki okumanın kadro listesi (sıra: unvan | yer):\n" + post_list(rec) +
           "\n\nBu kadrolardan iş deneyimi (çalışma süresi) şartı olanların experience nesnesini şemaya göre yaz.")
    content.append({"type": "text", "text": ask})
    return {
        "model": okuyucu.MODEL, "max_tokens": 32000,
        "system": [{"type": "text", "text": SYSTEM}],
        "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": content}],
    }


def clean(e: dict):
    """Şemaya uysa da akla uymayan değerleri ayıklar; None: nesne kullanılmaz."""
    days = e.get("min_days")
    jobs = [j for j in e.get("jobs") or [] if j in okuyucu.JOBS]
    if not isinstance(days, int) or not 1 <= days <= MAX_DAYS or not jobs:
        return None
    out = dict(e)
    # "herhangi" ya da "diger" başka başlıkla birlikte yazılmışsa başlıklar kalır.
    out["jobs"] = [j for j in jobs if j not in ("herhangi", "diger")] or jobs[:1]
    out["sgk_codes"] = [c.strip() for c in e.get("sgk_codes") or [] if CODE.match(c.strip())]
    cut = e.get("cutoff")
    if cut:
        try:
            dt.date.fromisoformat(cut)
        except ValueError:
            out["cutoff"] = None
    for k in ("job_text", "proof", "instead"):
        if isinstance(out.get(k), str):
            out[k] = out[k].strip()[:200] or (None if k != "job_text" else "")
    return out


def merged(rec: dict, answer: dict) -> tuple:
    """Okumanın kopyası + experience alanı. Başka hiçbir alan değişmez; read_at yenilenir ki telefonlar dosyayı yeniden alsın."""
    new = copy.deepcopy(rec)
    rows = new["result"]["positions"]
    notes, found = [], {}
    for item in answer.get("posts") or []:
        i = item.get("index")
        if not isinstance(i, int) or not 0 <= i < len(rows):
            notes.append(f"sıra dışı kadro numarası: {i}")
            continue
        e = clean(item.get("experience") or {})
        if e is None:
            notes.append(f"{i}: kullanılamayan değer, atlandı")
            continue
        found[i] = e
    for i, p in enumerate(rows):
        p["experience"] = found.get(i)
        if i in found and not any(EXP.search(c) for c in p.get("other_conditions") or []):
            notes.append(f"{i} ({p.get('title')}): okumanın kendi cümlelerinde deneyim geçmiyor, belgeden alındı")
    for i, p in enumerate(rows):
        if i not in found and any(re.search(r"en\s+az\s*\d+[^.]{0,20}(yıl|ay|gün)[^.]{0,60}(tecrübe|deneyim|çalışmış)", c, re.I) for c in p.get("other_conditions") or []):
            notes.append(f"{i} ({p.get('title')}): cümlesinde süreli deneyim var ama nesne gelmedi")
    new["deneyim"] = 1
    new["read_at"] = okuyucu.now_iso()
    # Güvence: experience dışında hiçbir şey değişmedi.
    a, b = copy.deepcopy(rec), copy.deepcopy(new)
    for x in (a, b):
        x.pop("read_at", None), x.pop("deneyim", None)
        for p in x["result"]["positions"]:
            p.pop("experience", None)
    if a != b:
        raise RuntimeError("experience dışında bir alan değişti")
    return new, notes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kaynak", required=True)
    ap.add_argument("--hedef", required=True)
    ap.add_argument("--id", action="append", default=[])
    ap.add_argument("--pdf", action="append", default=[], metavar="ID=DOSYA")
    ap.add_argument("--hepsi", action="store_true")
    ap.add_argument("--kuru", action="store_true")
    ap.add_argument("--portalda", action="store_true", help="yalnızca portalda hâlâ duran ilanlar (kaynak klasörünün yanındaki portal.json)")
    a = ap.parse_args()
    src, dst = Path(a.kaynak).expanduser(), Path(a.hedef).expanduser()
    live = (Path.home() / ".kadrokpss" / "kadrokpss-osym").resolve()
    if live in dst.resolve().parents or dst.resolve() == live:
        sys.exit("Hedef canlı depo olamaz: önce deneme klasörüne yazılır")
    local = dict(x.split("=", 1) for x in a.pdf)
    on_portal = None
    if a.portalda:
        on_portal = {x.get("id") for x in json.loads((src.parent / "portal.json").read_text(encoding="utf-8")).get("ilanlar", [])}
    recs = []
    for f in sorted(src.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if a.id and rec.get("id") not in a.id:
            continue
        if not a.id and not (a.hepsi and candidate(rec)):
            continue
        if rec.get("deneyim") and not a.id:
            continue
        if on_portal is not None and rec.get("id") not in on_portal:
            continue
        recs.append(rec)
    print(f"{len(recs)} okuma aday")
    if a.kuru:
        for rec in recs:
            print(f"  {rec['id']} | {'korunsun | ' if rec.get('korunsun') else ''}{rec.get('institution', '')} | {rec.get('title', '')}")
        return
    client = denetim.make_client()
    if client is None:
        sys.exit("Anahtar yok")
    dst.mkdir(parents=True, exist_ok=True)
    spent = 0.0
    for rec in recs:
        if spent >= LIMIT_USD:
            print("Harcama sınırı doldu, kalanlar gönderilmedi")
            break
        lid = rec["id"]
        pdf, extra, how = None, [], "okumanın cümlelerinden"
        if lid in local:
            pdf, how = Path(local[lid]).expanduser().read_bytes(), "verilen belgeden"
        else:
            got, more = denetim.fetch_documents(rec)
            if got is not None:
                pdf, extra, how = got, more, "portaldaki belgeden"
        try:
            msg = denetim.call_claude(client, params(rec, pdf, extra))
        except Exception as e:  # the message never carries the key
            print(f"{lid}: gönderilemedi:", okuyucu.KEY.sub("[ANAHTAR]", f"{type(e).__name__}: {e}")[:300])
            continue
        u = msg.usage
        cost = ((u.input_tokens or 0) * okuyucu.PRICE["in"] + (u.output_tokens or 0) * okuyucu.PRICE["out"]) / 1e6
        spent += cost
        if msg.stop_reason in ("refusal", "max_tokens"):
            print(f"{lid}: yanıt kullanılamadı ({msg.stop_reason})")
            continue
        try:
            answer = json.loads(next(x.text for x in msg.content if x.type == "text"))
            new, notes = merged(rec, answer)
        except Exception as e:
            print(f"{lid}: yanıt bozuk ({type(e).__name__}: {e})")
            continue
        (dst / f"{lid}.json").write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
        n = sum(1 for p in new["result"]["positions"] if p.get("experience"))
        print(f"{lid}: {n} / {len(new['result']['positions'])} kadroda deneyim ({how}; {u.input_tokens} giriş, {u.output_tokens} çıkış, {cost:.3f} $) | {rec.get('institution', '')}")
        for note in notes + ([f"not: {answer['notes']}"] if answer.get("notes") else []):
            print("   -", note)
    print(f"Harcanan: {spent:.3f} $")


if __name__ == "__main__":
    main()
