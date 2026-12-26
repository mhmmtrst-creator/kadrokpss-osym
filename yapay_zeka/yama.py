"""Elle düzeltilen bilgiler: okumanın bir alanı resmî metinden farklıysa (kapanış saati, sayı, yer …) doğrusu yama.json'da durur ve okuma her
derlendiğinde yerine yazılır; ücretli okuma gerekmez, ilanın kuralları ve ötekiler olduğu gibi kalır.

yama.json: {"<ilan kimliği>": [{"yer": "result" | "positions/3" | "akademik" | "rows/2", "alan": "...", "eski": ..., "yeni": ..., "ilan": "resmî metindeki söz"}]}
"yer"deki sıra 1'den başlar. Alan yalnız eski değeri taşıyorsa değişir: ilan yeniden okunup doğru yazılmışsa ona dokunulmaz. "gun" yazılıysa
yalnız başvurunun son günü o günken geçerlidir: süresi uzatılan ilana eski son günün saati yazılmaz.
Kadronun unvanı, yeri, sayısı, kodu ya da bölümleri değişirse kural yanıtının "imza"sı da değişmelidir (kural.fingerprint)."""
from __future__ import annotations

import json
from pathlib import Path

FILE = Path(__file__).with_name("yama.json")
_seen: dict = {}


def table() -> dict:
    """Düzeltmeler; dosya yoksa ya da bozuksa boş (okumalar eski haliyle kalır)."""
    try:
        at = FILE.stat().st_mtime_ns
        if _seen.get("at") != at:
            t = json.loads(FILE.read_text(encoding="utf-8"))
            _seen.update(at=at, t=t if isinstance(t, dict) else {})
        return _seen["t"]
    except (OSError, ValueError):
        return {}


def place(rec: dict, where: str) -> dict | None:
    """"positions/3" → okumanın üçüncü kadrosu; böyle bir yer yoksa None."""
    name, _, n = where.partition("/")
    box = rec.get("akademik") if name in ("akademik", "rows") else rec.get("result")
    if not isinstance(box, dict):
        return None
    if not n:
        return box
    rows = box.get(name)
    return rows[int(n) - 1] if isinstance(rows, list) and n.isdigit() and 0 < int(n) <= len(rows) and isinstance(rows[int(n) - 1], dict) else None


def apply(rec: dict) -> dict:
    """Okumanın düzeltilmiş hali (aynı nesne)."""
    for p in table().get(rec.get("id") or "") or []:
        box = place(rec, p["yer"])
        if box is not None and box.get(p["alan"]) == p["eski"] and p.get("gun") in (None, rec["result"].get("apply_end")):
            box[p["alan"]] = p["yeni"]
    return rec
