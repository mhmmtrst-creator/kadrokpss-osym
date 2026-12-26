"""okuma-saglik.py testleri (GitHub'daki sağlık kontrolü): python -I yapay_zeka/test_saglik.py. Geçici bir depoda çalışır, ağa çıkmaz."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "okuma-saglik.py"
GOOD = {"durum": "iyi", "hata": "", "son_okuma": "2026-12-26T06:00:00Z", "nabiz": "2026-12-26T06:00:00Z"}


class Mail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "ai").mkdir()
        self.git("init", "-q")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *a) -> str:
        return subprocess.run(["git", "-c", "user.name=deneme", "-c", "user.email=deneme@example.invalid", *a], cwd=self.root, capture_output=True, text=True, check=True).stdout.strip()

    def check(self, before: dict, now: dict, event: str = "push", at: str = "2026-12-26T07:00:00+00:00") -> tuple:
        for d in (before, now):
            (self.root / "ai/saglik.json").write_text(json.dumps(d), encoding="utf-8")
            self.git("add", "ai")
            self.git("commit", "-q", "--allow-empty", "-m", "kayıt")
        env = dict(os.environ, EVENT=event, BEFORE=self.git("rev-parse", "HEAD~1"), SAGLIK_SIMDI=at)
        p = subprocess.run([sys.executable, "-I", str(SCRIPT)], cwd=self.root, env=env, capture_output=True, text=True)
        return p.returncode, p.stdout

    def test_a_listing_without_rules_is_mailed_once(self):
        one, two = "BİR KURUM (a1b2c3d4): 1/3 kadro, okunamadı", "İKİ KURUM (b2c3d4e5): 2/2 kadro, gönderilemedi"
        code, out = self.check(GOOD, {**GOOD, "kural": one})
        self.assertEqual(1, code)
        self.assertIn(f"::error title=Şartları yazılamayan ilan var::{one}", out)
        for before, now in ((one, one), (one, one.replace("okunamadı", "sırada")), (f"{one}; {two}", two), (one, "")):       # yeni ilan yok
            self.assertEqual(0, self.check({**GOOD, "kural": before}, {**GOOD, "kural": now})[0], (before, now))
        self.assertEqual(1, self.check({**GOOD, "kural": one}, {**GOOD, "kural": f"{one}; {two}"})[0])
        code, out = self.check(GOOD, {**GOOD, "kural": one}, "schedule")        # iki saatlik kontrol e-posta göndermez, uyarı yazar
        self.assertEqual(0, code)
        self.assertIn("::warning", out)

    def test_the_old_alarms_stay(self):
        bad = {**GOOD, "durum": "bozuk", "hata": "portal açılmadı"}
        self.assertEqual([1, 0, 1], [self.check(GOOD, bad)[0], self.check(bad, bad)[0], self.check(bad, bad, "schedule")[0]])
        self.assertEqual(0, self.check(bad, bad, "schedule", "2026-12-26T09:30:00+00:00")[0])     # sabah dışında yeniden hatırlatılmaz
        self.assertEqual(1, self.check(GOOD, GOOD, "schedule", "2026-12-26T11:00:00+00:00")[0])    # beş saattir haber yok
        self.assertEqual(0, self.check(GOOD, GOOD)[0])


if __name__ == "__main__":
    unittest.main()
