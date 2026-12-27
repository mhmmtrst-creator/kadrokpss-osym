"""Resmî ilandan alınan İŞKUR ilanları (2026-12-22, kullanıcı: "işkur görünsün artık … resmî gazeteden al gerekli bilgileri").

e-Şube açılmadan ya da kapalıyken de listede durması gereken büyük alımlar: iskur/ek/*.json. Bilgiler Resmî Gazete'deki ilandan
ve kurumun kadro dağılım tablosundan gelir (ilan numaraları e-Şube'nin kendi numaralarıdır); okumaları elle denetlenmiştir.

    {"basla": "2026-12-22", "bitir": "2026-12-28", "kaynak": "…", "jobs": [ilan, …], "readings": {anahtar: okuma}}

Kural: e-Şube'nin kendi kaydı her zaman üstündür. Aynı numara e-Şube listesinde çıkınca ilan onun adıyla, sayısıyla ve bağlantı
anahtarıyla yayımlanır; o ilanın sayfası okunup kendi okuması yapılana kadar buradaki şartlar durur, sonra bu dosya susar.
Dosyada "ustun": true yazıyorsa susmaz: e-Şube'nin okuması yapılsa da şartlar (reading) başvuru bitene kadar buradakilerdir, geri kalan her
şey e-Şube'nin kaydıdır (2026-12-22: okuyucu temizlik ve güvenlik ilanlarında öğrenimi boş bıraktı, herkes "Kısmen" gördü). İlanın kendi
okumasının anahtarı kept()'in "okuma" sözlüğünde durur; sayfa yeniden indirilmez, okuma yeniden ödenmez.
Okuyucunun kendi durumu (prev) bu ilanları görmez: without() listeyi okurken ayırır, into() yazarken ekler. e-Şube'deki sayfası
okunmuş ama kendi okuması henüz yapılmamış ilanın e-Şube kaydı ve e-Şube'de görülmüş numaralar ayrı dosyada durur (kept():
ai/iskur/ek-sayfa.json): sayfa bir kez indirilir, e-Şube'nin kaldırdığı ilan geri gelmez.
Kural dili (2026-12-25): ekin okumasının kuralları ai/iskur/kural/<anahtar>.json'daki yanıttan bağlanır (uygunluk.with_answer). Yanıtı
olmayan ek eski yolundan okunur: yeni ek eklenince yanıtı da okutulur.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

EK = True                 # False: liste yalnızca e-Şube'den
KLASOR = Path(__file__).resolve().parent / "ek"
KEYS = ("kind", "reading", "kodlu", "kod")
LISTED = ("id", "employer", "period", "workType", "openings", "scope", "il", "ilce", "deadline", "detailKey")


def today_tr(now: dt.datetime) -> str:
    return (now + dt.timedelta(hours=3)).date().isoformat()


def load(now: dt.datetime) -> dict:
    """{"jobs": {no: ilan}, "readings": {…}}: başvurusu bugün açık olan ekler."""
    out = {"jobs": {}, "readings": {}, "ustun": set(), "alimlar": []}
    if not EK:
        return out
    day = today_tr(now)
    for f in sorted(KLASOR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d["basla"] <= day <= d["bitir"]:
                jobs = {j["id"]: j for j in d["jobs"] if j["reading"] in d["readings"]}
                out["jobs"].update(jobs)
                out["alimlar"].append(set(jobs))
                out["readings"].update(d["readings"])
                if d.get("ustun") is True:
                    out["ustun"].update(jobs)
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


def pages(side) -> dict:
    return side["sayfa"] if isinstance(side, dict) and isinstance(side.get("sayfa"), dict) else {}


def own(side) -> dict:
    """{no: e-Şube ilanının kendi okuması}: üstün ekin şartlarıyla yayımlanan ilanlar."""
    return side["okuma"] if isinstance(side, dict) and isinstance(side.get("okuma"), dict) else {}


def met(side) -> set:
    return set(side["goruldu"]) if isinstance(side, dict) and isinstance(side.get("goruldu"), list) else set()


def kept(doc: dict, now: dt.datetime, side=None) -> dict:
    """Bir sonraki çalıştırmaya kalan: e-Şube'de görülmüş ek numaraları ve sayfası okunmuş, okuması bekleyen ilanların kendi kaydı."""
    extra = load(now)
    ek = extra["jobs"]
    mine = [j for j in doc["jobs"] if j["id"] in ek]
    out = {"goruldu": sorted((met(side) & set(ek)) | {j["id"] for j in mine}),
           "sayfa": {j["id"]: j for j in mine if j.get("detailLoaded") and not j.get("reading")}}
    read = {j["id"]: j["reading"] for j in mine if j["id"] in extra["ustun"] and j.get("detailLoaded") and j.get("reading")}
    return dict(out, okuma=read) if read else out


def without(prev: dict | None, blank, side=None) -> dict | None:
    """Saklanan liste, ekler ayrılmış: yalnızca ekten gelen ilan çıkar; ekin şartlarıyla yayımlanmış e-Şube ilanı kendi kaydına
    döner (side: kept()); kaydı yoksa sayfası okunmamış sayılır (blank: oku.new_job), böylece sayfası okunur."""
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
            listed, page, key = {k: j[k] for k in LISTED if k in j}, pages(side).get(j["id"]), own(side).get(j["id"])
            if isinstance(key, str) and j.get("detailLoaded"):
                j = dict(j, reading=key)
            else:
                j = {**page, **listed} if isinstance(page, dict) else dict(blank(**listed), kind=j.get("kind"))
        jobs.append(j)
    return dict(prev, jobs=jobs)


def into(doc: dict, now: dt.datetime, side=None) -> dict:
    """Yayımlanacak liste: açık ekler eklenmiş. doc değişmez. e-Şube alımın en az yarısını listelerken daha önce görülmüş bir numara
    listede yoksa (side: kept()) ilan kaldırılmıştır, eklenmez. Her alım kendi başına sayılır (2026-12-28: Türkşeker'in 78 ilanı
    listedeyken eksik okunan 77 Sağlık Bakanlığı ilanı kaldırılmış sayıldı)."""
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
                j = {**e, **{k: j[k] for k in LISTED + ("kind", "kodlu", "kod") if j.get(k) not in (None, "")}}
                used.add(e["reading"])
            elif j["id"] in ek["ustun"]:
                j = dict(j, reading=e["reading"])
                used.add(e["reading"])
        jobs.append(j)
    gone = set().union(*(ids & (met(side) - seen) for ids in ek["alimlar"] if 2 * len(ids & seen) >= len(ids)))
    for i, e in ek["jobs"].items():
        if i not in seen and i not in gone:
            jobs.append(dict(e))
            used.add(e["reading"])
    out = dict(doc, jobs=jobs)
    if used:
        import uygunluk
        out["readings"] = {**(doc.get("readings") or {}), **{k: uygunluk.with_answer(ek["readings"][k], k) for k in used}}
    return out


def outage(raw: dict | None, prev: dict | None, since: dt.datetime | None, now: dt.datetime, hour, side=None) -> dict | None:
    """e-Şube'ye ulaşılamadığında yayımlanacak liste: son iyi liste ve açık ekler; ek yoksa None (liste olduğu gibi kalır).
    Ek açıkken liste, kesinti ne kadar sürerse sürsün taze sayılır (telefon 3 saatten eskisini almaz, ekler de düşerdi)."""
    if raw is None or prev is None or not load(now)["jobs"]:
        return None
    out = into(prev, now, side)
    if since is not None and since <= now:
        out["checked"] = hour(now)
    return out
