"""Resmî ilandan alınan İŞKUR ilanları (2026-12-22, kullanıcı: "işkur görünsün artık … resmî gazeteden al gerekli bilgileri").

e-Şube açılmadan ya da kapalıyken de listede durması gereken büyük alımlar: iskur/ek/*.json. Bilgiler Resmî Gazete'deki ilandan
ve kurumun kadro dağılım tablosundan gelir (ilan numaraları e-Şube'nin kendi numaralarıdır); okumaları elle denetlenmiştir.

    {"basla": "2026-12-22", "bitir": "2026-12-28", "kaynak": "…", "jobs": [ilan, …], "readings": {anahtar: okuma}}

Kural: e-Şube'nin kendi kaydı her zaman üstündür. Aynı numara e-Şube listesinde çıkınca ilan onun adıyla, sayısıyla ve bağlantı
anahtarıyla yayımlanır; o ilanın sayfası okunup kendi okuması yapılana kadar buradaki şartlar durur, sonra bu dosya susar.
Okuyucunun kendi durumu (prev) bu ilanları görmez: without() listeyi okurken ayırır, into() yazarken ekler.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

EK = True                 # False: liste yalnızca e-Şube'den
KLASOR = Path(__file__).resolve().parent / "ek"
OUTAGE_HOURS = 24         # e-Şube bu kadar süredir kapalıysa liste artık tazelenmiş sayılmaz (telefon 3 saatten eskiyi almaz)
KEYS = ("kind", "reading", "kodlu", "kod")
LISTED = ("id", "employer", "period", "workType", "openings", "scope", "il", "ilce", "deadline", "detailKey")


def today_tr(now: dt.datetime) -> str:
    return (now + dt.timedelta(hours=3)).date().isoformat()


def load(now: dt.datetime) -> dict:
    """{"jobs": {no: ilan}, "readings": {…}}: başvurusu bugün açık olan ekler."""
    out = {"jobs": {}, "readings": {}}
    if not EK:
        return out
    day = today_tr(now)
    for f in sorted(KLASOR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d["basla"] <= day <= d["bitir"]:
                jobs = {j["id"]: j for j in d["jobs"] if j["reading"] in d["readings"]}
                out["jobs"].update(jobs)
                out["readings"].update(d["readings"])
        except (OSError, ValueError, KeyError, TypeError):
            continue      # bozuk ek dosyası listeyi durdurmaz
    return out


def known() -> tuple:
    """Bütün eklerin (süresi geçmişler de) ilan numaraları ve okuma anahtarları."""
    ids, keys = set(), set()
    for f in sorted(KLASOR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            ids.update(j["id"] for j in d["jobs"])
            keys.update(d["readings"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return ids, keys


def without(prev: dict | None, blank) -> dict | None:
    """Saklanan liste, ekler ayrılmış: yalnızca ekten gelen ilan çıkar; ekin şartlarıyla yayımlanmış e-Şube ilanı sayfası
    okunmamış haline döner (blank: oku.new_job), böylece sayfası okunur."""
    if prev is None:
        return None
    ids, keys = known()
    if not ids:
        return prev
    jobs = []
    for j in prev["jobs"]:
        if j["id"] in ids and j.get("reading") in keys:
            if not j.get("detailKey"):
                continue
            j = dict(blank(**{k: j[k] for k in LISTED if k in j}), kind=j.get("kind"))
        jobs.append(j)
    return dict(prev, jobs=jobs)


def into(doc: dict, now: dt.datetime) -> dict:
    """Yayımlanacak liste: açık ekler eklenmiş. doc değişmez."""
    ek = load(now)
    if not ek["jobs"]:
        return doc
    jobs, used, seen = [], set(), set()
    for j in doc["jobs"]:
        e = ek["jobs"].get(j["id"])
        if e is not None:
            seen.add(j["id"])
            if not (j.get("detailLoaded") and j.get("reading")):
                # e-Şube'nin kaydı var, okuması henüz yok: kaydın kendi alanları, ekin şartları.
                j = {**e, **{k: j[k] for k in LISTED if j.get(k) not in (None, "")}}
                used.add(e["reading"])
        jobs.append(j)
    for i, e in ek["jobs"].items():
        if i not in seen:
            jobs.append(dict(e))
            used.add(e["reading"])
    out = dict(doc, jobs=jobs)
    if used:
        out["readings"] = {**(doc.get("readings") or {}), **{k: ek["readings"][k] for k in used}}
    return out


def outage(raw: dict | None, prev: dict | None, since: dt.datetime | None, now: dt.datetime, hour) -> dict | None:
    """e-Şube'ye ulaşılamadığında yayımlanacak liste: son iyi liste ve açık ekler; ek yoksa None (liste olduğu gibi kalır)."""
    if raw is None or prev is None or not load(now)["jobs"]:
        return None
    out = into(prev, now)
    if since is not None and dt.timedelta(0) <= now - since <= dt.timedelta(hours=OUTAGE_HOURS):
        out["checked"] = hour(now)
    return out
