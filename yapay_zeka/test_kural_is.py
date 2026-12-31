"""kural_is.py testleri: python -I yapay_zeka/test_kural_is.py. Ağa çıkmaz; istemci sahtedir, dosyalar geçici klasördedir."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kredi  # noqa: E402
import kural  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402
import sinama  # noqa: E402
import sozluk  # noqa: E402

LID = "0123456789abcdef0123"
D, _ = sozluk.load()
TABLE = sozluk.twins()


def reading(**k):
    p = {"title": "MEMUR", "education": ["LISANS"], "departments": ["Hukuk"], "any_department": False, "kpss_types": ["P3"], "min_score": 70, "count": 2}
    now = okuyucu.tr_now()
    return {"schema": 2, "id": LID, "institution": "DENEME", "title": "2 MEMUR", "range": "", "read_at": "2026-12-20T00:00:00Z", "result": {"positions": [p], "general_conditions": []}, **k}


def raw():
    def m(alan, *v, **k):
        return {"alan": alan, "degerler": list(v), "en_az": None, "en_cok": None, "gun": "", "ek": "", "isler": [], "kodlar": [], **k}

    def s(i, head, *ms):
        return {"id": i, "baslik": head, "metin": f"Şart {i}.", "kaynak": "", "sinif": "karsilastir", "yollar": [{"hepsi": list(ms)}]}
    return {"sartlar": [s(1, "ogrenim", m("ogrenim", "LISANS"), m("bolum", ek="okuma")), s(2, "kpss", m("kpss", "P3", en_az=70))],
            "kadrolar": [{"no": 0, "sartlar": [1, 2]}], "eksik_kadro": [], "notlar": ""}


class Client:
    """Toplu iş servisi yerine: gönderileni tutar, verilen yanıtı döner."""

    def __init__(self, text=None, stop="end_turn", slow=1):
        self.sent, self.text, self.stop, self.slow, self.asked = [], text, stop, slow, 0
        self.messages = NS(batches=self)

    def create(self, requests):
        self.sent.append(requests)
        return NS(id="msgbatch_deneme1")

    def retrieve(self, _):
        self.asked += 1
        return NS(processing_status="ended" if self.asked >= self.slow else "in_progress")

    def results(self, _):
        usage = NS(input_tokens=10_000, output_tokens=5_000, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        msg = NS(model="claude-opus-5-6", usage=usage, stop_reason=self.stop, content=[NS(type="text", text=self.text)])
        return [NS(custom_id=r["custom_id"], result=NS(type="succeeded", message=msg)) for r in self.sent[-1]]


class Job(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "ilan").mkdir()
        web = mock.Mock()
        for target, name, value in ((okuyucu, "RESULTS", root / "ilan"), (kural_is, "DIR", root / "kural"), (kural_is, "STATE", root / "kural/durum.json"), (okuyucu, "HEALTH", root / "saglik.json"),
                                    (okuyucu, "opener", lambda: web), (kural, "documents", lambda *_: [{"type": "document", "source": {"data": "x"}}]), (kural, "KURAL", True), (kural_is, "PAUSE", 0), (kural_is, "POLL", 0),
                                    (kural_is, "MONTH_LIMITS", {}), (kredi, "ON", False),      # ayın olağan sınırı; kredi test_kredi.py'de
                                    (sinama, "motor_dir", lambda: root / "motor-yok")):      # testler telefonun motorunu hiç çalıştırmaz
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        (root / "kural").mkdir()
        self.file = root / "ilan" / f"{LID}.json"
        self.write(reading())
        self.listings = [{"id": LID, "institution": "DENEME", "title": "2 MEMUR", "range": "", "href": "x"}]

    def write(self, rec):
        self.file.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")

    def read(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def run_twice(self, client):
        return [kural_is.step(client, self.listings, {}) for _ in range(2)]

    def test_off_nothing_is_sent_or_written(self):
        before = self.file.read_bytes()
        with mock.patch.object(kural, "KURAL", False):
            c = Client(json.dumps(raw()))
            self.assertFalse(kural_is.step(c, self.listings, {}))
        self.assertEqual(([], before), (c.sent, self.file.read_bytes()))
        self.assertFalse(kural_is.STATE.exists())

    def test_sent_once_and_bound_with_a_new_read_at(self):
        c = Client(json.dumps(raw()))
        self.assertEqual([True, False], self.run_twice(c))
        rec = self.read()
        self.assertEqual([0, 1], sorted(rec["result"]["positions"][0]["kural"]))
        self.assertNotEqual("2026-12-20T00:00:00Z", rec["read_at"])
        self.assertAlmostEqual(0.07, kural_is.load_state()["spent"][okuyucu.month()])     # (10 bin × 4 + 5 bin × 20) / 1 milyon, yarısı
        # Sonraki çalıştırmalar ne yeniden gönderir ne de okumayı yeniden yazar (telefonlar indirmez).
        again = self.file.read_bytes()
        self.assertFalse(kural_is.step(c, self.listings, {}))
        self.assertEqual((1, again), (len(c.sent), self.file.read_bytes()))

    def test_what_the_other_model_cannot_write_goes_back_to_the_first(self):
        """Yedek modelin bitiremediği ilanın hakkı yanmaz; başka sıra kalmadığı için ilk sırada iptal edilmeden bekler."""
        s = kural_is.load_state()
        s["sira"] = {kural_is.QUEUES[0]: okuyucu.now_iso()}
        kural_is.save_state(s)
        c = Client(json.dumps(raw()), "max_tokens")
        kural_is.step(c, self.listings, {})
        s = kural_is.load_state()
        self.assertEqual((["claude-opus-5-5"], {}, [["claude-opus-5-5"]]), ([r[0]["params"]["model"] for r in c.sent], s["attempts"], list(s["okuyamadi"].values())))
        c = Client(json.dumps(raw()))
        with mock.patch.object(kural_is, "collect", lambda *_: 0), mock.patch.object(kural_is, "WAIT", 0):
            kural_is.step(c, self.listings, {})
        s = kural_is.load_state()
        self.assertEqual(("claude-opus-5-6", []), (s["pending"][0]["model"], s["pending"][0]["yol"]))
        s["pending"][0]["sent"] = "2026-12-20T00:00:00Z"
        kural_is.save_state(s)
        self.assertTrue(kural_is.step(c, self.listings, {}))
        s = kural_is.load_state()
        self.assertEqual((1, [], {}, {}), (len(c.sent), s["pending"], s["attempts"], s["okuyamadi"]))

    def test_a_packet_that_could_not_be_sent_again_stays_where_it_is(self):
        """Ayın sınırı paket beklerken dolduysa iptal edilen ilan yeni aya kadar kuralsız kalırdı."""
        (okuyucu.RESULTS / f"{LID}.json").write_text(json.dumps(reading(okuyucu_read_at="2026-12-20T00:00:00Z"), ensure_ascii=False), encoding="utf-8")
        academic = reading(okuyucu_read_at="2026-12-20T00:00:00Z")
        academic["result"]["academic"] = True
        p = {"ids": [LID]}
        for rec, spent, may in ((reading(), 0, True), (reading(), 39, True), (reading(), 40, False), (academic, 35, True), (academic, 39, False)):
            (okuyucu.RESULTS / f"{LID}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(okuyucu, "tr_now", lambda: dt.datetime(2026, 12, 31, 12, tzinfo=okuyucu.TR)):
                # Paketin kendi ilanları günlük paydan sayılmaz: yoksa tıkanan üniversite paketi öteki sıraya hiç geçemezdi.
                self.assertEqual(may, kural_is.affordable(p, {"spent": {okuyucu.month(): spent}, "pending": [p]}), spent)

    def test_a_stuck_packet_moves_to_the_other_model(self):
        """Opus'un sırası tıkanırsa (30 Aralık 2026'da Sonnet'inki tıkandı) kural paketi sonraki çalıştırmada aynı fiyattaki öteki modele geçer."""
        class Stuck(Client):
            def create(self, requests):
                super().create(requests)
                return NS(id=f"msgbatch_deneme{len(self.sent)}")

            def retrieve(self, bid):
                return NS(processing_status="ended" if bid != "msgbatch_deneme1" or self.stopped else "in_progress")

            def cancel(self, bid):
                self.stopped.append(bid)

            def results(self, bid):
                return super().results(bid) if bid != "msgbatch_deneme1" else [NS(custom_id=LID, result=NS(type="canceled"))]

        c = Stuck(json.dumps(raw()))
        c.stopped = []
        with mock.patch.object(kural_is, "WAIT", 0):
            kural_is.step(c, self.listings, {})
            kural_is.step(c, self.listings, {})      # yeni gönderilmiş paket iptal edilmez
            self.assertEqual((1, []), (len(c.sent), c.stopped))
            s = kural_is.load_state()
            self.assertEqual("claude-opus-5-6", s["pending"][0]["model"])
            s["pending"][0]["sent"] = "2026-12-20T00:00:00Z"
            kural_is.save_state(s)
            kural_is.step(c, self.listings, {})
        self.assertEqual(["msgbatch_deneme1"], c.stopped)
        self.assertEqual(["claude-opus-5-6", "claude-opus-5-5"], [r[0]["params"]["model"] for r in c.sent])
        self.assertEqual({k: v for k, v in c.sent[0][0]["params"].items() if k != "model"}, {k: v for k, v in c.sent[1][0]["params"].items() if k != "model"})
        kural_is.step(c, self.listings, {})
        s = kural_is.load_state()
        self.assertEqual(({}, []), (s["attempts"], s["pending"]))
        self.assertEqual([0, 1], sorted(self.read()["result"]["positions"][0]["kural"]))
        self.assertAlmostEqual(0.07, s["spent"][okuyucu.month()])       # iptal edilen istek ücretsiz

    def test_memur_listings_go_first(self):
        """Akademik ilanların çok olduğu günde memur ilanları kural sırasında arkada kalmaz (30 Aralık 2026: 24 ilanın 18., 20. ve 23.'süydüler)."""
        ids = [c * 20 for c in "abc"]
        for lid, academic in zip(ids, (True, True, False)):
            rec = reading(id=lid)
            rec["result"]["academic"] = academic
            (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        c = Client(json.dumps(raw()))
        with mock.patch.object(kural_is, "PER_RUN", 2):
            kural_is.step(c, [dict(self.listings[0], id=i) for i in ids], {})
        self.assertEqual([ids[2], ids[0]], [r["custom_id"] for r in c.sent[0]])

    def test_a_new_listing_waits_a_little_for_its_rules(self):
        """Yeni ilan kurallarıyla birlikte yayınlanır; toplu iş uzarsa kuralsız çıkar, sonraki çalıştırma beklemeden toplar."""
        self.assertTrue(kural_is.step(Client(json.dumps(raw()), slow=3), self.listings, {}))
        self.write(reading())
        kural_is.STATE.unlink()
        (kural_is.DIR / f"{LID}.json").unlink()
        c = Client(json.dumps(raw()), slow=3)
        with mock.patch.object(kural_is, "WAIT", 0):
            self.assertEqual([False, 0], [kural_is.step(c, self.listings, {}), c.asked])
        self.assertEqual([False, 1], [kural_is.step(c, self.listings, {}), c.asked])      # gönderecek yeni iş yok: beklenmez
        self.assertEqual([False, True], self.run_twice(c))
        self.assertEqual(1, len(c.sent))

    def test_a_document_that_does_not_come_is_asked_for_again(self):
        c = Client(json.dumps(raw()))
        for error, tries in ((OSError("bağlantı kesildi"), kural_is.DOWNLOADS), (ValueError("PDF değil"), 1)):
            with mock.patch.object(kural, "documents", side_effect=error) as asked:
                for _ in range(20):
                    kural_is.step(c, self.listings, {})
            self.assertAlmostEqual(tries, asked.call_count, delta=1)
            self.assertEqual([], c.sent)
            kural_is.STATE.unlink()
        self.assertTrue(kural_is.step(c, self.listings, {}))

    def test_out_of_reach_the_kept_answers_are_bound(self):
        self.run_twice(Client(json.dumps(raw())))
        self.write(reading())
        kural_is.save_state({**kural_is.load_state(), "pending": [{"batch": "x", "ids": [], "imza": {}}]})
        self.assertTrue(kural_is.step(NS(messages=None), self.listings, {}))

    def test_switched_off_again_the_rules_leave_the_readings(self):
        self.run_twice(Client(json.dumps(raw())))
        with mock.patch.object(kural, "KURAL", False):
            self.assertEqual([LID], kural_is.bind(D, TABLE)[0])
        self.assertEqual(reading()["result"], self.read()["result"])

    def test_the_sentences_for_older_phones_come_and_go_with_the_rules(self):
        """Olağan askerlik şartının cümlesi (kalip.py 12) kurallarla aynı yazımda gelir: telefon okumayı bir kez indirir."""
        rec = reading()
        rec["result"]["general_conditions"] = ["Erkek adaylar için askerlikle ilişiği bulunmamak."]
        self.write(rec)
        a = raw()
        a["sartlar"].append({"id": 3, "baslik": "askerlik", "metin": "Askerlikle ilişiği bulunmamak.", "kaynak": "", "sinif": "karsilastir", "yollar": [
            {"hepsi": [dict(a["sartlar"][1]["yollar"][0]["hepsi"][0], alan="askerlik", degerler=["YAPTI", "MUAF", "TECILLI"], en_az=None)]}]})
        a["kadrolar"][0]["sartlar"].append(3)
        self.assertIsNone(sozluk.translate(self.read(), D))
        self.run_twice(Client(json.dumps(a)))
        done = self.read()
        self.assertEqual(rec["result"]["general_conditions"] + [sozluk.kalip.ASKER + sozluk.kalip.ASKER_BELGE], done["result"]["general_conditions"])
        self.assertEqual(3, len(done["result"]["positions"][0]["kural"]))
        self.assertIsNone(sozluk.translate(done, D))
        self.assertEqual([], kural_is.bind(D, TABLE)[0])
        with mock.patch.object(kural, "KURAL", False):
            self.assertEqual([LID], kural_is.bind(D, TABLE)[0])
            self.assertIsNone(sozluk.translate(self.read(), D))
        self.assertEqual(rec["result"], self.read()["result"])

    def test_another_list_of_posts_never_takes_the_old_rules(self):
        c = Client(json.dumps(raw()))
        self.run_twice(c)
        new = kural_is.stripped(self.read())
        new["result"]["positions"][0]["title"] = "ŞOFÖR"
        self.write(new)
        self.assertEqual([], kural_is.bind(D, TABLE)[0])
        self.assertNotIn("kural", self.read()["result"]["positions"][0])
        kural_is.step(c, self.listings, {})
        self.assertEqual(2, len(c.sent))

    def test_an_answer_cut_or_refused_is_paid_and_tried_twice_only(self):
        for stop in ("max_tokens", "refusal", "schema_enforcement_failed"):
            c = Client(json.dumps(raw()), stop)
            for _ in range(5):
                kural_is.step(c, self.listings, {})
            self.assertEqual(kural_is.ATTEMPTS, len(c.sent), stop)
            self.assertNotIn("kurallar", self.read()["result"])
            self.assertGreater(kural_is.load_state()["spent"][okuyucu.month()], 0)
            kural_is.STATE.unlink()

    def test_the_jobs_own_monthly_limit(self):
        kural_is.save_state({"pending": [], "attempts": {}, "spent": {okuyucu.month(): kural_is.MONTHLY_LIMIT_USD}})
        c = Client(json.dumps(raw()))
        kural_is.step(c, self.listings, {})
        self.assertEqual([], c.sent)

    def test_the_end_of_the_limit_is_kept_for_civil_servant_listings(self):
        """Yıl sonunda bir günde 78 üniversite ilanı açıldı; sınırın sonu, arkalarından gelecek memur ilanlarının."""
        ids = [c * 20 for c in "abc"]
        for lid, academic in zip(ids, (True, False, True)):
            rec = reading(id=lid, okuyucu_read_at="2026-12-20T00:00:00Z")
            rec["result"]["academic"] = academic
            (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        rows, c = [dict(self.listings[0], id=i) for i in ids], Client(json.dumps(raw()))
        s = dict(kural_is.load_state(), spent={okuyucu.month(): kural_is.MONTHLY_LIMIT_USD - 1})
        self.assertEqual([ids[1]], kural_is.submit(c, rows, {}, s))
        self.assertEqual([[ids[1]]], [[r["custom_id"] for r in x] for x in c.sent])
        self.assertEqual("", kural_is.unruled([rows[0], rows[2]], s, {}, {}))       # bekleyen üniversite ilanı için e-posta gitmez
        s["spent"] = {"2026-11": 40.0}                                              # yeni ay: hepsi gider
        self.assertEqual({ids[0], ids[2]}, set(kural_is.submit(c, rows, {}, s)))
        self.assertIn(ids[0][:8], kural_is.unruled([rows[0]], dict(s, pending=[]), {}, {}))

    def test_university_listings_have_a_share_of_each_day(self):
        """31 Aralık 2026: 151 üniversite ilanı ay dönünce birden gitse Ocak'ın 40 $'ının 30'u ilk gece biterdi."""
        def room(day, spent, month=1, going=()):
            with mock.patch.object(okuyucu, "tr_now", lambda: dt.datetime(2027, month, day, 0, 5, tzinfo=okuyucu.TR)):
                return kural_is.room({"spent": {f"2027-{month:02}": spent}, "pending": [{"ids": list(going)}]})
        self.assertEqual([30, 0, 5, 1, 80, 0], [room(1, 0), room(1, 6), room(2, 6), room(1, 5.99), room(15, 4), room(20, 25)])
        self.assertEqual([180, 1, 0, 0], [room(31, 0), room(31, 35.9), room(31, 36), room(31, 40)])        # ayın son günü: sınırın sonu dışında hepsi
        self.assertEqual(45, room(1, 0, month=2))
        self.assertEqual([20, 0], [room(1, 0, going="0123456789"), room(2, 6, going="01234")])             # yoldaki ilanların parası henüz yazılmadı
        with mock.patch.object(kural_is, "MONTH_LIMITS", {"2027-01": 90.0}):                            # kullanıcı: "90 dolar olsun"; yalnızca Ocak
            self.assertEqual([280, 295, 45], [room(1, 0), room(14, 10), room(1, 0, month=2)])

        rows = []
        for lid, academic, end in (("a" * 20, True, "20 Ocak"), ("b" * 20, True, "9 Ocak"), ("c" * 20, False, "25 Ocak"), ("d" * 20, True, "14 Ocak"), ("e" * 20, True, "")):
            rec = reading(id=lid, okuyucu_read_at="2026-12-20T00:00:00Z", range=f"30 Aralık - {end}" if end else "")
            rec["result"]["academic"] = academic
            (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            rows.append(dict(self.listings[0], id=lid, range=rec["range"]))
        c = Client(json.dumps(raw()))
        with mock.patch.object(okuyucu, "tr_now", lambda: dt.datetime(2027, 1, 1, 0, 5, tzinfo=okuyucu.TR)):
            s = dict(kural_is.load_state(), spent={"2027-01": 5.7})
            self.assertEqual(["c" * 20, "b" * 20, "d" * 20], kural_is.submit(c, rows, {}, s))              # memur önce, sonra başvurusu önce bitenler
            self.assertEqual(("", []), (kural_is.unruled(rows, s, {}, {}), kural_is.submit(c, rows, {}, s)))
        self.assertEqual(1, len(c.sent))

    def test_the_rest_of_a_long_line_is_not_a_warning(self):
        """Yeni ay başlayınca bekletilmiş üniversite ilanları onar onar gider: yalnızca sırasını bekleyen ilan için e-posta gitmez."""
        rows = []
        for i in range(kural_is.PER_RUN + 2):
            lid = f"{i:020x}"
            (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps(reading(id=lid, okuyucu_read_at="2026-12-20T00:00:00Z"), ensure_ascii=False), encoding="utf-8")
            rows.append(dict(self.listings[0], id=lid))
        note = lambda: json.loads(okuyucu.HEALTH.read_text(encoding="utf-8")).get("kural", "") if okuyucu.HEALTH.exists() else ""
        c = Client(json.dumps(raw()))
        with mock.patch.object(kural_is, "WAIT", 0), mock.patch.object(kural_is, "collect", lambda *_: 0):
            kural_is.step(c, rows, {})
            self.assertEqual((kural_is.PER_RUN, ""), (len(c.sent[0]), note()))
            s = kural_is.load_state()
            s["spent"][okuyucu.month()] = kural_is.MONTHLY_LIMIT_USD       # sınır dolunca kalan ikisi söylenir
            kural_is.save_state(s)
            kural_is.step(c, rows, {})
        self.assertEqual((1, 2), (len(c.sent), note().count("gönderilemedi")))

    def test_hand_written_and_closed_listings_are_left_alone(self):
        s = kural_is.load_state()
        self.assertEqual("elle yazılmış okuma", kural_is.why_not(reading(korunsun=True), LID, s))
        self.assertEqual("okuması ya da kadrosu yok", kural_is.why_not(None, LID, s))
        self.assertEqual("", kural_is.why_not(reading(), LID, s))
        with mock.patch.object(okuyucu, "tr_now", lambda: dt.datetime(2027, 1, 14, 20, 30, tzinfo=okuyucu.TR)):   # kredi yenilenir; o gece 100 üniversite ilanı bitiyor
            last, later = reading(range="31 Aralık - 14 Ocak"), reading(range="31 Aralık - 15 Ocak")
            self.assertEqual("", kural_is.why_not(last, LID, s), "memur ilanı son gününde de okunur")
            last["result"]["academic"] = later["result"]["academic"] = True
            self.assertEqual(["başvurusu bitmiş", ""], [kural_is.why_not(x, LID, s) for x in (last, later)])

    def test_a_hand_written_reading_takes_only_a_hand_written_answer(self):
        """2026-12-25: taranmış belgeli ilanın (Emniyet, Trabzon, Kadıköy) okuması elle yazıldı; kuralları da elle yazılınca bağlanır."""
        self.write(reading(korunsun=True))
        a = {"imza": kural.fingerprint(kural_is.stripped(self.read())), "yanit": raw()}
        f = kural_is.DIR / f"{LID}.json"
        f.write_text(json.dumps(a), encoding="utf-8")
        self.assertEqual([], kural_is.bind(D, TABLE)[0])
        f.write_text(json.dumps({**a, "elle": True}), encoding="utf-8")
        self.assertEqual([LID], kural_is.bind(D, TABLE)[0])
        self.assertEqual([0, 1], sorted(self.read()["result"]["positions"][0]["kural"]))
        self.assertTrue(self.read()["korunsun"])
        c = Client(json.dumps(raw()))
        self.assertFalse(kural_is.step(c, self.listings, {}))
        self.assertEqual([], c.sent)                                # ücretli okumaya hiç gitmez

    def test_the_field_the_reading_named_comes_back(self):
        """Derleme, satırın alanını öteki yazılışlarıyla yazar; kuralsız kopya ilk okumanın adını taşır, imza ve sonraki derleme ondan yapılır."""
        rec = {"result": {"positions": []}, "akademik": {"rows": [{"rank": "DOCENT", "fields": ["Göz Hastalıkları / Oftalmoloji"], "fields_ilan": ["Göz Hastalıkları"], "kural": [0]}, {"rank": "DOCENT", "fields": ["Fizik"]}],
                                                        "kurallar": {"sartlar": []}}}
        self.assertEqual([{"rank": "DOCENT", "fields": ["Göz Hastalıkları"]}, {"rank": "DOCENT", "fields": ["Fizik"]}], kural_is.stripped(rec)["akademik"]["rows"])

    def test_a_listing_left_without_rules_is_told(self):
        """2026-12-26: yanıtı kesilen, belgesi gelmeyen ya da ayın sınırına takılan ilanın kuralsız kaldığını kimse görmüyordu."""
        def told():
            return json.loads(okuyucu.HEALTH.read_text(encoding="utf-8")).get("kural", "") if okuyucu.HEALTH.exists() else ""
        c = Client(json.dumps(raw()), "max_tokens")
        for _ in range(3):
            kural_is.step(c, self.listings, {})
        self.assertEqual(f"DENEME ({LID[:8]}): 1/1 kadro, okunamadı", told())
        # Yeni okunmuş, elle yazılmış, süresi bitmiş ya da portaldan kalkmış ilan sayılmaz.
        now = okuyucu.now_iso()
        months = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
        ended = " - ".join(f"{d.day} {months[d.month - 1]}" for d in (okuyucu.tr_now() - dt.timedelta(days=n) for n in (20, 15)))
        for rec, rows in ((reading(read_at=now), self.listings), (reading(korunsun=True), self.listings), (reading(range=ended), self.listings), (reading(), [])):
            self.write(rec)
            kural_is.step(c, rows, {})
            self.assertEqual("", told(), (rec.get("read_at"), rec.get("range"), len(rows)))
            self.write(reading())
            kural_is.step(c, self.listings, {})
            self.assertIn("okunamadı", told())
        kural_is.save_state({"pending": [], "attempts": {}, "spent": {okuyucu.month(): kural_is.MONTHLY_LIMIT_USD}})
        kural_is.step(c, self.listings, {})
        self.assertIn("gönderilemedi", told())
        kural_is.STATE.unlink()
        self.assertTrue(kural_is.step(Client(json.dumps(raw())), self.listings, {}))        # kuralları gelince uyarı kalkar
        self.assertEqual("", told())
        # Kuralları geldiği halde kadro kuralsız duruyorsa nedeni yazılır.
        for tested, warned, why in (({"ilanlar": {LID: {"kuralsiz": {"0": [["kimse"]]}}}}, {}, "denemede bulgu"), ({}, {LID: ["kadro 0 kuralsız kaldı (ŞOFÖR): yaş"]}, "kuralsız kaldı (ŞOFÖR)"), ({}, {}, "bağlanmadı")):
            self.write(kural_is.stripped(self.read()))
            self.assertIn(why, kural_is.unruled(self.listings, kural_is.load_state(), tested, warned))

    def test_an_error_does_not_reach_the_reader(self):
        self.assertFalse(kural_is.step(NS(messages=None), self.listings, {}))

    def test_the_reader_calls_it_last_and_survives_its_failure(self):
        state = {"listings": {LID: {}}}
        with mock.patch.object(okuyucu, "save_state") as saved:
            c = Client(json.dumps(raw()))
            self.assertEqual([True, False], [okuyucu.rule_pass(c, state, self.listings) for _ in range(2)])
            self.assertEqual(1, saved.call_count)      # yalnız okuma dosyası değişince ai/liste.json yeniden yazılır
            with mock.patch.object(kural_is, "step", side_effect=RuntimeError("bozuk")):
                self.assertFalse(okuyucu.rule_pass(c, state, self.listings))
            with mock.patch.object(kural, "KURAL", False):
                self.assertFalse(okuyucu.rule_pass(c, state, self.listings))


if __name__ == "__main__":
    unittest.main()
