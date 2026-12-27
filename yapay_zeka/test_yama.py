"""yama.py: elle düzeltilen bilgiler okumanın yerine yazılır, ilanın gerisi değişmez."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import kural  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402
import yama  # noqa: E402

LID = "66ae4973c41c21f7924c"


def rec(**result) -> dict:
    return {"id": LID, "institution": "K", "title": "T", "range": "", "result": {"apply_end": "2026-12-28", "positions": [
        {"title": "Memur", "count": 1, "departments": [], "education": ["LISANS"]}, {"title": "Şoför", "count": 2, "departments": []}], **result}}


class Patch(unittest.TestCase):
    def table(self, *rows):
        f = Path(tempfile.mkdtemp()) / "yama.json"
        f.write_text(json.dumps({LID: list(rows)}), encoding="utf-8")
        for p in (mock.patch.object(yama, "FILE", f), mock.patch.object(yama, "_seen", {})):
            p.start()
            self.addCleanup(p.stop)

    HOUR = {"yer": "result", "alan": "apply_end_hour", "eski": None, "yeni": "13:00", "gun": "2026-12-28", "ilan": "saat 13:00'te sona erecektir"}

    def test_a_missing_hour_is_written_and_nothing_else_changes(self):
        self.table(self.HOUR)
        old, new = rec(), kural_is.stripped(rec())
        self.assertEqual("13:00", new["result"].pop("apply_end_hour"))
        self.assertEqual(old, new)
        self.assertEqual(kural.fingerprint(old), kural.fingerprint(kural_is.stripped(rec())))

    def test_a_reading_that_says_it_itself_is_left_alone(self):
        self.table(self.HOUR)
        self.assertEqual("16:00", kural_is.stripped(rec(apply_end_hour="16:00"))["result"]["apply_end_hour"])

    def test_the_hour_does_not_follow_an_extended_last_day(self):
        self.table(self.HOUR)
        self.assertNotIn("apply_end_hour", kural_is.stripped(rec(apply_end="2027-01-05"))["result"])

    def test_one_post_by_its_number(self):
        self.table({"yer": "positions/2", "alan": "okul", "eski": None, "yeni": "ILKOGRETIM", "ilan": ""},
                   {"yer": "positions/9", "alan": "okul", "eski": None, "yeni": "ILKOGRETIM", "ilan": ""})
        self.assertEqual([None, "ILKOGRETIM"], [p.get("okul") for p in kural_is.stripped(rec())["result"]["positions"]])

    def test_the_same_reading_twice_is_the_same(self):
        self.table(self.HOUR, {"yer": "positions/1", "alan": "education", "eski": ["LISANS"], "yeni": ["LISANS", "DOKTORA"], "ilan": ""})
        once = kural_is.stripped(rec())
        self.assertEqual(once, kural_is.stripped(once))

    def test_a_broken_table_changes_nothing(self):
        self.table(self.HOUR)
        yama.FILE.write_text("{", encoding="utf-8")
        self.assertEqual(rec(), kural_is.stripped(rec()))

    def test_the_written_table(self):
        """Dosyadaki her satır tanınan bir yere, geçerli bir değerle yazılmış; kadro listesi elle değişen ilanın kural yanıtı yeni listenindir."""
        lists = set()
        for lid, rows in json.loads(Path(yama.__file__).with_name("yama.json").read_text(encoding="utf-8")).items():
            self.assertRegex(lid, r"^[0-9a-f]{20}$")
            for p in rows:
                self.assertRegex(p["yer"], r"^(result|akademik|(positions|rows)/[1-9]\d*)$", lid)
                self.assertNotEqual(p["eski"], p["yeni"], lid)
                self.assertTrue(p["ilan"], lid)
                if p["alan"] in {"positions", "rows", "title", "code", "place", "places", "count", "departments", "any_department"}:
                    lists.add(lid)
                if p["alan"] == "apply_end_hour":
                    self.assertTrue(p["yeni"] is None or okuyucu.hour(p["yeni"]) == p["yeni"], lid)
                    self.assertTrue(re.fullmatch(r"\d{4}-\d{2}-\d{2}", p["gun"]), lid)
        for lid in lists:
            # İmza eski listenin kalırsa ilan yeniden (paralı) okutulur ve elle yazılan yanıtın üstüne yazılır.
            r = okuyucu.stored(lid)
            if r:
                self.assertEqual(kural.fingerprint(kural_is.stripped(r)), (kural_is.answer(lid) or {}).get("imza"), lid)


if __name__ == "__main__":
    unittest.main()
