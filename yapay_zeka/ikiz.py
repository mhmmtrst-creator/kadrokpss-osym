"""İkiz ilan (26 Aralık 2026): üniversitenin tek belgeyle açtığı iki ilandan her biri yalnız kendi kadrolarını taşır.

Eskişehir Teknik'in "17 ÖĞRETİM ÜYESİ" ve "2 ÖĞRETİM ELEMANI" ilanlarının belgesi aynıdır, tabloda 19 satır vardır. İki okuma da 19 satır
yazıyor, telefon sayı tutmadığı için iki ilana da "Bu ilanın verisi doğrulanamadı" diyordu; öğretim üyesi ilanına bakan aday araştırma
görevlisi kadrosunu da orada görüyordu. Burada her ilanda başlığındaki sayıyı veren unvanların satırları kalır. Ücretli okuma yoktur.

Paylaşım kesin değilse hiçbir şey yapılmaz: kurum ve satırlar aynı olmalı, unvanlar ilanlara her başlıktaki sayı ve söz ("öğretim üyesi"
araştırma görevlisini saymaz) tutacak şekilde yalnız bir türlü dağıtılabilmeli. Ayrılan satırlar okumada "ikiz" altında durur: ikizi
kalkarsa ya da ilan yeniden okunursa tablo eski haline döner (undone). kural_is.bound çağırır; kuralın imzası bölünmemiş kadro
listesinindir (kural_is.stripped).
"""
from __future__ import annotations

import itertools
import json
import re

import akademik
import duzeltme
import kural

SINAV = ("pre_eval_date", "exam_date", "result_date")
SAYI = ("açıklanan toplam", "başlıktaki sayı")      # akademik.check'in sayı uyarıları: satırlar ayrılınca geçerliliği kalmaz
SOZ = ((re.compile(r"ÖĞRET[İI]M\s+ÜYE", re.I), kural.FACULTY), (re.compile(r"ÖĞRET[İI]M\s+GÖREV", re.I), {"OGRETIM_GOREVLISI"}), (re.compile(r"ARAŞTIRMA\s+GÖREV", re.I), {"ARASTIRMA_GOREVLISI"}))


def total(rows: list) -> int:
    return sum(r.get("count") or 1 for r in rows)


def same_table(a: dict, b: dict) -> bool:
    x, y = duzeltme.rows(a), duzeltme.rows(b)
    return duzeltme.flat(a.get("institution")) == duzeltme.flat(b.get("institution")) and len(x) == len(y) and all(
        (r.get("rank"), r.get("count"), r.get("no") or "") == (q.get("rank"), q.get("count"), q.get("no") or "") and duzeltme.one_unit(r, q) for r, q in zip(x, y))


def admitted(title: str) -> set | None:
    """Başlıktaki sözün kapsadığı unvanlar; "öğretim elemanı" hepsini kapsar (None)."""
    return next((ranks for word, ranks in SOZ if word.search(title)), None)


def pairs(recs: dict) -> dict:
    """{ilan: (ikizleri, [kendi satırlarının sırası])}. recs: kuralsız, bölünmemiş okumalar."""
    told = {lid: int(m[1]) for lid, rec in sorted(recs.items()) if len(duzeltme.rows(rec)) > 1 and not duzeltme.is_correction(rec)
            for m in [akademik.TITLE_COUNT.search(rec.get("title") or "")] if m}
    out, left = {}, list(told)
    while left:
        first, *rest = left
        group = [first, *(o for o in rest if same_table(recs[first], recs[o]))]
        left = [o for o in rest if o not in group]
        rows = duzeltme.rows(recs[first])
        ranks = sorted({r.get("rank") or "" for r in rows})
        if not 1 < len(group) <= 4:
            continue
        may = {g: admitted(recs[g].get("title") or "") for g in group}
        ways = [way for way in ({g: {r for r, o in zip(ranks, w) if o == g} for g in group} for w in itertools.product(group, repeat=len(ranks)))
                if all((may[g] is None or way[g] <= may[g]) and total([r for r in rows if (r.get("rank") or "") in way[g]]) == told[g] for g in group)]
        if len(ways) == 1:
            for g in group:
                out[g] = [o for o in group if o != g], [i for i, r in enumerate(rows) if (r.get("rank") or "") in ways[0][g]]
    return out


def split(rec: dict, yanit: dict | None, twins: list, keep: list) -> tuple:
    """(yalnız kendi satırlarını taşıyan okuma, satırları yeniden numaralanmış yanıt)."""
    rec, y = json.loads(json.dumps(rec)), json.loads(json.dumps(yanit))
    ak, rows = rec["akademik"], duzeltme.rows(rec)
    rec["ikiz"] = {"ilan": twins, "satirlar": {str(i): r for i, r in enumerate(rows) if i not in keep}, "uyarilar": ak.get("uyarilar") or [], "apply_end": ak.get("apply_end")}
    ak["rows"] = [rows[i] for i in keep]
    ak["uyarilar"] = [u for u in ak.get("uyarilar") or [] if not u.startswith(SAYI)]
    # Öğretim üyesi sınavla alınmaz: ortak belgedeki ön değerlendirme, giriş sınavı ve sonuç günleri öteki ilanındır (51386b7e).
    theirs = {k: ak[k] for k in SINAV if ak.get(k)} if all(r.get("rank") in kural.FACULTY for r in ak["rows"]) else {}
    rec["ikiz"].update(theirs)
    ak.update(dict.fromkeys(theirs, ""))
    # Ortak belgenin tek takvimi iki ilandan birinin son gününü yazar; portal her ilanınkini ayrı yazar. Erken olan yazılır.
    days = duzeltme.days(rec)
    if days and ak.get("apply_end") and days[1].isoformat() < ak["apply_end"]:
        ak["apply_end"] = days[1].isoformat()
    if y:
        was = {c for k in y["kadrolar"] for c in k["sartlar"]}
        y["kadrolar"] = [{**k, "no": keep.index(k["no"])} for k in y["kadrolar"] if k["no"] in keep]
        now = {c for k in y["kadrolar"] for c in k["sartlar"]}
        y["sartlar"] = [s for s in y["sartlar"] if s["id"] in now or s["id"] not in was]
        if isinstance(y.get("eksik_kadro"), list):
            y["eksik_kadro"] = [keep.index(n) for n in y["eksik_kadro"] if n in keep]
    return rec, y


def undone(rec: dict) -> None:
    """Okumanın tablosu bölünmemiş haline döner (yerinde)."""
    old = rec.pop("ikiz", None)
    if not old or not duzeltme.rows(rec):
        return
    rows = duzeltme.rows(rec)
    for i, r in sorted(((int(i), r) for i, r in old["satirlar"].items()), key=lambda x: x[0]):
        rows.insert(i, r)
    rec["akademik"].update({k: old[k] for k in ("uyarilar", "apply_end", *SINAV) if k in old})
