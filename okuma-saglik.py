"""Mac okumasının sağlık kontrolü (okuma-saglik.yml, 2026-12-14). Hata verirse GitHub depo sahibine e-posta atar.

Mac'in yapay zekâ okuması 2026-12-11 21:12 – 12-14 15:15 arasında hiçbir ilanı okuyamadı ve bunu kimse fark etmedi.
Okuyucu (yapay_zeka/okuyucu.py) durumunu ai/saglik.json'a yazar; bu betik:
- push (ai/saglik.json değişti): okuma "bozuk"a yeni döndüyse hata verir, hatanın metniyle;
- schedule (2 saatte bir): Mac'in nabzı 4 saatten eskiyse (Mac kapalı, internetsiz ya da GitHub'a ulaşamıyor) ilk fark
  edildiğinde bir kez hata verir; sorun sürerse her sabah (06-07 UTC, Türkiye'de 09-10) bir kez daha hatırlatır.
- push: bir ilanın okuması durduğu halde şartları kural olarak yazılamadıysa ("kural", kural_is.unruled; 2026-12-26) o ilan için bir kez
  hata verir: telefonlar onu eski yolundan değerlendirir, bakılması gerekir.
Dosyadaki "uyarilar" (2026-12-15: asıl ilanı seçilemeyen süre uzatım ilanları), "kural", "sinama" (yayından önceki deneme yapılamıyor), "sira" (Claude'un sırası tıkandı, sira.py) ve "denetim" (denetim durdu) her çalışmada
uyarı olarak yazılır; e-posta göndermez, işi hata vermez.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

PATH = "ai/saglik.json"
NOW = datetime.fromisoformat(os.environ["SAGLIK_SIMDI"]) if os.environ.get("SAGLIK_SIMDI") else datetime.now(timezone.utc)


def load(text: str) -> dict:
    try:
        v = json.loads(text)
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def hours_since(iso):
    try:
        return (NOW - datetime.fromisoformat(str(iso).replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        return None


def git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def previous() -> dict:
    """Yüklemeden önceki ai/saglik.json (bir yüklemede birkaç kayıt olabilir); alınamazsa bir önceki kayıttaki."""
    base = os.environ.get("BEFORE", "")
    if not base or not base.strip("0") or git("cat-file", "-e", f"{base}^{{commit}}").returncode:
        if base and base.strip("0"):
            git("fetch", "-q", "--depth=1", "origin", base)
        if not base or not base.strip("0") or git("cat-file", "-e", f"{base}^{{commit}}").returncode:
            base = "HEAD~1"
    p = git("show", f"{base}:{PATH}")
    return load(p.stdout) if p.returncode == 0 else {}


def ruleless(h: dict) -> set:
    """Şartları yazılamayan ilanların kimlikleri ("KURUM (a1b2c3d4): neden; …")."""
    return set(re.findall(r"\((\w{8})\):", str(h.get("kural") or "")))


cur = load(open(PATH, encoding="utf-8").read()) if os.path.exists(PATH) else {}
problems = []
error = f"{cur.get('hata') or 'hata metni yok'} (ilk hata: {cur.get('hata_baslangici') or '?'} UTC)"
if os.environ.get("EVENT") == "push":
    if cur.get("durum") == "bozuk" and previous().get("durum") != "bozuk":
        problems.append(("Mac ilanları okuyamıyor", error))
    if ruleless(cur) - ruleless(previous()):
        problems.append(("Şartları yazılamayan ilan var", cur["kural"]))
else:
    age = hours_since(cur.get("nabiz", ""))
    morning = NOW.hour in (6, 7)
    if age is None or age >= 4:
        if age is None or age < 6.5 or morning:
            since = "hiç" if age is None else f"{age:.0f} saattir"
            problems.append(("Mac'ten haber yok", f"Mac'in okuyucusu {since} haber vermedi: Mac kapalı, internetsiz ya da GitHub'a"
                             f" ulaşamıyor olabilir. Son başarılı okuma: {cur.get('son_okuma') or '?'} UTC"))
    elif cur.get("durum") == "bozuk" and morning:
        problems.append(("Mac hâlâ ilanları okuyamıyor", error))
for text in [*(cur.get("uyarilar") or []), *(cur[k] for k in ("kural", "sinama", "sira", "denetim") if cur.get(k))]:
    print(f"::warning title=Mac okumasında elle bakılacak durum::{text}")
for title, text in problems:
    print(f"::error title={title}::{text}")
if problems:
    sys.exit(1)
print(f"Uyarı gerekmiyor: durum {cur.get('durum', '?')}, nabız {cur.get('nabiz', '?')}, son okuma {cur.get('son_okuma', '?')}")
