"""iskur/oku.py testleri: python -I -m unittest discover -s iskur -p 'test_*.py' (deponun kökünden).

Sayfalar test_veri'de, 2026-12-18'de kaydedildi (uygulamaların test sayfalarıyla aynı). uyum_2026-12-18.json bu
ayrıştırıcının o sayfalardan çıkardığıdır; iki uygulamadaki IskurMacParityTest aynı sayfaları kendi ayrıştırıcısıyla okuyup
bu dosyayla karşılaştırır. Ayrıştırıcı değişirse dosya yeniden üretilir: python -I iskur/test_oku.py --uyum
"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python -I betiğin klasörünü yola eklemez

import oku  # noqa: E402
import uygunluk  # noqa: E402


class _NoReader:  # testler gerçek okuyucuya (ücretli) hiç ulaşmaz
    def __init__(self):
        raise AssertionError("testte gerçek okuyucu çağrıldı")


uygunluk.Reader = _NoReader
uygunluk.UYGUNLUK = False  # bu dosya listenin kendisini dener; uygunluk test_uygunluk.py'de

import ek  # noqa: E402

ek.EK = False  # resmî ilan ekleri test_ek.py'de
oku.MAX_DETAILS = 40  # testler 45 ilanla dener: bir çalıştırmada 40 ilan sayfası, kalanı sonrakinde (canlıda 80)

DATA = HERE / "test_veri"
PARITY = DATA / "uyum_2026-12-18.json"


def page_text(name: str) -> str:
    return (DATA / name).read_text(encoding="utf-8")


def page(name: str):
    return oku.parse(page_text(name))


def parity() -> dict:
    p1 = oku.jobs(page("kamu_search_2026-12-18.html"))
    p2 = oku.jobs(page("kamu_search_2026-12-18_p2.html"))
    base = next(j for j in p1 if j["id"] == "00009940155")
    det = oku.detail(base, page("detail_2026-12-18.html"))
    return {"p1": [oku.out_job(j) for j in p1], "p2": [oku.out_job(j) for j in p2], "detail": oku.out_job(det)}


class ParserTest(unittest.TestCase):
    def test_the_list_is_read_by_number_with_its_page_key(self):
        jobs = oku.jobs(page("kamu_search_2026-12-18.html"))
        self.assertEqual(15, len(jobs))
        f = jobs[0]
        self.assertEqual("00009941874", f["id"])
        self.assertEqual("cMuJiiH4JwkVW3pTiC44%2bA%3d%3d", f["detailKey"])
        self.assertEqual("Elektronik Haberleşme (Telekomünikasyon) Teknikeri", f["occupation"])
        self.assertEqual("YUNAK BELEDİYE BAŞKANLIĞI", f["employer"])
        self.assertEqual(("KONYA", "YUNAK", "2026-12-22", 1, "Daimi"), (f["il"], f["ilce"], f["deadline"], f["openings"], f["period"]))
        self.assertEqual("İlçe Geneli Başvuru", f["scope"])
        self.assertTrue(all(len(j["id"]) == 11 and j["id"].isdigit() and j["detailKey"] and j["employer"] and j["deadline"] for j in jobs))
        self.assertEqual("JccHy%2f25LRu1rmyCcPIRWA%3d%3d", next(j for j in jobs if j["id"] == "00009940144")["detailKey"])
        p2 = oku.jobs(page("kamu_search_2026-12-18_p2.html"))
        self.assertEqual(15, len(p2))
        self.assertFalse({j["id"] for j in p2} & {j["id"] for j in jobs})

    def test_the_pager(self):
        self.assertEqual({"page": 1, "pages": 10, "total": 142, "next": "ctl04$ctlDataPagerDetay$btnNext"}, oku.pager(page("kamu_search_2026-12-18.html")))
        last = oku.parse(LAST_PAGE(page_text("kamu_search_2026-12-18_p2.html")))
        self.assertIsNone(oku.pager(last)["next"])

    def test_the_job_page(self):
        base = oku.new_job(id="00009940155", detailKey="k")
        j = oku.detail(base, page("detail_2026-12-18.html"))
        self.assertTrue(j["detailLoaded"])
        self.assertEqual("Aşçı", j["occupation"])
        self.assertEqual(("İlköğretim", "Ortaöğretim (Lise ve Dengi)"), (j["minEducation"], j["maxEducation"]))
        self.assertEqual("LOTTERY", j["method"])
        self.assertTrue(j["specialTerms"].startswith("1- Aşçı mesleğinde deneyimli"))
        self.assertTrue(oku.is_job_page(page("detail_2026-12-18.html")))
        self.assertFalse(oku.is_job_page(page("kamu_search_2026-12-18.html")))

    def test_text_as_jsoup_gives_it(self):
        doc = oku.parse("<div id=x> a\u00a0\u00a0b<br>c<!-- not --><p>d</p>e <script>no()</script><b>f</b>\u200b</div>")
        self.assertEqual("a b c d e f", oku.text(doc.select_one("#x")))

    def test_small_rules(self):
        self.assertEqual("2026-10-06", oku.iso_date("6.10.2026"))
        self.assertIsNone(oku.iso_date("31.02.2026"))
        self.assertEqual("ab%2Bc%2F%3D", oku.detail_key("/x.aspx?uiID=ab+c/="))
        self.assertEqual("", oku.detail_key("/x.aspx?uiID=a b"))
        self.assertEqual("KPSS", oku.method("KPSS P3 puan sırasına göre"))
        self.assertEqual("LOTTERY", oku.method("Noter huzurunda kura"))
        self.assertEqual("P93", oku.score_type("KPSS - p 93 puanı"))
        self.assertEqual("kendi şartları", oku.special_terms("... YASAL İŞLEM YAPMA HAKLARI SAKLIDIR. kendi şartları"))
        self.assertEqual("ilisan", oku.fold("İLİŞAN"))

    def test_the_experience_field(self):
        doc = page("detail_2026-12-18.html")
        self.assertEqual(60, oku.experience(doc))  # "5 Yıl"
        j = oku.mac_detail(oku.new_job(id="1", detailKey="k"), doc)
        self.assertEqual((60, oku.DETAIL_V), (j["experienceMonths"], j["detailVersion"]))
        # The phone's fields only in detail(): the parity file stays the phone's.
        self.assertIsNone(oku.detail(oku.new_job(id="1", detailKey="k"), doc)["experienceMonths"])

        def row(y, m, occ="Aşçı"):
            return (f'<tr><td><span id="r_ctlMeslekLabel">{occ}</span></td><td><span id="r_ctlMeslekDeneyimSuresiLabel">{y}</span> Yıl'
                    f' &nbsp <span id="r_ctlMeslekDeneyimSuresiLabelAy">{m}</span></td></tr>')
        def exp(*rows):
            return oku.experience(oku.parse("<table>" + "".join(rows) + "</table>"))
        self.assertIsNone(exp(row("", "")))  # the lottery page's empty field: none asked
        self.assertIsNone(exp(row("Aranmıyor", "")))
        self.assertIsNone(exp(row("0", "0")))
        self.assertEqual(18, exp(row("1", "6")))
        self.assertEqual(6, exp(row("", "6 Ay")))
        self.assertEqual(36, exp(row("1", ""), row("3", "", "Garson")))  # the longest of the occupations
        self.assertIsNone(exp(row("99", "")))  # not believable
        self.assertIsNone(exp(""))  # no field at all

    def test_the_program_table(self):
        def row(n, name, level="Lisans", unit=""):
            p = f"x_repeaterOgrGenelFakulte_ctl{n:02d}_"
            return (f'<tr class="FGridTableRow"><td><span id="{p}ctlGenelBirimAdiLabel">{unit}</span></td>'
                    f'<td><span id="{p}ctlGenelBolumAdiLabel">{name}</span></td>'
                    f'<td><span id="{p}ctlGenelOgrenimSeviyesiLabel">{level}</span></td></tr>')
        def progs(*rows):
            return oku.programs(oku.parse('<span id="a_ctlGenelSartlar">x</span><table>' + "".join(rows) + "</table>"))
        self.assertEqual([{"level": "Lisans", "name": "EKONOMİ VE FİNANS"}, {"level": "Lisans", "name": "İŞLETME"},
                          {"level": "", "name": "İKTİSAT"}, {"level": "Önlisans", "name": "İŞLETME"}],
                         progs(row(1, "EKONOMİ VE FİNANS"), row(3, " İŞLETME "), row(5, ""), row(7, "İŞLETME"),
                               row(9, "İKTİSAT", ""), row(11, "İŞLETME", "Önlisans")))
        self.assertIsNone(progs())
        self.assertIsNone(progs(row(1, "")))
        doc = oku.parse('<span id="a_ctlMeslekLabel">Uzman Yardımcısı</span><table>' + row(1, "HUKUK") + "</table>")
        j = oku.mac_detail(oku.new_job(id="1", detailKey="k"), doc)
        self.assertEqual(([{"level": "Lisans", "name": "HUKUK"}], 3), (j["programs"], j["detailVersion"]))
        self.assertIsNone(oku.detail(oku.new_job(id="1", detailKey="k"), doc)["programs"])  # the phone's parser is unchanged
        self.assertIsNone(oku.mac_detail(oku.new_job(id="1", detailKey="k"), page("detail_2026-12-18.html"))["programs"])

    def test_the_programs_go_through_the_side_file(self):
        saved = oku.AYRINTI
        with tempfile.TemporaryDirectory() as d:
            oku.AYRINTI = Path(d) / "ayrinti.json"
            try:
                ps = [{"level": "Lisans", "name": "EKONOMİ VE FİNANS"}, {"level": "", "name": "İŞLETME"}]
                js = [oku.new_job(id="2", detailLoaded=True, programs=ps, experienceMonths=12, detailVersion=3),
                      oku.new_job(id="1", detailLoaded=True, detailVersion=3)]
                text = oku.dumps_side(js)
                self.assertIn('"2": {"detailVersion":3,"experienceMonths":12,"programs":[{"level":"Lisans","name":"EKONOMİ VE FİNANS"}', text)
                oku.AYRINTI.write_text(text, encoding="utf-8")
                self.assertEqual({"1": {"detailVersion": 3}, "2": {"detailVersion": 3, "experienceMonths": 12, "programs": ps}},
                                 oku.load_side())
                self.assertNotIn("programs", json.dumps(oku.out_job(js[0])))
                for bad in ([], "İŞLETME", [{"level": "Lisans"}], [{"level": 3, "name": "X"}], [{"level": "", "name": " "}],
                            [{"level": "", "name": "X", "extra": 1}], [ps[0], "X"]):
                    oku.AYRINTI.write_text(json.dumps({"v": 1, "jobs": {"5": {"detailVersion": 3, "programs": bad}}}), encoding="utf-8")
                    self.assertEqual({"5": {"detailVersion": 3}}, oku.load_side(), bad)
            finally:
                oku.AYRINTI = saved

    def test_the_parity_file_is_what_the_parser_gives(self):
        self.assertEqual(json.loads(PARITY.read_text(encoding="utf-8")), parity())


def LAST_PAGE(t: str) -> str:
    """The pager's "Sonraki Sayfa" without a post-back (the last page)."""
    import re
    return re.sub(r'(<a id="ctl04_ctlDataPagerDetay_btnNext") class="btn btn-primary btn-mini" href="[^"]*"',
                  r'\1 class="aspNetDisabled btn btn-primary btn-mini disabled"', t)


