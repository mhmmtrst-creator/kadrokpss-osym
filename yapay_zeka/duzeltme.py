"""Düzeltme ilanı (25 Aralık 2026): akademik ilanın düzeltilen satırı asıl ilanda da düzeltilmiş haliyle değerlendirilir.

Üniversite, ilanı yayımladıktan sonra birkaç satırını ayrı bir "Düzeltme İlanı"yla değiştirir; asıl ilanın sayfası eskisi gibi kalır.
Kafkas'ın 17. satırı tezli yüksek lisans şartını kaldırıp Afet Yönetimi mezununu da aldı, ama asıl ilana bakan lisans mezunu hâlâ
"Elendi" görüyordu. İki ilanın yanıtları burada birleşir, kural_is.bind derler. Ücretli okuma yoktur.

Eşleşme kesin değilse (kurum, satır numarası, unvan, fakülte, bölüm ve anabilim dalı aynı; bütün satırların tek bir karşılığı var) ya da
satırın yeni şartları yanıtta bulunamıyorsa hiçbir şey yapılmaz: asıl ilan kendi şartlarıyla kalır.
Satırın eski hali okumada "duzeltme" altında durur: düzeltme ilanı kalkarsa ya da ilan yeniden okunursa asıl hali geri gelir (undone).
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import re

import kalip
import kural
import okuyucu

GECEN = ("conditions", "fields", "degree", "study")         # düzeltmede yazan hali geçerli
SUTUN = {"ales": ("ales_types", "ales_min"), "dil": ("language_min", "foreign_language_post"), "yas": ("age_limit", "age_rule")}      # şartı satırın metninde değil sütununda yazar
DOLUYSA = sum(SUTUN.values(), ())       # düzeltme yazmıyorsa asıl ilanınki kalır
SOZU = {"ales": re.compile(r"\bales\b"), "dil": re.compile(r"yabancı\s+dil|\byds\b|yökdil"), "yas": re.compile(r"\byaş")}
SATIR = {"ogrenim", "akademik", "deneyim", "belge"}      # satırdan satıra değişen başlıklar


def flat(s: str) -> str:
    return re.sub(r"[\W_]+", "", kalip.lower(s or ""))


def rows(rec: dict) -> list:
    return (rec.get("akademik") or {}).get("rows") or []


def numbers(no) -> list:
    """Satırın ilan numaraları: "2026-56 57 ve 58" → 2026-56, 2026-57, 2026-58."""
    found = re.findall(r"[\w./-]*\d", str(no or ""))
    head = re.match(r".*-(?=\d+$)", found[0]) if found else None
    return [n if k == 0 or not head or "-" in n else head.group() + n for k, n in enumerate(found)]


def days(rec: dict):
    try:
        return okuyucu.round_days(rec.get("range") or "", dt.date.fromisoformat((rec.get("okuyucu_read_at") or rec.get("read_at") or "")[:10]))
    except (TypeError, ValueError):
        return None


def is_correction(rec: dict) -> bool:
    return "düzeltme" in kalip.lower(rec.get("title") or "")


def one_unit(a: dict, b: dict) -> bool:
    """Bölüm ve anabilim dalı tutuyor mu; bir tarafta yazmıyorsa tutar sayılır. Aynı üniversitenin iki ilanında aynı numaralı satır başka bir
    dalın olabilir (Giresun: 2. satır birinde Endodonti, ötekinde Periodontoloji)."""
    for k in ("department", "division"):
        x, y = (flat(kural.UNIT.sub(" ", kalip.lower(r.get(k) or ""))) for r in (a, b))
        if x and y and x != y and difflib.SequenceMatcher(None, x, y).ratio() < 0.93:
            return False
    return True


def matched(base: dict, fix: dict) -> dict | None:
    """{asıl satır: düzeltme satırı}; bir satırın bile tek bir karşılığı yoksa None."""
    a, b = days(base), days(fix)
    if not a or not b or flat(base.get("institution")) != flat(fix.get("institution")) or not a[0] <= b[0] <= a[1]:
        return None
    out = {}
    for n, r in enumerate(rows(fix)):
        for no in numbers(r.get("no")) or [None]:
            same = [i for i, x in enumerate(rows(base)) if no and numbers(x.get("no")) == [no] and x.get("rank") == r.get("rank") and flat(x.get("faculty")) == flat(r.get("faculty")) and one_unit(x, r)]
            if len(same) != 1 or same[0] in out:
                return None
            out[same[0]] = n
    return out


def pairs(recs: dict) -> dict:
    """{asıl ilan: [(düzeltme ilanı, {asıl satır: düzeltme satırı}), …]}, düzeltmeler ilk gün sırasıyla. recs: kuralsız okumalar."""
    out = {}
    for lid, fix in recs.items():
        if not is_correction(fix) or not rows(fix):
            continue
        found = [(oid, m) for oid, rec in recs.items() if rows(rec) and not is_correction(rec) for m in [matched(rec, fix)] if m]
        if len(found) == 1:
            out.setdefault(found[0][0], []).append((lid, found[0][1]))
    return {k: sorted(v, key=lambda x: (days(recs[x[0]]), x[0])) for k, v in out.items()}


def within(p: str, t: str) -> bool:
    """p metnin içinde mi; iki okumanın birkaç harfi başka yazdığı cümle de ("Yapı Mühendisliği Alanı tezli" / "… Alan tezli")."""
    if p in t or len(p) < 12:
        return p in t
    b = difflib.SequenceMatcher(None, t, p, autojunk=False).find_longest_match(0, len(t), 0, len(p))
    at = max(b.a - b.b - 3, 0)
    return sum(x.size for x in difflib.SequenceMatcher(None, t[at:at + len(p) + 6], p, autojunk=False).get_matching_blocks()) >= 0.93 * len(p)


def of_row(sart: dict, text: str) -> bool:
    """Şart satırın kendi metninden mi (kaynak cümlesinin her parçası orada), ilanın genel şartlarından mı."""
    parts = [flat(p) for p in re.split(r"\.{3}|…", sart.get("kaynak") or "") if flat(p)]
    return bool(parts) and all(within(p, flat(text)) for p in parts)


def about(sart: dict) -> set:
    """Şartın baktığı sütunlar (SUTUN)."""
    alan = {m["alan"] for y in sart.get("yollar") or [] for m in y["hepsi"]}
    return {k for k in SUTUN if k in alan or not alan and SOZU[k].search(kalip.lower(sart.get("metin") or ""))}


def unknown(rec: dict, kadrolar: list, n: int, sart: dict) -> bool:
    """Satırın mı ilanın mı şartı olduğu bilinmiyor: satıra göre değişen bir başlıkta, ama kaynağı ne satırda ne genel şartlarda. Düzeltmede
    böyle şart satırın sayılır: düşürülseydi aday onu hiç görmezdi. Asıl ilandaki kalır."""
    if sart["sinif"] == "bilgi" or sart["baslik"] not in SATIR or about(sart) or of_row(sart, rows(rec)[n]["conditions"]):
        return False
    if sum(sart["id"] in k["sartlar"] for k in kadrolar) > 1:
        return False        # başka satırda da var: ilanın ya da unvanın genel şartı
    ak, row = rec["akademik"], rows(rec)[n]
    text = [*(ak.get("general_conditions") or []), *(ak.get("application_rules") or []), *(v for k, v in row.items() if isinstance(v, str) and k != "conditions")]
    return not any(of_row(sart, t) for t in (" ".join(text), *text))


def merged(rec: dict, yanit: dict, lid: str, fix: dict, other: dict, hit: dict) -> tuple:
    """(düzeltilmiş okuma, düzeltilmiş yanıt). Satırın kendi şartlarının yerine düzeltme ilanınınkiler geçer, ilanın genel şartları kalır.
    Düzeltmede aynen yazan satıra dokunulmaz. Yeni şartlar bulunamazsa ValueError: ilan kendi haliyle kalır."""
    rec, y = json.loads(json.dumps(rec)), json.loads(json.dumps(yanit))
    said, new = {s["id"]: s for s in y["sartlar"]}, {s["id"]: s for s in other["sartlar"]}
    was = {c for k in y["kadrolar"] for c in k["sartlar"]}
    top = max(said, default=0) + 1
    day = days(fix)[0]
    note = {"id": top, "baslik": "ozel", "kaynak": "", "sinif": "bilgi", "yollar": [],
            "metin": f"Bu kadronun şartları {day.day} {kalip.MONTHS[day.month - 1].capitalize()} {day.year} tarihli düzeltme ilanıyla değişti; burada düzeltilmiş hali yazıyor."}
    moved, old = {}, rec.get("duzeltme") or {"ilan": [], "satirlar": {}}
    for i, n in hit.items():
        row, now = rows(rec)[i], rows(fix)[n]
        columns = {k for k, names in SUTUN.items() if any(now.get(x) and now[x] != row.get(x) and (not isinstance(now[x], list) or sorted(now[x]) != sorted(row.get(x) or [])) for x in names)}
        if not columns and flat(now["conditions"]) == flat(row["conditions"]):
            continue
        mine = next((k for k in y["kadrolar"] if k["no"] == i), None)
        its = next((k for k in other["kadrolar"] if k["no"] == n), None)
        if not mine or not its:
            raise ValueError(f"düzeltme: {i + 1}. satırın şartları yazılmamış")
        add = [new[c] for c in its["sartlar"] if of_row(new[c], now["conditions"]) or about(new[c]) & columns or unknown(fix, other["kadrolar"], n, new[c])]
        if not any(of_row(s, now["conditions"]) for s in add) or not columns <= set().union(*map(about, add)):
            raise ValueError(f"düzeltme: {i + 1}. satırın yeni şartı yanıtta bulunamadı")
        same = [(s["baslik"], s["yollar"]) for s in add if s["yollar"]]
        keep = [c for c in mine["sartlar"] if not of_row(said[c], row["conditions"]) and not about(said[c]) & columns and (said[c]["baslik"], said[c]["yollar"]) not in same]
        for s in add:
            moved.setdefault(s["id"], {**s, "id": top + 1 + len(moved)})
        mine["sartlar"] = keep + [moved[s["id"]]["id"] for s in add] + [top]
        old["satirlar"].setdefault(str(i), {k: row.get(k) for k in ("no", *GECEN, *DOLUYSA)})
        row.update({k: now.get(k) for k in GECEN}, **{k: now[k] for k in DOLUYSA if now.get(k)})
    if not moved:
        return rec, y
    rec["duzeltme"] = {**old, "ilan": old["ilan"] + [lid]}
    now = {c for k in y["kadrolar"] for c in k["sartlar"]}
    y["sartlar"] = [s for s in y["sartlar"] if s["id"] in now or s["id"] not in was] + [note, *moved.values()]      # satırın düşen şartları gider
    return rec, y


def undone(rec: dict) -> None:
    """Okumanın satırları asıl ilandaki haline döner (yerinde). Satırı artık başka olan (yeniden okunmuş) ilana eski satır yazılmaz."""
    for i, old in (rec.pop("duzeltme", None) or {}).get("satirlar", {}).items():
        if int(i) < len(rows(rec)) and rows(rec)[int(i)].get("no") == old.get("no"):
            rows(rec)[int(i)].update(old)
