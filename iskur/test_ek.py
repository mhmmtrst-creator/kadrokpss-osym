"""iskur/ek.py testleri: python -I iskur/test_ek.py. e-Şube yerine test_oku'nun sahte sitesi; ücretli okuyucuya ulaşılmaz."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ek  # noqa: E402

REAL = ek.KLASOR
import test_oku as t  # noqa: E402  (UYGUNLUK = False, ücretli okuyucu kapalı)
import oku  # noqa: E402

KEY = "a" * 20


def extra(i="00009990001", **kw):
    j = {"id": i, "occupation": "Temizlik Görevlisi", "employer": "SAĞLIK BAKANLIĞI", "period": "Daimi", "openings": 18, "scope": "İl Geneli Başvuru",
         "il": "ADANA", "ilce": "", "deadline": "2026-12-28", "method": "LOTTERY", "specialTerms": "şartlar", "detailLoaded": True, "detailKey": "",
         "kind": "GENERAL", "reading": KEY, "kodlu": ["ikamet"], "kod": [{"tur": "ikamet", "iller": ["Adana"]}], "workType": ""}
    return {**j, **kw}


class Down:
    requests = traffic = 0

    def search_kamu(self, *_):
        raise ConnectionError("[Errno 54] Connection reset by peer")

    def close(self):
        pass




class EkRun(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        out = Path(self.dir.name) / "ai" / "iskur"
        self.saved = (oku.LISTE, oku.SAGLIK, oku.PACE, oku.AYRINTI, ek.KLASOR, ek.EK)
        oku.LISTE, oku.SAGLIK, oku.PACE, oku.AYRINTI = out / "liste.json", out / "saglik.json", 0, out / "ayrinti.json"
        ek.KLASOR, ek.EK = Path(self.dir.name) / "ek", True
        ek.KLASOR.mkdir()
        self.w = t.World()
        self.now = dt.datetime(2026, 12, 18, 12, 5, tzinfo=dt.timezone.utc)
        self.put([extra()], basla="2026-12-18")

    def tearDown(self):
        oku.LISTE, oku.SAGLIK, oku.PACE, oku.AYRINTI, ek.KLASOR, ek.EK = self.saved
        self.dir.cleanup()

    def put(self, jobs, basla="2026-12-22", bitir="2026-12-28", **kw):
        (ek.KLASOR / "a.json").write_text(json.dumps({"basla": basla, "bitir": bitir, "jobs": jobs, "readings": {KEY: {"id": KEY}}, **kw}), encoding="utf-8")

    def go(self, minutes=0, down=False):
        self.now += dt.timedelta(minutes=minutes)
        self.w.posts = self.w.details = 0
        return oku.run(180.0, False, site_factory=(Down if down else lambda: t.FakeSite(self.w)), clock=lambda: self.now, log=lambda *_: None)

    def liste(self):
        return json.loads(oku.LISTE.read_text(encoding="utf-8"))

    def job(self, i="00009990001"):
        return next((j for j in self.liste()["jobs"] if j["id"] == i), None)

    def test_added_beside_the_sites_own_jobs_and_checks_stay_light(self):
        self.assertTrue(self.go()["full"])
        self.assertEqual(46, len(self.liste()["jobs"]))
        self.assertEqual([KEY], list(self.liste()["readings"]))
        self.go(15)
        r = self.go(15)
        self.assertFalse(r["full"])                       # ekin anahtarsız ilanı her seferinde tam okuma istetmez
        self.assertEqual(45, r["jobs"])
        self.assertEqual(46, len(self.liste()["jobs"]))
        self.assertNotIn("00009990001", oku.AYRINTI.read_text(encoding="utf-8"))

    def test_published_while_the_site_is_down(self):
        self.put([extra()], basla="2026-12-19")
        self.go()
        self.assertIsNone(self.job())
        self.now = dt.datetime(2026, 12, 18, 21, 5, tzinfo=dt.timezone.utc)   # Türkiye'de 19 Aralık 00:05
        r = self.go(down=True)
        self.assertFalse(r["ok"])
        self.assertEqual("hata", json.loads(oku.SAGLIK.read_text(encoding="utf-8"))["durum"])
        self.assertEqual("GENERAL", self.job()["kind"])
        self.assertEqual("2026-12-18T21:00:00Z", self.liste()["checked"])     # telefon listeyi alır
        before = oku.LISTE.read_text(encoding="utf-8")
        self.go(15, down=True)
        self.assertEqual(before, oku.LISTE.read_text(encoding="utf-8"))       # saat değişmedikçe dosya değişmez
        self.go(60 * 25, down=True)
        self.assertEqual("2026-12-19T22:00:00Z", self.liste()["checked"])     # ek açıkken uzun kesintide de telefon listeyi alır
        self.assertEqual(45, self.go(15)["jobs"])                             # site dönünce olağan okuma
        self.assertEqual(46, len(self.liste()["jobs"]))

    def test_down_without_an_open_extra_leaves_the_list(self):
        self.put([extra()], basla="2026-12-22")
        self.go()
        before = oku.LISTE.read_text(encoding="utf-8")
        self.go(60, down=True)
        self.assertEqual(before, oku.LISTE.read_text(encoding="utf-8"))

    def test_the_sites_own_record_takes_over(self):
        real = "00009941874"                              # sahte sitenin ilk ilanı
        self.put([extra(real)], basla="2026-12-18")
        self.go()
        j = self.job(real)
        self.assertEqual(45, len(self.liste()["jobs"]))
        self.assertEqual(("YUNAK BELEDİYE BAŞKANLIĞI", "KONYA", KEY), (j["employer"], j["il"], j["reading"]))
        self.assertTrue(j["detailKey"])
        prev = ek.without(oku.load_list(), oku.new_job)
        k = next(x for x in prev["jobs"] if x["id"] == real)
        self.assertFalse(k["detailLoaded"])               # sayfası okunmamış sayılır: okunur
        self.assertIsNone(k["reading"])
        doc = {"jobs": [dict(k, detailLoaded=True, reading="b" * 20, specialTerms="kendi")], "readings": {"b" * 20: {}}}
        self.assertEqual(doc, {**ek.into(doc, self.now)})  # kendi okuması gelince ek susar

    def test_a_page_waiting_for_its_reading_is_downloaded_once(self):
        real = "00009941874"
        self.put([extra(real)], basla="2026-12-18")
        pages = [self.go()["details"]]
        for _ in range(4):
            self.go(15)
            pages.append(self.w.details)
        self.assertEqual([KEY], [self.job(real)["reading"]])                  # şartlar hâlâ ekin
        self.assertEqual(45, len(self.liste()["jobs"]))
        side = json.loads(oku.ek_side().read_text(encoding="utf-8"))
        self.assertEqual([real], side["goruldu"])
        self.assertTrue(side["sayfa"][real]["detailLoaded"])
        self.assertIsNone(side["sayfa"][real]["reading"])
        self.assertEqual(0, pages[-1], pages)
        prev = ek.without(oku.load_list(), oku.new_job, side)
        self.assertEqual(side["sayfa"][real]["specialTerms"], next(j for j in prev["jobs"] if j["id"] == real)["specialTerms"])

    def test_checked_conditions_stay_over_the_sites_own_reading(self):
        real, mine = "00009941874", "b" * 20
        self.put([extra(real)], basla="2026-12-18", ustun=True)
        own = oku.new_job(id=real, occupation="Beden İşçisi", employer="T.C. SAĞLIK BAKANLIĞI", il="KONYA", detailKey="k", deadline="2026-12-28",
                          detailLoaded=True, specialTerms="kendi", kind="GENERAL", reading=mine)
        other = oku.new_job(id="5", detailKey="k", detailLoaded=True, reading="c" * 20)
        doc = {"jobs": [own, other], "readings": {mine: {"id": mine}, "c" * 20: {}}}
        out = ek.into(doc, self.now)
        self.assertEqual([dict(own, reading=KEY), other], out["jobs"])         # yalnızca şartlar ekin, gerisi e-Şube'nin
        self.assertIn(KEY, out["readings"])
        side = ek.kept(doc, self.now)
        self.assertEqual({real: mine}, side["okuma"])
        self.assertEqual(doc["jobs"], ek.without(out, oku.new_job, side)["jobs"])   # sonraki çalıştırma ilanın kendi okumasını bulur
        lost = ek.without(out, oku.new_job, None)["jobs"][0]
        self.assertFalse(lost["detailLoaded"])                                 # yan dosya kaybolursa sayfa bir kez yeniden okunur
        self.now = dt.datetime(2026, 12, 28, 21, 5, tzinfo=dt.timezone.utc)
        self.assertEqual(doc, ek.into(doc, self.now))                          # başvuru bitince ek susar
        self.assertNotIn("okuma", ek.kept(doc, self.now))

    def test_checked_conditions_through_whole_runs(self):
        import uygunluk
        real, mine = "00009941874", "b" * 20
        self.put([extra(real)], basla="2026-12-18", ustun=True)

        def reads(doc, prev, **kw):                                            # uygunluk.apply'ın yaptığı: sayfası okunmuş her ilanın kendi okuması
            for j in doc["jobs"]:
                j["reading"] = mine if j.get("detailLoaded") else None
            doc["readings"] = {mine: {"id": mine}}
            return {}

        saved = uygunluk.UYGUNLUK, uygunluk.apply
        uygunluk.UYGUNLUK, uygunluk.apply = True, reads
        try:
            pages = []
            for _ in range(6):
                r = self.go(15)
                pages.append(r["details"])
            j = self.job(real)
            self.assertTrue(r["ok"])
            self.assertEqual(0, pages[-1], pages)                              # sayfalar yeniden indirilmez
            self.assertEqual(KEY, j["reading"])
            self.assertNotEqual("şartlar", j["specialTerms"])                  # metin e-Şube'nin kendi sayfası
            self.assertEqual("YUNAK BELEDİYE BAŞKANLIĞI", j["employer"])
            self.assertTrue(all(x["reading"] == mine for x in self.liste()["jobs"] if x["id"] != real and x["detailLoaded"]))
            self.assertEqual({real: mine}, json.loads(oku.ek_side().read_text(encoding="utf-8"))["okuma"])
            before = oku.LISTE.read_text(encoding="utf-8")
            self.go(1)
            self.assertEqual(before, oku.LISTE.read_text(encoding="utf-8"))    # değişen yoksa dosya da değişmez
        finally:
            uygunluk.UYGUNLUK, uygunluk.apply = saved

    def test_a_posting_the_site_took_down_does_not_come_back(self):
        a, b, c = extra("1"), extra("2"), extra("3")
        self.put([a, b, c], basla="2026-12-18")
        site = lambda *ids: {"jobs": [oku.new_job(id=i, detailKey="k") for i in ids]}
        side = ek.kept(site("1", "2", "3"), self.now)
        self.assertEqual(["1", "2", "3"], side["goruldu"])
        ids = lambda doc, s: [j["id"] for j in ek.into(doc, self.now, s)["jobs"]]
        self.assertEqual(["1", "2"], ids(site("1", "2"), side))
        self.assertEqual(["1", "2", "3"], ids(site("1", "2"), ek.kept(site("1"), self.now)))   # hiç görülmemiş: henüz yayımlanmadı
        self.assertEqual(["1", "2", "3"], sorted(ids(site("1"), side)))                         # sitenin çoğu eksikse aksaklıktır
        self.assertEqual(["1", "2", "3"], sorted(ids(site(), side)))

    def test_each_hiring_is_counted_on_its_own(self):
        """2026-12-28: Türkşeker'in bütün ilanları listedeyken Sağlık Bakanlığı'nın eksik okunan ilanları kaldırılmış sayılmaz."""
        self.put([extra(str(n)) for n in range(1, 11)], basla="2026-12-18", ustun=True)
        (ek.KLASOR / "b.json").write_text(json.dumps({"basla": "2026-12-18", "bitir": "2026-12-28", "jobs": [extra(str(n)) for n in range(101, 121)],
                                                      "readings": {KEY: {"id": KEY}}}), encoding="utf-8")
        site = lambda *ids: {"jobs": [oku.new_job(id=str(i), detailKey="k") for i in ids]}
        side = ek.kept(site(*range(1, 11), *range(101, 121)), self.now)
        ids = lambda *listed: sorted(int(j["id"]) for j in ek.into(site(*listed), self.now, side)["jobs"])
        self.assertEqual([*range(1, 11), *range(101, 121)], ids(1, 2, 3, *range(101, 121)))      # 10 ilanın 3'ü: aksaklık
        self.assertEqual([*range(1, 10), *range(101, 121)], ids(*range(1, 10), *range(101, 121)))  # 10 ilanın 9'u: biri kaldırılmış
        self.assertEqual([*range(1, 11), *range(101, 120)], ids(1, 2, *range(101, 120)))         # her alımın kendi eksiği

    def test_gone_after_the_last_day_and_a_broken_file_is_no_harm(self):
        self.go()
        self.now = dt.datetime(2026, 12, 28, 20, 0, tzinfo=dt.timezone.utc)
        self.go()
        self.assertIsNotNone(self.job())
        self.now = dt.datetime(2026, 12, 28, 21, 5, tzinfo=dt.timezone.utc)
        self.go()
        self.assertIsNone(self.job())
        (ek.KLASOR / "b.json").write_text("{", encoding="utf-8")
        self.assertTrue(self.go(15)["ok"])

    def test_the_real_file(self):
        d = json.loads((REAL / "saglik-bakanligi-2026-12.json").read_text(encoding="utf-8"))
        self.assertEqual((118, 8939, 56), (len({j["id"] for j in d["jobs"]}), sum(j["openings"] for j in d["jobs"]), len({j["il"] for j in d["jobs"]})))
        for j in d["jobs"]:
            self.assertEqual(("GENERAL", "", "2026-12-28", ["ikamet"]), (j["kind"], j["detailKey"], j["deadline"], j["kodlu"]))
            self.assertEqual(j["occupation"], d["readings"][j["reading"]]["title"])
            self.assertLessEqual(set(j), set(oku.new_job()) - set(oku.MAC_ONLY))


if __name__ == "__main__":
    unittest.main()