class FakeSite:
    """e-Şube in three pages (45 jobs): page 3 is page 2 with other numbers, the last page. Every job page is the saved one."""

    def __init__(self, world):
        self.w = world
        self.requests = 0
        self.traffic = 0

    def close(self):
        pass

    def _count(self):
        self.requests += 1
        self.traffic += 1000
        if self.w.fail_at is not None and self.requests >= self.w.fail_at:
            raise IOError("HTTP 500")

    def search_kamu(self):
        self._count()  # the search page
        self._count()  # the search
        self.w.posts += 1
        return oku.parse(self.w.page(1))

    def next_page(self, shown, target):
        self._count()
        self.w.posts += 1
        n = oku.pager(shown)["page"] + 1
        return oku.parse(self.w.page(n))

    def get(self, url):
        self._count()
        self.w.details += 1
        if self.w.broken_detail:
            return oku.parse("<html><body>Hata</body></html>")
        return oku.parse(page_text("detail_2026-12-18.html"))


class World:
    def __init__(self):
        self.p1 = page_text("kamu_search_2026-12-18.html")
        self.p2 = page_text("kamu_search_2026-12-18_p2.html")
        self.p3 = LAST_PAGE(self.p2.replace("00009933", "00008833").replace('value="2" id="ctl04_ctlDataPagerDetay_txtCurrentPage"', 'value="3" id="ctl04_ctlDataPagerDetay_txtCurrentPage"'))
        self.total = 45
        self.fail_at = None
        self.broken_detail = False
        self.posts = self.details = 0
        self.swap = None  # (old, new): a number on page 3 replaced
        self.slips = 0  # so many readings of the list find page 2 again on page 3, with one new number

    def page(self, n):
        t = {1: self.p1, 2: self.p2, 3: self.p3}[n]
        if n == 3 and self.swap:
            t = t.replace(*self.swap)
        if n == 3 and self.slips:
            self.slips -= 1
            t = LAST_PAGE(self.p2.replace("00009933322", "00009999999").replace('value="2" id="ctl04_ctlDataPagerDetay_txtCurrentPage"', 'value="3" id="ctl04_ctlDataPagerDetay_txtCurrentPage"'))
        return t.replace(" / 10 ", " / 3 ").replace("Toplam Kayıt: 142", f"Toplam Kayıt: {self.total}")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        out = Path(self.dir.name) / "ai" / "iskur"
        self.saved = (oku.LISTE, oku.SAGLIK, oku.PACE, oku.AYRINTI)
        oku.LISTE, oku.SAGLIK, oku.PACE, oku.AYRINTI = out / "liste.json", out / "saglik.json", 0, out / "ayrinti.json"
        self.w = World()
        self.now = dt.datetime(2026, 12, 18, 12, 5, tzinfo=dt.timezone.utc)

    def tearDown(self):
        oku.LISTE, oku.SAGLIK, oku.PACE, oku.AYRINTI = self.saved
        self.dir.cleanup()

    def run_once(self, minutes=0, limit=180.0, again=False):
        self.now += dt.timedelta(minutes=minutes)
        self.w.posts = self.w.details = 0
        return oku.run(limit, again, site_factory=lambda: FakeSite(self.w), clock=lambda: self.now, log=lambda *_: None)

    def listing(self):
        return json.loads(oku.LISTE.read_text(encoding="utf-8"))

    def health(self):
        return json.loads(oku.SAGLIK.read_text(encoding="utf-8"))

    def test_first_run_reads_every_page_then_light_checks_read_page_one(self):
        r = self.run_once()
        self.assertTrue(r["ok"] and r["full"])
        self.assertEqual((3, 40), (self.w.posts, self.w.details))
        d = self.listing()
        self.assertEqual((1, True, 45, "2026-12-18T12:00:00Z"), (d["v"], d["complete"], d["total"], d["checked"]))
        self.assertEqual(45, len(d["jobs"]))
        self.assertEqual(40, sum(1 for j in d["jobs"] if j["detailLoaded"]))
        self.assertTrue(all("firstSeen" not in j for j in d["jobs"]))
        h = self.health()
        self.assertEqual(("iyi", "2026-12-18T12:05:00Z"), (h["durum"], h["son_tam_okuma"]))

        # 15 minutes later: page 1 and its total are as stored, only the 5 missing job pages are read.
        r = self.run_once(15)
        self.assertTrue(r["ok"])
        self.assertFalse(r["full"])
        self.assertEqual((1, 5), (self.w.posts, self.w.details))
        self.assertEqual(45, sum(1 for j in self.listing()["jobs"] if j["detailLoaded"]))
        changed = self.listing()["changed"]
        self.assertEqual("2026-12-18T12:20:00Z", changed)  # job pages read: the list changed

        # Nothing to read: the file stays as it is, byte for byte.
        before = oku.LISTE.read_bytes()
        r = self.run_once(15)
        self.assertEqual((1, 0, False), (self.w.posts, self.w.details, r["full"]))
        self.assertEqual(before, oku.LISTE.read_bytes())

        # The next hour moves only "checked"; "changed" stays.
        self.run_once(30)
        self.assertEqual(("2026-12-18T13:00:00Z", changed), (self.listing()["checked"], self.listing()["changed"]))

        # Six hours after the last full read the whole list is read again; read job pages are kept by number.
        r = self.run_once(6 * 60)
        self.assertTrue(r["full"])
        self.assertEqual((3, 0), (self.w.posts, self.w.details))

    def test_a_list_that_moved_while_it_was_read_is_read_again(self):
        """2026-12-28 00:31: 78 yeni ilan girerken sayfalar kaydı, son sayfa öncekilerin çoğunu yineledi: 197 ilanın 120'si okundu."""
        self.w.slips = 1
        r = self.run_once()
        self.assertTrue(r["ok"] and r["full"])
        self.assertEqual(6, self.w.posts)                                   # iki kez üç sayfa
        self.assertEqual((45, 45), (len(self.listing()["jobs"]), self.listing()["total"]))

    def test_jobs_missing_from_a_short_list_stay_until_it_is_whole(self):
        self.run_once()
        before = {j["id"] for j in self.listing()["jobs"]}
        self.w.slips, self.w.total = 99, 46
        r = self.run_once(15)
        self.assertTrue(r["ok"] and r["full"])
        now_ = {j["id"] for j in self.listing()["jobs"]}
        self.assertTrue(before <= now_, before - now_)                      # önceki listedeki açık ilan kaybolmaz
        self.assertEqual(46, len(now_))
        self.w.slips, self.w.total = 0, 45
        self.assertTrue(self.run_once(15)["full"])                          # sayı değişti
        self.assertEqual(before, {j["id"] for j in self.listing()["jobs"]})

    def test_a_list_shorter_than_the_sites_count_is_read_whole_after_half_an_hour(self):
        self.run_once()
        d = self.listing()
        d["jobs"] = [j for j in d["jobs"] if not j["id"].startswith("00008833")]  # 28 Aralık'taki liste: sayı tam, son sayfa eksik
        oku.LISTE.write_text(json.dumps(d), encoding="utf-8")
        self.assertFalse(self.run_once(15)["full"])
        self.assertTrue(self.run_once(15)["full"])
        self.assertEqual(45, len(self.listing()["jobs"]))
        self.assertFalse(self.run_once(45)["full"])

    def test_a_change_on_page_one_or_in_the_total_reads_every_page(self):
        self.run_once()
        self.w.total = 46
        self.assertTrue(self.run_once(15)["full"])
        self.assertEqual(46, self.listing()["total"])
        # A new number on page 1.
        self.w.total = 45
        self.w.p1 = self.w.p1.replace("00009941874", "00009941999")
        r = self.run_once(15)
        self.assertTrue(r["full"])
        ids = {j["id"] for j in self.listing()["jobs"]}
        self.assertIn("00009941999", ids)
        self.assertNotIn("00009941874", ids)  # a job that left the list is gone

    def test_a_swap_after_page_one_waits_for_the_six_hour_read(self):
        self.run_once()
        self.w.swap = ("00008833", "00007733")
        r = self.run_once(15)
        self.assertFalse(r["full"])
        self.assertFalse(any(j["id"].startswith("00007733") for j in self.listing()["jobs"]))
        self.run_once(6 * 60)
        self.assertTrue(any(j["id"].startswith("00007733") for j in self.listing()["jobs"]))

    def test_a_failure_keeps_the_last_list_and_says_why(self):
        self.run_once()
        before = oku.LISTE.read_bytes()
        self.w.fail_at = 1
        r = self.run_once(15)
        self.assertFalse(r["ok"])
        self.assertEqual(before, oku.LISTE.read_bytes())
        h = self.health()
        self.assertEqual(("hata", "2026-12-18T12:20:00Z"), (h["durum"], h["hata_baslangici"]))
        self.assertIn("HTTP 500", h["hata"])
        self.run_once(15)
        self.assertEqual("2026-12-18T12:20:00Z", self.health()["hata_baslangici"])  # the first failure's time stays
        self.w.fail_at = None
        self.assertTrue(self.run_once(15)["ok"])
        self.assertEqual(("iyi", "", ""), (self.health()["durum"], self.health()["hata"], self.health()["hata_baslangici"]))

    def test_a_list_cut_short_is_not_published(self):
        self.w.fail_at = 4  # page 3 fails
        r = self.run_once()
        self.assertFalse(r["ok"])
        self.assertFalse(oku.LISTE.exists())
        self.assertIn("yarıda", self.health()["hata"])

    def test_a_page_that_is_not_a_job_page_is_not_kept_as_read(self):
        self.w.broken_detail = True
        self.assertTrue(self.run_once()["ok"])
        self.assertEqual(0, sum(1 for j in self.listing()["jobs"] if j["detailLoaded"]))

    def test_the_time_limit_writes_the_list_and_stops(self):
        r = self.run_once(limit=5)  # under 8 s left: no job page is started
        self.assertTrue(r["ok"])
        self.assertEqual(0, self.w.details)
        self.assertEqual(45, len(self.listing()["jobs"]))

    def test_again_drops_read_job_pages(self):
        self.run_once()
        self.run_once(15)
        r = self.run_once(15, again=True)
        self.assertEqual(40, r["details"])

    def test_the_file_is_sorted_and_one_job_a_line(self):
        self.run_once()
        t = oku.LISTE.read_text(encoding="utf-8")
        lines = t.splitlines()
        self.assertEqual(["{", '"changed": "2026-12-18T12:05:00Z",', '"checked": "2026-12-18T12:00:00Z",', '"complete": true,', '"jobs": ['], lines[:5])
        jobs = [json.loads(x.rstrip(",")) for x in lines[5:50]]
        self.assertEqual(sorted(j["id"] for j in jobs), [j["id"] for j in jobs])
        self.assertEqual(['],', '"total": 45,', '"v": 1', '}'], lines[50:])
        self.assertTrue(all(None not in j.values() for j in jobs))
        self.assertEqual(sorted(jobs[0]), list(jobs[0]))

    def side(self):
        return json.loads(oku.AYRINTI.read_text(encoding="utf-8"))["jobs"]

    def test_mac_only_fields_go_to_the_side_file_not_the_list(self):
        self.run_once()
        t = oku.LISTE.read_text(encoding="utf-8")
        for k in oku.MAC_ONLY:
            self.assertNotIn(k, t)
        side = self.side()
        self.assertEqual(40, len(side))
        self.assertTrue(all(v == {"experienceMonths": 60, "detailVersion": oku.DETAIL_V} for v in side.values()))
        # The list keeps them in memory: uygunluk sees them.
        self.assertEqual(40, sum(1 for j in oku.load_list()["jobs"] if j["experienceMonths"] == 60))

    def test_pages_read_by_an_older_parser_are_read_once_more(self):
        self.run_once()
        self.run_once(15)  # all 45 pages read
        oku.AYRINTI.unlink()  # as the 79 pages read before 2026-12-19: no detail version
        before, changed = oku.LISTE.read_bytes(), self.listing()["changed"]
        r = self.run_once(15)
        self.assertEqual((40, 40), (r["details"], self.w.details))  # the normal limit
        self.assertEqual(before, oku.LISTE.read_bytes())  # nothing new on the pages: the list is byte for byte the same
        self.assertEqual(40, len(self.side()))
        self.assertEqual(45, sum(1 for j in self.listing()["jobs"] if j["detailLoaded"]))  # kept meanwhile
        r = self.run_once(15)
        self.assertEqual(5, r["details"])
        self.assertEqual(45, len(self.side()))
        r = self.run_once(15)
        self.assertEqual(0, r["details"])
        self.assertEqual(changed, self.listing()["changed"])

    def test_unread_pages_go_before_stale_ones(self):
        self.run_once()  # 40 read, 5 waiting
        unread = {j["id"] for j in self.listing()["jobs"] if not j["detailLoaded"]}
        oku.AYRINTI.write_text('{"v": 1, "jobs": {}}\n', encoding="utf-8")  # the 40 become stale
        self.run_once(15)
        self.assertTrue(unread <= set(self.side()))

    def test_a_broken_side_file_only_costs_a_reread(self):
        self.run_once()
        oku.AYRINTI.write_text("{bozuk", encoding="utf-8")
        self.assertEqual({}, oku.load_side())
        self.assertTrue(all(oku.stale(j) for j in oku.load_list()["jobs"] if j["detailLoaded"]))

    def test_main_never_raises(self):
        saved = oku.run
        oku.run = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            self.assertEqual(0, oku.main(["--sure", "1"]))
        finally:
            oku.run = saved


if __name__ == "__main__":
    if "--uyum" in sys.argv:
        PARITY.write_text(json.dumps(parity(), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"yazıldı: {PARITY}")
    else:
        unittest.main()
