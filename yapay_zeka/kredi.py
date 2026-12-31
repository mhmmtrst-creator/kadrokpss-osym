"""Claude kredisi yenilenene kadar yetsin (31 Aralık 2026, kullanıcı: "aman dikkatli kullan 14 ocağa kadar").

Aboneliğin her ay verdiği 100 $ ay başında değil, ayın 14'ü 20.17'de yenilenir ve artanı yanar. Hesapta kart yok: kredi biterse yenilenene kadar
hiçbir ilan okunmaz, memur ilanları da. okuyucu ile kural_is'in aylık sınırları bunu görmez: yıl sonunda iki günde 232 üniversite ilanı okununca
14 Ocak'a 18,27 $ kaldı; bekleyen 151'inin kuralları da o gece okunsa (30 $) kredi sabaha biterdi.

Kural: yenilenene kadar memur ve İŞKUR ilanlarına yetecek para (günde NEED_USD) ayrılır. Üniversite ilanlarının ilk okuması (akademik.py) bunun
üstünde kalanla, kurallarının okunması (kural_is.room) ilk okumaların payı (FIRST_USD) da ayrıldıktan sonra kalanla yapılır. Memur ve İŞKUR ilanları
hiç beklemez. İlan açılmayan günler (tatil) payı kendiliğinden büyütür; son günlerde artan para da üniversite ilanlarına gider, yanmaz.

Kalan kredi API'den sorulamıyor: son ölçümden (MEASURED) beri iki sayacın (ai/durum.json, ai/kural/durum.json) artışı düşülür. Kredi satın alınırsa
ya da anahtar başka bir işte kullanılırsa platform.claude.com > Faturalandırma'daki kalan tutar MEASURED'a yeniden yazılır; o andaki sayaç toplamını
"python -I kredi.py" söyler. ON = False: kredi hesaba katılmaz."""
from __future__ import annotations

import datetime as dt
import functools
import json
import math

ON = True
GRANT_USD = 100.0
RENEWS = {"day": 14, "hour": 20, "minute": 17, "second": 0, "microsecond": 0}      # Türkiye saati
MEASURED = {"2026-12-14": (18.27, 85.2384)}     # dönemin ilk günü: (hesapta görülen kalan, o andaki sayaç toplamı); 31 Aralık 13.24
# Aralık 2026'nın olağan günleri (17-29 Aralık): günde 4,8 memur ilanı (iki okuması 0,14 $) ve İŞKUR 0,3 $; 7 üniversite ilanı (ilk okuması 0,065 $).
NEED_USD = 1.1
FIRST_USD = 0.45
READING_USD = 0.07      # bir üniversite ilanının ilk okuması
RESERVE_USD = 2.0


def period(now: dt.datetime | None = None) -> tuple:
    """İçinde bulunulan kredi döneminin başı ve sonu."""
    import okuyucu
    now = now or okuyucu.tr_now()
    start = now.replace(**RENEWS)
    if now < start:
        start = (start.replace(day=1) - dt.timedelta(days=1)).replace(day=RENEWS["day"])
    return start, (start.replace(day=28) + dt.timedelta(days=7)).replace(day=RENEWS["day"])


@functools.lru_cache(maxsize=4)
def _read(path: str, _stamp) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _state(path) -> dict:
    """Durum dosyası; yoksa ya da okunamıyorsa boş (bozuk durumun işi okuyucuda: read_state_file)."""
    try:
        st = path.stat()
        return _read(str(path), (st.st_mtime_ns, st.st_size))
    except (OSError, ValueError):
        return {}


def counters(reader: dict | None = None, rules: dict | None = None) -> float:
    """İki sayacın bugüne kadarki toplamı; verilmeyen durum dosyasından okunur."""
    import okuyucu
    reader = _state(okuyucu.STATE) if reader is None else reader
    rules = _state(okuyucu.OUT / "kural" / "durum.json") if rules is None else rules
    return sum(sum((s.get("spent") or {}).values()) for s in (reader, rules))


def mark(reader: dict) -> None:
    """Yeni dönemin ilk çalıştırması o ana kadarki toplamı yazar ("kredi"); dönemin harcaması ondan sonrasıdır."""
    key = period()[0].date().isoformat()
    if ON and key not in MEASURED and key not in (reader.get("kredi") or {}):
        reader["kredi"] = {key: round(counters(reader), 4)}


def left(reader: dict | None = None, rules: dict | None = None) -> float:
    """Hesapta kalan kredi (hesapla bulunur)."""
    import okuyucu
    if not ON:
        return math.inf
    key, total = period()[0].date().isoformat(), counters(reader, rules)
    marks = (_state(okuyucu.STATE) if reader is None else reader).get("kredi") or {}
    usd, base = MEASURED.get(key) or (GRANT_USD, marks.get(key, total))
    return usd - (total - base)


def days_left() -> float:
    import okuyucu
    now = okuyucu.tr_now()
    return (period(now)[1] - now).total_seconds() / 86400


def spare(per_day: float, reader: dict | None = None, rules: dict | None = None) -> float:
    """Yenilenene kadar her güne per_day ayrılınca artan para (eksi olabilir)."""
    return left(reader, rules) - RESERVE_USD - days_left() * per_day


def first_readings(reader: dict) -> float:
    """Şimdi kaç üniversite ilanının ilk okuması gönderilebilir; yoldakilerin parası henüz yazılmadı."""
    going = sum(len(p.get("ids") or []) for p in reader.get("pending") or [] if p.get("kip") == "akademik")
    usd = spare(NEED_USD, reader)
    return usd if usd == math.inf else max(0, math.floor(usd / READING_USD) - going)


def report(reader: dict) -> str:
    """ai/saglik.json'a not (günlük bakış için, e-posta göndermez): kalan para memur ve İŞKUR ilanlarına bile yetmeyecek gibiyse; yoksa boş."""
    usd = left(reader)
    return "" if usd >= days_left() * NEED_USD else f"Claude kredisi az: yaklaşık {max(0.0, usd):.0f} $ kaldı, {period()[1]:%d.%m.%Y %H.%M}'de yenilenir"


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I betiğin klasörünü yola eklemez
    print(f"kalan yaklaşık {left():.2f} $ | {period()[1]:%d.%m.%Y %H.%M}'de yenilenir | sayaç toplamı {counters():.4f}")
    print(f"şimdi gönderilebilecek üniversite ilanı: ilk okuma {first_readings(_state(__import__('okuyucu').STATE)):.0f}")
