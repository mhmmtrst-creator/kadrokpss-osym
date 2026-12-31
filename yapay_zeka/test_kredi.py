"""kredi.py testleri: python -I yapay_zeka/test_kredi.py. Ağa çıkmaz; saat ve durum dosyaları sahtedir."""
import datetime as dt
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akademik  # noqa: E402
import kredi  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402

READ, RULES = 45.2056, 40.0328      # 31 Aralık 2026 13.24'te iki sayaç; hesapta 18,27 $ vardı


class Credit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        (self.out / "ilan").mkdir()
        (self.out / "kural").mkdir()
        for target, name, value in ((okuyucu, "OUT", self.out), (okuyucu, "STATE", self.out / "durum.json"), (okuyucu, "RESULTS", self.out / "ilan"),
                                    (okuyucu, "HEALTH", self.out / "saglik.json"), (kural_is, "STATE", self.out / "kural/durum.json"), (kredi, "ON", True),
                                    (akademik, "AKADEMIK", True)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.at(12, 31, 13, 24, year=2026)
        self.files(READ, RULES)

    def at(self, month, day, hour=0, minute=5, year=2027):
        p = mock.patch.object(okuyucu, "tr_now", lambda: dt.datetime(year, month, day, hour, minute, tzinfo=okuyucu.TR))
        p.start()
        self.addCleanup(p.stop)

    def files(self, read, rules, **more):
        """Sayaçlar yalnızca toplanır; hangi aya yazıldıkları önemsiz."""
        self.reader = {"pending": [], "attempts": {}, "spent": {"2026-11": 9.1118, "2026-12": read - 9.1118}, "listings": {}, **more}
        self.rules = {"pending": [], "attempts": {}, "spent": {"2026-12": rules}}
        (self.out / "durum.json").write_text(json.dumps(self.reader), encoding="utf-8")
        (self.out / "kural/durum.json").write_text(json.dumps(self.rules), encoding="utf-8")

    def test_the_credit_runs_from_the_fourteenth_to_the_fourteenth(self):
        d = lambda *a: dt.datetime(*a, tzinfo=okuyucu.TR)     # noqa: E731
        for now, start, end in ((d(2026, 12, 31, 13, 24), (12, 14), (1, 14)), (d(2027, 1, 14, 20, 16), (12, 14), (1, 14)), (d(2027, 1, 14, 20, 17), (1, 14), (2, 14)),
                                (d(2027, 3, 1), (2, 14), (3, 14)), (d(2027, 12, 20), (12, 14), (1, 14)), (d(2027, 1, 31, 23, 59), (1, 14), (2, 14))):
            a, b = kredi.period(now)
            self.assertEqual((start, end, (20, 17), True), ((a.month, a.day), (b.month, b.day), (b.hour, b.minute), a <= now < b), now)

    def test_what_is_left_follows_both_counters(self):
        self.assertAlmostEqual(18.27, kredi.left(), 3)
        self.files(READ + 1.5, RULES + 2)
        self.assertAlmostEqual(14.77, kredi.left(), 3)
        self.assertAlmostEqual(14.77, kredi.left(self.reader, self.rules), 3)
        self.assertEqual(math.inf, self.off(kredi.left))

    def off(self, f, *a):
        with mock.patch.object(kredi, "ON", False):
            return f(*a)

    def test_the_new_credit_is_counted_from_the_first_run_after_the_renewal(self):
        self.files(50, 45)
        self.at(1, 14, 20, 15)
        kredi.mark(self.reader)
        self.assertNotIn("kredi", self.reader)
        self.at(1, 14, 20, 30)
        kredi.mark(self.reader)
        self.assertEqual({"2027-01-14": 95.0}, self.reader["kredi"])
        self.files(52, 46, kredi=self.reader["kredi"])
        kredi.mark(self.reader)                                         # dönem boyunca aynı kalır
        self.assertEqual(({"2027-01-14": 95.0}, 97.0), (self.reader["kredi"], round(kredi.left(), 4)))
        self.at(2, 14, 21, 0)
        kredi.mark(self.reader)
        self.assertEqual(({"2027-02-14": 98.0}, 100.0), (self.reader["kredi"], round(kredi.left(self.reader), 4)))

    def test_the_night_of_the_new_year(self):
        """Ocak'ın yeni sınırı 90 $, bekleyen 151 üniversite ilanı var; kredi 18 $: memur ve İŞKUR'a ayrılır."""
        self.at(1, 1)
        self.assertEqual(90.0, kural_is.limit())
        self.assertEqual(0, kural_is.room(self.rules))
        self.assertTrue(kural_is.waits({"result": {"academic": True}}, self.rules))
        self.assertFalse(kural_is.waits({"result": {}}, self.rules))
        self.assertEqual(280, self.off(kural_is.room, self.rules))       # yalnızca ayın sınırına bakılsaydı hepsi giderdi
        self.assertGreater(kredi.first_readings(self.reader), 0)

    def test_quiet_days_leave_room_and_busy_days_take_it(self):
        self.at(1, 12)
        self.files(READ + 5, RULES + 5)                                 # 8,27 $ kaldı, 2,8 gün: ayrılan 2 + 4,4
        self.assertTrue(5 <= kural_is.room(self.rules) <= 12, kural_is.room(self.rules))
        self.files(READ + 8, RULES + 8)                                 # 2,27 $ kaldı
        self.assertEqual((0, 0), (kural_is.room(self.rules), kredi.first_readings(self.reader)))
        self.assertIn("2 $ kaldı, 14.01.2027 20.17", kredi.report(self.reader))
        self.files(READ + 5, RULES + 5)
        self.assertEqual("", kredi.report(self.reader))

    def test_after_the_renewal_every_waiting_listing_fits(self):
        self.files(READ + 6, RULES + 11, kredi={"2027-01-14": round(READ + RULES + 17, 4)})
        self.rules["spent"] = {"2026-12": RULES, "2027-01": 11.0}
        self.at(1, 14, 20, 30)
        self.assertGreater(kural_is.room(self.rules), 200)
        self.assertGreater(kredi.first_readings(self.reader), 500)

    def test_first_readings_of_universities_wait_and_civil_servants_do_not(self):
        self.files(READ + 8, RULES + 8)
        rows = [{"id": f"{i}", "institution": "X ÜNİVERSİTESİ", "title": "3 ÖĞRETİM ÜYESİ ALACAK", "range": "", "href": "x"} for i in range(4)]
        web, sent = mock.Mock(), []
        web.open.return_value.read.return_value = b"%PDF-1.4"
        client = NS(messages=NS(batches=NS(create=lambda requests: sent.append([r["custom_id"] for r in requests]) or NS(id="b"))))
        self.reader.update(akademik_config=akademik.config_key())
        with mock.patch.object(okuyucu, "opener", lambda: web), mock.patch.object(okuyucu.time, "sleep"):
            self.assertEqual(0, akademik.submit(client, self.reader, rows, False, 25))
            self.assertEqual(["okunmayacak"] * 4, [akademik.status(l, self.reader) for l in rows])      # telefon beklemeden kendisi okur
            with mock.patch.object(kredi, "first_readings", lambda _s: 3):
                self.assertEqual("okunuyor", akademik.status(rows[0], self.reader))
                self.assertEqual(3, akademik.submit(client, self.reader, rows, False, 25))
            self.assertEqual([["0", "1", "2"]], sent)
            self.reader["pending"] = []
            self.assertEqual(4, self.off(akademik.submit, client, self.reader, rows, False, 25))

    def test_a_missing_or_broken_file_counts_as_nothing(self):
        (self.out / "kural/durum.json").write_text("{yarım", encoding="utf-8")
        self.assertAlmostEqual(18.27 + RULES, kredi.left(), 3)
        (self.out / "durum.json").unlink()
        self.assertAlmostEqual(18.27 + 85.2384, kredi.left(), 3)


if __name__ == "__main__":
    unittest.main()
