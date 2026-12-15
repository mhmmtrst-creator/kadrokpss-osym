"""Mac okuyucusunun dosya ve durum işleri (okuyucu.py, 2026-12-15): atomik yazım, bozuk durum dosyası, sağlık kaydı.
Claude'a ve portala gitmez; toplu iş istemcisi sahtedir:
~/.kadrokpss/venv/bin/python -I -m unittest discover -s yapay_zeka -p 'test_*.py'"""
import inspect
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import okuyucu  # noqa: E402


class Dirs(unittest.TestCase):
    """Okuyucunun bütün dosyaları geçici bir klasörde."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = (okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH)
        okuyucu.OUT = Path(self.dir.name) / "ai"
        okuyucu.RESULTS = okuyucu.OUT / "ilan"
        okuyucu.STATE = okuyucu.OUT / "durum.json"
        okuyucu.HEALTH = okuyucu.OUT / "saglik.json"
        okuyucu.RESULTS.mkdir(parents=True)

    def tearDown(self):
        okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH = self.old
        self.dir.cleanup()

    def leftovers(self):
        return sorted(p.name for p in okuyucu.OUT.rglob(".*.tmp"))

    def health(self) -> dict:
        return json.loads(okuyucu.HEALTH.read_text(encoding="utf-8"))


# ai/durum.json'un 2026-12-14 halinin başı: yazma yarıda kalmış gibi kesik (Neon 21).
HALF_STATE = '{\n "attempts": {},\n "config": "dae2da0f480d",\n "listings": {\n  "0804d20bf683d7a5a9d9": {\n   "institution": "MARMARA ÜNİVERSİ'


class AtomicWrites(Dirs):
    def test_the_file_is_replaced_whole_and_no_temp_file_stays(self):
        p = okuyucu.OUT / "portal.json"
        okuyucu.write_atomic(p, '{"schema": 1}')
        okuyucu.write_atomic(p, '{"schema": 1, "ilanlar": []}')
        self.assertEqual({"schema": 1, "ilanlar": []}, json.loads(p.read_text(encoding="utf-8")))
        self.assertEqual([], self.leftovers())

    def test_a_failed_write_keeps_the_old_file(self):
        okuyucu.save_state({"pending": [], "attempts": {}, "spent": {"2026-12": 3.3199}, "listings": {}})
        with mock.patch.object(okuyucu.os, "replace", side_effect=OSError("disk dolu")):
            with self.assertRaises(OSError):
                okuyucu.save_state({"pending": [], "attempts": {}, "spent": {}, "listings": {}})
        self.assertEqual(3.3199, okuyucu.load_state()["spent"]["2026-12"])
        self.assertEqual([], self.leftovers())


class BrokenState(Dirs):
    def test_a_half_written_state_stops_the_run_and_is_set_aside(self):
        okuyucu.STATE.write_text(HALF_STATE, encoding="utf-8")
        okuyucu.HEALTH.write_text(json.dumps({"durum": "iyi", "hata": "", "hata_baslangici": "", "son_okuma": "2026-12-14T16:13:49Z",
                                              "nabiz": "2026-12-14T16:13:49Z"}), encoding="utf-8")
        with self.assertRaises(okuyucu.BozukDurum) as c:
            okuyucu.load_state()
        with self.assertRaises(SystemExit) as stop:
            okuyucu.stop_broken(c.exception, live=True)
        self.assertEqual(1, stop.exception.code)
        # Dosya kenarda, olduğu gibi; sağlık beklemeden "bozuk", son okuma kaybolmadı.
        aside = okuyucu.set_aside_copies(okuyucu.STATE)
        self.assertEqual(1, len(aside))
        self.assertEqual(HALF_STATE, aside[0].read_text(encoding="utf-8"))
        self.assertFalse(okuyucu.STATE.exists())
        h = self.health()
        self.assertEqual("bozuk", h["durum"])
        self.assertIn("ai/durum.json okunamadı", h["hata"])
        self.assertIn(aside[0].name, h["hata"])
        self.assertEqual("2026-12-14T16:13:49Z", h["son_okuma"])
        # Boş bir durumla devam edilmez (harcama ve haklar sıfırlanırdı): dosya elle geri konana kadar iş durur.
        with self.assertRaises(okuyucu.BozukDurum) as again:
            okuyucu.load_state()
        self.assertIn("elle", str(again.exception))
        okuyucu.STATE.write_text('{"pending": [], "attempts": {}, "spent": {"2026-12": 3.3199}, "listings": {}}', encoding="utf-8")
        self.assertEqual(3.3199, okuyucu.load_state()["spent"]["2026-12"])

    def test_a_dry_run_only_reports(self):
        okuyucu.STATE.write_text(HALF_STATE, encoding="utf-8")
        with self.assertRaises(okuyucu.BozukDurum) as c:
            okuyucu.load_state()
        with self.assertRaises(SystemExit):
            okuyucu.stop_broken(c.exception, live=False)
        self.assertEqual(HALF_STATE, okuyucu.STATE.read_text(encoding="utf-8"))
        self.assertEqual([], okuyucu.set_aside_copies(okuyucu.STATE))
        self.assertFalse(okuyucu.HEALTH.exists())

    def test_not_an_object_is_broken_too_and_a_first_run_starts_empty(self):
        self.assertEqual({"pending": [], "attempts": {}, "spent": {}, "listings": {}}, okuyucu.load_state())
        okuyucu.STATE.write_text("[]", encoding="utf-8")
        with self.assertRaises(okuyucu.BozukDurum):
            okuyucu.load_state()

    def test_the_reader_keeps_the_audits_field_in_the_health_file(self):
        okuyucu.note_health("denetim", "Denetim durdu: ai/denetim_durum.json okunamadı")
        okuyucu.write_health({"saglik": {"hatali": 0, "son_okuma": "2026-12-14T16:13:49Z"}})
        h = self.health()
        self.assertEqual(("iyi", "Denetim durdu: ai/denetim_durum.json okunamadı"), (h["durum"], h["denetim"]))
        okuyucu.note_health("denetim", "")
        self.assertNotIn("denetim", self.health())
        self.assertEqual("iyi", self.health()["durum"])


# ---------------------------------------------------------------- sahte toplu iş

class Usage:
    def __init__(self, inp=60_000, out=20_000):
        self.input_tokens, self.output_tokens, self.cache_read_input_tokens, self.cache_creation_input_tokens = inp, out, 0, 0


def one_post(title="MEMUR", count=5) -> dict:
    return {"code": None, "title": title, "place": None, "count": count, "places": [], "education": ["LISANS"], "kpss_types": ["P3"],
            "department_kpss": [], "min_score": 70, "departments": [], "any_department": True, "gender": None, "age_years": None,
            "age_rule": None, "license_classes": [], "other_conditions": [], "experience": None}


def answer(lid: str, stop: str = "end_turn", result=None, out: int = 20_000):
    result = result if result is not None else {"declared_total": 5, "academic": False, "kpss_year": 2026, "apply_start": "2026-12-15",
                                                "apply_end": "2026-12-19", "positions": [one_post()], "general_conditions": [], "notes": ""}
    text = json.dumps(result, ensure_ascii=False) if stop != "max_tokens" else json.dumps(result, ensure_ascii=False)[:40]
    msg = types.SimpleNamespace(stop_reason=stop, model="claude-sonnet-5-5", usage=Usage(out=out),
                                content=[types.SimpleNamespace(type="text", text=text)])
    return types.SimpleNamespace(custom_id=lid, result=types.SimpleNamespace(type="succeeded", message=msg))


class Batches:
    """client.messages.batches: gönderilen istekler kaydedilir; sonuçlar testin verdiği sırayla döner."""

    def __init__(self):
        self.sent, self.answers, self.status = [], {}, {}

    def create(self, requests):
        self.sent.append(requests)
        return types.SimpleNamespace(id=f"b{len(self.sent)}")

    def retrieve(self, bid):
        return types.SimpleNamespace(processing_status=self.status.get(bid, "ended"))

    def results(self, bid):
        for r in self.answers.get(bid, []):
            yield r


class Opener:
    """Portal yerine: her adres küçük bir PDF döndürür."""

    def open(self, url, timeout=0):
        return io.BytesIO(b"%PDF-1.4 deneme")


def listing(lid: str, title: str = "5 MEMUR ALACAK", institution: str = "BİR KURUM", rng: str = "15 Aralık - 19 Aralık") -> dict:
    return {"id": lid, "institution": institution, "title": title, "range": rng, "href": "ilanDetay.aspx?kod=x"}


class Fake(Dirs):
    def setUp(self):
        super().setUp()
        self.batches = Batches()
        self.client = types.SimpleNamespace(messages=types.SimpleNamespace(batches=self.batches))
        self.patches = [mock.patch.object(okuyucu, "opener", lambda: Opener()), mock.patch.object(okuyucu.time, "sleep", lambda s: None)]
        for p in self.patches:
            p.start()
        self.state = {"pending": [], "attempts": {}, "spent": {}, "listings": {}, "config": okuyucu.config_key()}

    def tearDown(self):
        for p in self.patches:
            p.stop()
        super().tearDown()

    def ask(self, request) -> str:
        return request["params"]["messages"][0]["content"][-1]["text"]


# ---------------------------------------------------------------- 3. yanıt sınırında kesilen ilan (Neon 22)

class Cuts(Fake):
    def test_the_second_try_asks_for_a_shorter_answer_and_nothing_else_changes(self):
        first, second = okuyucu.request_params(b"%PDF", "İÇİŞLERİ BAKANLIĞI", "1170 SÖZLEŞMELİ PERSONEL ALACAK"), \
            okuyucu.request_params(b"%PDF", "İÇİŞLERİ BAKANLIĞI", "1170 SÖZLEŞMELİ PERSONEL ALACAK", cut=1)
        text = second["messages"][0]["content"][-1]["text"]
        self.assertIn("yanıt sınırında kesildi", text)
        self.assertIn("general_conditions içinde yaz", text)
        self.assertIn("Hiçbir kadroyu, yeri ya da bölümü atlama", text)
        self.assertNotIn("kesildi", first["messages"][0]["content"][-1]["text"])
        # Model, yanıt sınırı, talimat ve şema aynı; düşünme payı ayarı hiç yok (azaltılmaz).
        for k in ("model", "max_tokens", "system", "output_config"):
            self.assertEqual(first[k], second[k], k)
        self.assertNotIn("thinking", second)
        self.assertEqual(okuyucu.MODEL, second["model"])

    def test_a_cut_listing_is_sent_once_more_then_left_to_the_phones(self):
        l = listing("kes1", "1170 SÖZLEŞMELİ PERSONEL ALACAK", "İÇİŞLERİ BAKANLIĞI", "7 Aralık - 11 Aralık")
        okuyucu.submit(self.client, self.state, [l], dry=False)
        self.assertNotIn("kesildi", self.ask(self.batches.sent[0][0]))
        self.batches.answers["b1"] = [answer("kes1", "max_tokens", out=128_000)]
        okuyucu.collect(self.client, self.state)
        self.assertEqual(1, self.state["listings"]["kes1"]["kesildi"])
        self.assertEqual("okunuyor", okuyucu.ai_status(l, self.state))
        okuyucu.submit(self.client, self.state, [l], dry=False)
        self.assertEqual(2, len(self.batches.sent))
        self.assertIn("yanıt sınırında kesildi", self.ask(self.batches.sent[1][0]))
        self.batches.answers["b2"] = [answer("kes1", "max_tokens", out=128_000)]
        okuyucu.collect(self.client, self.state)
        self.assertEqual(2, self.state["listings"]["kes1"]["kesildi"])
        self.assertEqual("okunmayacak", okuyucu.ai_status(l, self.state))
        okuyucu.submit(self.client, self.state, [l], dry=False)
        self.assertEqual(2, len(self.batches.sent))  # üçüncü kez gönderilmez

    def test_the_short_second_answer_is_published(self):
        l = listing("kes2")
        self.state["listings"]["kes2"] = {"kesildi": 1}
        okuyucu.submit(self.client, self.state, [l], dry=False)
        self.batches.answers["b1"] = [answer("kes2")]
        okuyucu.collect(self.client, self.state)
        self.assertEqual("okundu", okuyucu.ai_status(l, self.state))


# ---------------------------------------------------------------- 5. toplu iş kaydı, sağlık, uyandırma (Neon 25)

class Broken(Exception):
    """Toplu iş sonuçları inerken kopan bağlantı."""


class Bookkeeping(Fake):
    def test_a_collected_batch_leaves_pending_at_once(self):
        # İki toplu iş: birincisi toplanır, ikincisinin sonuçları inerken bağlantı kopar. Birincisi bir daha sayılmaz.
        self.state["pending"] = [{"batch": "b1", "ids": ["a1"], "sent": "2026-12-15T08:00:00Z"},
                                 {"batch": "b2", "ids": ["a2"], "sent": "2026-12-15T08:15:00Z"}]
        self.batches.answers["b1"] = [answer("a1")]

        def broken(bid):
            if bid == "b2":
                raise Broken("bağlantı koptu")
            return iter(self.batches.answers[bid])
        with mock.patch.object(self.batches, "results", broken):
            with self.assertRaises(Broken):
                okuyucu.collect(self.client, self.state)
        saved = okuyucu.load_state()
        self.assertEqual(["b2"], [p["batch"] for p in saved["pending"]])
        once = saved["spent"][okuyucu.month()]
        first = okuyucu.stored("a1")["read_at"]
        self.batches.answers["b2"] = [answer("a2")]
        okuyucu.collect(self.client, saved)
        self.assertEqual([], saved["pending"])
        self.assertAlmostEqual(2 * once, saved["spent"][okuyucu.month()])
        self.assertEqual(first, okuyucu.stored("a1")["read_at"])

    def test_a_batch_broken_halfway_goes_on_where_it_stopped(self):
        self.state["pending"] = [{"batch": "b1", "ids": ["a1", "a2"], "sent": "2026-12-15T08:00:00Z"}]

        def halfway(bid):
            yield answer("a1")
            raise Broken("bağlantı koptu")
        with mock.patch.object(self.batches, "results", halfway):
            with self.assertRaises(Broken):
                okuyucu.collect(self.client, self.state)
        saved = okuyucu.load_state()
        self.assertEqual(["a1"], saved["pending"][0]["toplanan"])
        once = saved["spent"][okuyucu.month()]
        first = okuyucu.stored("a1")["read_at"]
        self.batches.answers["b1"] = [answer("a1"), answer("a2")]
        okuyucu.collect(self.client, saved)
        self.assertEqual([], saved["pending"])
        self.assertAlmostEqual(2 * once, saved["spent"][okuyucu.month()])  # a1 iki kez sayılmadı
        self.assertEqual(first, okuyucu.stored("a1")["read_at"])  # telefonlar a1'i yeniden indirmez
        self.assertTrue(okuyucu.stored("a2"))


class HealthComesBack(Fake):
    def setUp(self):
        super().setUp()
        okuyucu.write_atomic(okuyucu.RESULTS / "a1.json", json.dumps({"schema": 2, "id": "a1", "read_at": "2026-12-14T16:13:49Z",
                                                                     "result": {"positions": [one_post()]}, "reading": okuyucu.READING_VERSION}))
        self.rows = [listing("a1")]
        for _ in range(okuyucu.FAILS_TO_ALERT):
            okuyucu.health(self.state, False, "kamuilan portalı açılmadı (HTTP 503)")
        self.state["saglik"]["son_okuma"] = "2026-12-14T16:13:49Z"
        okuyucu.write_health(self.state)
        self.assertEqual("bozuk", self.health()["durum"])

    def test_the_portal_answers_and_nothing_is_left(self):
        okuyucu.run(self.client, self.state, self.rows, 0)
        h = self.health()
        self.assertEqual(("iyi", "", ""), (h["durum"], h["hata"], h["hata_baslangici"]))
        self.assertEqual("2026-12-14T16:13:49Z", h["son_okuma"])  # hiçbir şey okunmadı
        self.assertEqual([], self.batches.sent)

    def test_not_while_a_batch_is_pending(self):
        self.state["pending"] = [{"batch": "b1", "ids": ["a2"], "sent": "2026-12-15T08:00:00Z"}]
        self.batches.status["b1"] = "in_progress"
        okuyucu.run(self.client, self.state, self.rows, 0)
        self.assertEqual("bozuk", self.health()["durum"])

    def test_not_when_this_run_failed(self):
        self.state["config"] = "000000000000"  # deneme isteği gerekir ve geçmez
        self.client.messages.create = mock.Mock(side_effect=RuntimeError("Error code: 400 - too many union types"))
        okuyucu.run(self.client, self.state, self.rows + [listing("yeni", "3 MEMUR ALACAK")], 0)
        self.assertEqual("bozuk", self.health()["durum"])
        self.assertEqual(okuyucu.FAILS_TO_ALERT + 1, self.state["saglik"]["hatali"])

    def test_while_broken_new_listings_wake_the_phones(self):
        # Okuma "bozuk"ken okunmamış ilan "okunmayacak": macliste.js sayar, telefonlar uyanır ve ilanı kendileri okur.
        self.state["config"] = "000000000000"
        self.client.messages.create = mock.Mock(side_effect=RuntimeError("Error code: 400 - too many union types"))
        rows = self.rows + [listing("yeni", "3 MEMUR ALACAK")]
        okuyucu.run(self.client, self.state, rows, 0)
        portal = {r["id"]: r["ai"] for r in json.loads((okuyucu.OUT / "portal.json").read_text(encoding="utf-8"))["ilanlar"]}
        self.assertEqual({"a1": "okundu", "yeni": "okunmayacak"}, portal)
        self.state["pending"] = [{"batch": "b9", "ids": ["bekleyen"]}]
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("bekleyen"), self.state))
        # Okuma düzelince yeniden "okunuyor" (Mac okur).
        okuyucu.health(self.state, True)
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("yeni"), self.state))


# ---------------------------------------------------------------- 8. süre uzatım ilanı

# İçişleri uzatma ilanının (e5525407) 14 Aralık'taki kendi okumasının notu (kadrosuz).
NOTICE_NOTES = ("Bu ilan yalnızca süre uzatım ilanıdır; kadro veya pozisyon içermez. 23.11.2026 tarihli 33439 sayılı Resmî Gazete'de"
                " yayımlanan 4/B sözleşmeli personel alım ilanının başvuru süresi 18 Aralık 2026 saat 16.00'ya kadar uzatılmıştır"
                " (başvuru başlangıcı 07 Aralık 2026, önceki bitiş 11 Aralık 2026). Kadro bilgileri asıl ilanda yer almaktadır.")


def notice_result() -> dict:
    return {"declared_total": None, "academic": False, "kpss_year": None, "apply_start": "2026-12-07", "apply_end": "2026-12-18",
            "positions": [], "general_conditions": [], "notes": NOTICE_NOTES}


class Extension(Fake):
    def put(self, lid, title, institution="İÇİŞLERİ BAKANLIĞI", read_at="2026-12-01T10:31:13Z", apply_end="2026-12-11", posts=None):
        rec = {"schema": 2, "id": lid, "institution": institution, "title": title, "range": "7 Aralık - 11 Aralık", "read_at": read_at,
               "model": "claude-sonnet-5-5", "reading": okuyucu.READING_VERSION, "korunsun": True,
               "result": {"declared_total": 1170, "academic": False, "kpss_year": 2026, "apply_start": "2026-12-07", "apply_end": apply_end,
                          "positions": posts or [one_post("VERİ HAZIRLAMA VE KONTROL İŞLETMENİ", 1170)],
                          "general_conditions": ["Güvenlik soruşturması olumlu sonuçlanmış olmak."], "notes": "Kadrolar Ek-1 tablolarından okundu."}}
        okuyucu.write_atomic(okuyucu.RESULTS / f"{lid}.json", json.dumps(rec, ensure_ascii=False))

    def read_notice(self, lid="uzatma"):
        self.state["listings"][lid] = {"institution": "İÇİŞLERİ BAKANLIĞI", "title": "SÜRE UZATIM İLANI", "range": "14 Aralık - 24 Aralık"}
        self.state["pending"] = [{"batch": "b1", "ids": [lid], "sent": "2026-12-14T12:00:00Z"}]
        self.batches.answers["b1"] = [answer(lid, result=notice_result())]
        okuyucu.collect(self.client, self.state)
        return okuyucu.stored(lid)

    def test_the_wordings(self):
        for t in ("SÜRE UZATIM İLANI", NOTICE_NOTES, "Başvuru süresi uzatılmıştır.", "süre uzatma ilanı", "BAŞVURU SÜRESİ UZATILDI"):
            self.assertTrue(okuyucu.names_extension(t), t)
        for t in ("Başvuru süresi uzatılmayacaktır.", "Süre uzatılmaz.", "Başvurular 18 Aralık'ta biter.", "1170 SÖZLEŞMELİ PERSONEL ALACAK"):
            self.assertFalse(okuyucu.names_extension(t), t)

    def test_one_matching_original_gives_its_posts_with_the_notices_dates(self):
        self.put("asil", "1170 SÖZLEŞMELİ PERSONEL ALACAK")
        self.put("kaymakam", "60 KAYMAKAM ADAYI ALACAK", apply_end="2026-12-07", posts=[one_post("KAYMAKAM ADAYI", 60)])
        self.put("baska", "5 SÖZLEŞMELİ PERSONEL ALACAK", institution="ADALET BAKANLIĞI")
        rec = self.read_notice()
        orig = okuyucu.stored("asil")
        self.assertEqual(orig["result"]["positions"], rec["result"]["positions"])
        self.assertEqual(orig["result"]["general_conditions"], rec["result"]["general_conditions"])
        self.assertEqual((1170, 2026), (rec["result"]["declared_total"], rec["result"]["kpss_year"]))
        self.assertEqual(("2026-12-07", "2026-12-18"), (rec["result"]["apply_start"], rec["result"]["apply_end"]))
        self.assertTrue(rec["korunsun"])
        self.assertEqual("asil", rec["asil_ilan"])
        self.assertIn("asıl ilanın okumasından (asil) alındı", rec["result"]["notes"])
        self.assertIn(NOTICE_NOTES, rec["result"]["notes"])
        self.assertEqual(("SÜRE UZATIM İLANI", "14 Aralık - 24 Aralık"), (rec["title"], rec["range"]))
        # Kadrolu ve korunan: bir daha okunmaz, bağlantılı belge ya da Kariyer Kapısı da aranmaz.
        l = listing("uzatma", "SÜRE UZATIM İLANI", "İÇİŞLERİ BAKANLIĞI", "14 Aralık - 24 Aralık")
        self.assertFalse(okuyucu.stale(l) or okuyucu.postless(l, self.state) or okuyucu.kk_due(l, self.state))
        self.assertEqual([], okuyucu.extension_warnings([l]))

    def test_no_or_several_candidates_change_nothing_and_are_reported(self):
        rec = self.read_notice()
        self.assertEqual([], rec["result"]["positions"])
        self.assertNotIn("korunsun", rec)
        l = listing("uzatma", "SÜRE UZATIM İLANI", "İÇİŞLERİ BAKANLIĞI", "14 Aralık - 24 Aralık")
        self.assertIn("konusu tutan ilan yok", okuyucu.extension_warnings([l])[0])
        self.put("asil1", "1170 SÖZLEŞMELİ PERSONEL ALACAK")
        self.put("asil2", "40 SÖZLEŞMELİ PERSONEL ALACAK", read_at="2026-11-20T08:00:00Z")
        self.assertIn("birden çok aday: asil1, asil2", okuyucu.extension_warnings([l])[0])
        # Uyarı ai/saglik.json'a yazılır (okumayı bozmaz); eşleşen ilan çıkınca kalkar. (Bağlantılı belgeler ve Kariyer
        # Kapısı bugün denendi: bu çalıştırmada yeniden gönderilmez, ai/durum.json'daki e5525407 gibi.)
        self.state["listings"]["uzatma"].update(ekler=[], ekler_denendi=True, kk_bakildi=okuyucu.today())
        okuyucu.run(self.client, self.state, [l], 0)
        self.assertEqual([], self.batches.sent)
        h = self.health()
        self.assertEqual("iyi", h["durum"])
        self.assertEqual(1, len(h["uyarilar"]))
        self.assertIn("uzatma | İÇİŞLERİ BAKANLIĞI | SÜRE UZATIM İLANI", h["uyarilar"][0])
        (okuyucu.RESULTS / "uzatma.json").unlink()
        okuyucu.run(self.client, self.state, [l], 0)
        self.assertNotIn("uyarilar", self.health())

    def test_the_closing_hour_is_the_notices(self):
        self.put("asil", "1170 SÖZLEŞMELİ PERSONEL ALACAK")
        rec = okuyucu.stored("asil")
        rec["result"]["apply_end_hour"] = "16:00"
        okuyucu.write_atomic(okuyucu.RESULTS / "asil.json", json.dumps(rec, ensure_ascii=False))
        self.state["listings"]["uzatma"] = {"institution": "İÇİŞLERİ BAKANLIĞI", "title": "SÜRE UZATIM İLANI", "range": "14 Aralık - 24 Aralık"}
        self.state["pending"] = [{"batch": "b1", "ids": ["uzatma"], "sent": "2026-12-14T12:00:00Z"}]
        self.batches.answers["b1"] = [answer("uzatma", result=dict(notice_result(), apply_end_hour="17.30"))]
        okuyucu.collect(self.client, self.state)
        self.assertEqual(("2026-12-18", "17:30"), (okuyucu.stored("uzatma")["result"]["apply_end"], okuyucu.stored("uzatma")["result"]["apply_end_hour"]))

    def test_an_old_or_later_ending_reading_is_not_the_original(self):
        self.put("eski", "1170 SÖZLEŞMELİ PERSONEL ALACAK", read_at="2026-08-01T08:00:00Z")  # 120 günden eski
        self.put("sonra", "1170 SÖZLEŞMELİ PERSONEL ALACAK", apply_end="2026-12-30")  # uzatmadan sonra bitiyor
        self.assertEqual([], self.read_notice()["result"]["positions"])


# ---------------------------------------------------------------- 9. kapanış saati (Neon 6)

class ClosingHour(unittest.TestCase):
    def test_the_field_and_its_rule(self):
        self.assertEqual({"type": "string"}, okuyucu.SCHEMA["properties"]["apply_end_hour"])
        self.assertIn("apply_end_hour", okuyucu.SCHEMA["required"])
        self.assertIn("17b. apply_end_hour:", okuyucu.SYSTEM)
        # API en çok 16 birleşik (null alabilen) alan kabul eder: yeni alan "" ile istenir, sayı 12'de kalır.
        dump = json.dumps(okuyucu.SCHEMA)
        self.assertEqual(12, dump.count('{"type": "null"}'))
        # deneyim_cikar.py kuralı bu iki işaretle kesip alır.
        self.assertIn("14b. experience:", okuyucu.SYSTEM)
        self.assertIn("\n15. declared_total", okuyucu.SYSTEM)

    def test_the_hour_is_written_as_hh_mm_or_null(self):
        for given, want in (("16.00", "16:00"), ("16:00", "16:00"), ("9:00", "09:00"), ("23.59", "23:59"), ("", None),
                            ("saat 16", None), ("25:00", None), (None, None)):
            self.assertEqual(want, okuyucu.restore_nulls({"apply_end_hour": given, "positions": []})["apply_end_hour"], given)
        self.assertNotIn("apply_end_hour", okuyucu.restore_nulls({"positions": []}))  # eski okumalar olduğu gibi


# ---------------------------------------------------------------- 12a. yaşın sayıldığı gün (age_ref_date)

def valid(schema: dict, value) -> bool:
    """API şemasının bu dosyada kullanılan alt kümesi için küçük bir denetleyici (jsonschema kurulu değil)."""
    if "anyOf" in schema:
        return any(valid(s, value) for s in schema["anyOf"])
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict):
            return False
        props = schema["properties"]
        if schema.get("additionalProperties") is False and set(value) - set(props):
            return False
        return all(k in value for k in schema.get("required", [])) and all(valid(props[k], v) for k, v in value.items())
    if t == "array":
        return isinstance(value, list) and all(valid(schema["items"], v) for v in value)
    ok = {"string": isinstance(value, str), "integer": isinstance(value, int) and not isinstance(value, bool),
          "number": isinstance(value, (int, float)) and not isinstance(value, bool), "boolean": isinstance(value, bool),
          "null": value is None}.get(t, False)
    return ok and ("enum" not in schema or value in schema["enum"])


def model_answer(result_day="", row_day="") -> dict:
    """Modelin şemaya göre verdiği tam yanıt: her alan var, değeri olmayan "" ile."""
    return {"declared_total": 5, "academic": False, "kpss_year": 2026, "apply_start": "2026-12-15", "apply_end": "2026-12-19",
            "apply_end_hour": "", "age_ref_date": result_day, "positions": [dict(one_post(), age_ref_date=row_day)],
            "general_conditions": [], "notes": ""}


class AgeReferenceDay(unittest.TestCase):
    def test_the_field_and_its_rule(self):
        for schema in (okuyucu.SCHEMA, okuyucu.POSITION):
            self.assertEqual({"type": "string"}, schema["properties"]["age_ref_date"])
            self.assertIn("age_ref_date", schema["required"])
        # Tek kural eklendi, 12'nin hemen ardına; başka kural değişmedi.
        self.assertIn("\n12a. age_ref_date:", okuyucu.SYSTEM)
        self.assertLess(okuyucu.SYSTEM.index("\n12. age_years"), okuyucu.SYSTEM.index("\n12a. age_ref_date"))
        self.assertLess(okuyucu.SYSTEM.index("\n12a. age_ref_date"), okuyucu.SYSTEM.index("\n13. license_classes"))
        self.assertIn("Never guess a year.", okuyucu.SYSTEM)
        # API en çok 16 birleşik alan kabul eder: iki yeni alan "" ile istenir, sayı 12'de kalır.
        self.assertEqual(12, json.dumps(okuyucu.SCHEMA).count('{"type": "null"}'))
        # Okuma sürümü, şema sürümü ve model aynı: var olan okumalar yeniden okunmaz.
        self.assertEqual((3, 2, "claude-sonnet-5-5"), (okuyucu.READING_VERSION, okuyucu.SCHEMA_VERSION, okuyucu.MODEL))

    def test_the_schema_takes_the_answer_with_and_without_a_day_in_both_places(self):
        for result_day, row_day in (("", ""), ("2027-01-01", ""), ("", "2026-12-19"), ("2027-01-01", "2026-12-19")):
            self.assertTrue(valid(okuyucu.SCHEMA, model_answer(result_day, row_day)), (result_day, row_day))
        # Şema katıdır: model alanı her zaman yazar, günü yoksa "" ile.
        missing = model_answer()
        missing.pop("age_ref_date")
        self.assertFalse(valid(okuyucu.SCHEMA, missing))
        self.assertTrue(valid(okuyucu.SCHEMA, dict(model_answer(), apply_end_hour="16:00")))

    def test_only_a_real_day_is_written_and_old_readings_stay_as_they_are(self):
        r = okuyucu.restore_nulls(model_answer())
        self.assertNotIn("age_ref_date", r)
        self.assertNotIn("age_ref_date", r["positions"][0])
        r = okuyucu.restore_nulls(model_answer("2027-01-01", " 2026-12-19 "))
        self.assertEqual(("2027-01-01", "2026-12-19"), (r["age_ref_date"], r["positions"][0]["age_ref_date"]))
        for bad in ("2027-02-30", "01.01.2027", "2027", "sınav yılı 1 Ocak", None, 20270101):
            r = okuyucu.restore_nulls(model_answer(bad, bad))
            self.assertNotIn("age_ref_date", r, bad)
            self.assertNotIn("age_ref_date", r["positions"][0], bad)
        old = {"apply_end": "2026-12-19", "positions": [one_post()]}
        self.assertEqual({"apply_end": "2026-12-19", "positions": [one_post()]}, okuyucu.restore_nulls(old))

    def test_an_extension_moves_a_last_day_reference_and_keeps_an_exam_year_one(self):
        orig = {"id": "asil", "result": {"apply_start": "2026-12-07", "apply_end": "2026-12-11", "age_ref_date": "2026-12-11", "notes": "",
                                         "positions": [dict(one_post("A"), age_ref_date="2026-12-11"), dict(one_post("B"), age_ref_date="2027-01-01"),
                                                       one_post("C")]}}
        rec = {"id": "uzatma", "title": "SÜRE UZATIM İLANI", "result": dict(notice_result())}
        res = okuyucu.extended_record(rec, orig)["result"]
        self.assertEqual("2026-12-18", res["age_ref_date"])
        self.assertEqual(["2026-12-18", "2027-01-01", None], [p.get("age_ref_date") for p in res["positions"]])
        self.assertEqual("2026-12-11", orig["result"]["age_ref_date"])  # asıl ilanın okuması değişmez


# ---------------------------------------------------------------- bozuk durum dosyasının git'ten onarımı (kullanıcı: "kendini onarsın")

GIT = shutil.which("git")


def git(root, *args) -> str:
    """Geçici, yalnızca yerel deneme deposunda git; kullanıcının ayarları, kancaları ve imzası işe karışmaz."""
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    p = subprocess.run([GIT, "-c", "user.name=deneme", "-c", "user.email=deneme@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null", "-c", "init.defaultBranch=main", *args],
                       cwd=str(root), capture_output=True, env=env, timeout=60)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8", "replace"))
    return p.stdout.decode("utf-8", "replace")


def state_text(state: dict) -> str:
    """ai/durum.json'un save_state'teki biçimi."""
    return json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True)


# ai/durum.json'un 2026-12-14'teki değerleriyle küçük bir durum (yeni okuma ayarı denenmiş: config güncel).
GOOD_STATE = {"attempts": {}, "config": okuyucu.config_key(), "pending": [], "spent": {"2026-11": 9.1118, "2026-12": 3.3199},
              "listings": {"0804d20bf683d7a5a9d9": {"institution": "MARMARA ÜNİVERSİTESİ", "range": "11 Aralık - 25 Aralık",
                                                    "seen": "2026-12-14", "title": "3 SÖZLEŞMELİ PERSONEL ALACAK"}},
              "saglik": {"hata": "", "hatali": 0, "ilk_hata": "", "son_okuma": "2026-12-14T14:01:53Z"}}
HEALTHY = {"durum": "iyi", "hata": "", "hata_baslangici": "", "son_okuma": "2026-12-14T14:01:53Z", "nabiz": "2026-12-14T14:01:53Z"}
LOST = "msgbatch_016AMH3b6ghcX64y46Yc6vQC"
LOST_IDS = ["c2aae6dcdb99dad2eb94", "6557cf5f9c7e0f19ea1d", "82cdff47d8b335c53e3f"]


@unittest.skipUnless(GIT, "git yok")
class SelfRestore(Fake):
    """Geçici bir git deposu (yalnızca yerel): ai/ deponun kökünde, .gitignore canlı depodaki gibi."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.dir.name)
        (self.root / ".gitignore").write_text(".*.tmp\n*.bozuk-*.json\n", encoding="utf-8")
        okuyucu.HEALTH.write_text(json.dumps(HEALTHY), encoding="utf-8")
        git(self.root, "init", "-q", ".")

    def commit(self, state=None, text=None):
        if state is not None or text is not None:
            okuyucu.STATE.write_text(text if text is not None else state_text(state), encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "deneme")

    def head(self) -> bytes:
        return git(self.root, "show", "HEAD:ai/durum.json").encode("utf-8")

    def deletions(self) -> list:
        return [x for x in git(self.root, "status", "--porcelain", "ai").splitlines() if "D" in x[:2]]

    def stop(self, live=True) -> int:
        with self.assertRaises(okuyucu.BozukDurum) as c:
            okuyucu.load_state()
        with self.assertRaises(SystemExit) as stop:
            okuyucu.stop_broken(c.exception, live=live)
        return stop.exception.code

    def test_the_last_committed_state_is_put_back_and_nothing_is_deleted(self):
        self.commit(GOOD_STATE)
        okuyucu.STATE.write_text(HALF_STATE, encoding="utf-8")
        self.assertEqual(1, self.stop())
        # Bozuk dosya kenarda (yayımlanmaz), yerinde git'teki son sürümü.
        aside = okuyucu.set_aside_copies(okuyucu.STATE)
        self.assertEqual([HALF_STATE], [a.read_text(encoding="utf-8") for a in aside])
        self.assertEqual(self.head(), okuyucu.STATE.read_bytes())
        status = git(self.root, "status", "--porcelain", "ai")
        self.assertEqual([], self.deletions())
        self.assertNotIn("durum", status)  # ne silme ne değişiklik; kenardaki kopya .gitignore'da
        self.assertIn(" M ai/saglik.json", status)  # bu çalıştırmada yalnızca sağlık yayımlanır
        # Sağlık bu çalıştırma için "bozuk", sade bir Türkçe iletiyle; son okuma kaybolmadı.
        h = self.health()
        self.assertEqual(("bozuk", "2026-12-14T14:01:53Z"), (h["durum"], h["son_okuma"]))
        self.assertIn("ai/durum.json bozuktu, son yayımlanan sürümü geri kondu; bozuk kopya: ai/" + aside[0].name, h["hata"])
        self.assertIn("Bu çalıştırma durdu, sonraki geri konan dosyayla sürer.", h["hata"])
        # Sonraki çalıştırma geri konan dosyayla başlar; sağlık bilinen kuralla "iyi"ye döner.
        state = okuyucu.load_state()
        self.assertEqual(GOOD_STATE, state)
        lid = "0804d20bf683d7a5a9d9"
        okuyucu.write_atomic(okuyucu.RESULTS / f"{lid}.json", json.dumps({"schema": 2, "id": lid, "read_at": "2026-12-14T14:01:53Z",
                                                                         "result": {"positions": [one_post()]}, "reading": okuyucu.READING_VERSION}))
        okuyucu.run(self.client, state, [listing(lid, "3 SÖZLEŞMELİ PERSONEL ALACAK", "MARMARA ÜNİVERSİTESİ", "11 Aralık - 25 Aralık")], 0)
        self.assertEqual([], self.batches.sent)
        self.assertEqual(("iyi", ""), (self.health()["durum"], self.health()["hata"]))
        self.assertEqual([], self.deletions())

    def test_a_conflict_left_by_git_pull_is_repaired_too(self):
        self.commit(GOOD_STATE)
        conflict = state_text(GOOD_STATE).replace(' "spent": {', '<<<<<<< HEAD\n "spent": {', 1)  # çözülmemiş birleştirme izi
        okuyucu.STATE.write_text(conflict, encoding="utf-8")
        self.assertEqual(1, self.stop())
        self.assertEqual(self.head(), okuyucu.STATE.read_bytes())
        self.assertEqual([conflict], [a.read_text(encoding="utf-8") for a in okuyucu.set_aside_copies(okuyucu.STATE)])
        self.assertEqual("bozuk", self.health()["durum"])
        self.assertEqual(GOOD_STATE, okuyucu.load_state())

    def test_without_a_version_in_git_it_halts_as_before(self):
        self.commit()  # depoda durum dosyası yok
        okuyucu.STATE.write_text(HALF_STATE, encoding="utf-8")
        self.assertEqual(1, self.stop())
        self.assertFalse(okuyucu.STATE.exists())
        aside = okuyucu.set_aside_copies(okuyucu.STATE)
        self.assertEqual([HALF_STATE], [a.read_text(encoding="utf-8") for a in aside])
        self.assertEqual([], self.deletions())  # git'te olmayan dosya: silme gönderilmez
        h = self.health()
        self.assertEqual("bozuk", h["durum"])
        self.assertIn("ai/durum.json okunamadı", h["hata"])
        self.assertIn("git'te iyi bir sürümü de yok, elle geri konmadan bu iş çalışmaz", h["hata"])
        # Sonraki çalıştırma da durur (boş durumla başlamaz), yeni bir kopya da çıkmaz.
        self.assertEqual(1, self.stop())
        self.assertEqual(aside, okuyucu.set_aside_copies(okuyucu.STATE))
        self.assertFalse(okuyucu.STATE.exists())

    def test_a_broken_version_in_git_is_left_as_git_has_it(self):
        self.commit(text=HALF_STATE)  # bozuk dosya git'e de girmiş (ör. elle yanlış düzenlenip gönderilmiş)
        okuyucu.STATE.write_text("{", encoding="utf-8")
        self.assertEqual(1, self.stop())
        self.assertEqual(self.head(), okuyucu.STATE.read_bytes())
        self.assertNotIn("durum", git(self.root, "status", "--porcelain", "ai"))  # ne silme ne değişiklik
        self.assertEqual(["{"], [a.read_text(encoding="utf-8") for a in okuyucu.set_aside_copies(okuyucu.STATE)])
        self.assertIn("git'teki son sürümü de bozuk, elle düzeltilmeden bu iş çalışmaz", self.health()["hata"])
        # Sonraki çalıştırmalar da durur; dosya git'teki gibi olduğu için yeni kopya çıkmaz.
        self.assertEqual(1, self.stop())
        self.assertEqual(1, len(okuyucu.set_aside_copies(okuyucu.STATE)))
        self.assertEqual(self.head(), okuyucu.STATE.read_bytes())

    def test_a_missing_file_with_a_copy_aside_comes_back_from_git(self):
        self.commit(GOOD_STATE)
        okuyucu.set_aside(okuyucu.STATE)  # önceki bir çalıştırma kenara almış, dosya yok
        self.assertEqual(1, self.stop())
        self.assertEqual(self.head(), okuyucu.STATE.read_bytes())
        self.assertEqual([], self.deletions())
        self.assertIn("(önceden)", self.health()["hata"])
        self.assertEqual(GOOD_STATE, okuyucu.load_state())

    def test_dry_and_page_runs_never_restore_or_move(self):
        self.commit(GOOD_STATE)
        okuyucu.STATE.write_text(HALF_STATE, encoding="utf-8")
        self.assertEqual(1, self.stop(live=False))
        self.assertEqual(HALF_STATE, okuyucu.STATE.read_text(encoding="utf-8"))
        self.assertEqual([], okuyucu.set_aside_copies(okuyucu.STATE))
        self.assertEqual(HEALTHY, self.health())
        # main yalnızca canlı çalıştırmada onarır: --kuru ve --sayfa "live" değildir (main burada çağrılmaz).
        self.assertIn("stop_broken(e, live=not a.sayfa and not a.kuru)", inspect.getsource(okuyucu.main))

    def lost_run(self, cut: str) -> str:
        """Kaybolan çalıştırmanın durumu: bir toplu iş göndermiş, sonra dosya [cut]'tan sonra kesilmiş."""
        sent = dict(GOOD_STATE, pending=[{"batch": LOST, "ids": LOST_IDS, "sent": "2026-12-15T10:00:00Z"}])
        text = state_text(sent)
        return text[:text.index(cut) + len(cut)]

    def test_a_batch_sent_in_the_lost_run_is_kept_and_not_sent_again(self):
        self.commit(GOOD_STATE)
        okuyucu.STATE.write_text(self.lost_run('"saglik"'), encoding="utf-8")
        self.assertEqual(1, self.stop())
        state = okuyucu.load_state()
        self.assertEqual([LOST], [p["batch"] for p in state["pending"]])
        self.assertEqual((LOST_IDS, "2026-12-15T10:00:00Z"), (state["pending"][0]["ids"], state["pending"][0]["sent"]))
        self.assertTrue(state["pending"][0]["kurtarildi"])
        self.assertEqual({k: v for k, v in GOOD_STATE.items() if k != "pending"}, {k: v for k, v in state.items() if k != "pending"})
        self.assertIn(LOST, self.health()["hata"])
        self.assertEqual([], self.deletions())
        # Sonraki çalıştırma: toplu iş sürüyor; ilanları yeniden gönderilmez, yalnızca yeni ilan gönderilir.
        self.batches.status[LOST] = "in_progress"
        rows = [listing(i) for i in LOST_IDS] + [listing("aaaaaaaaaaaaaaaaaaaa", "7 MEMUR ALACAK")]
        okuyucu.submit(self.client, state, rows, dry=False)
        self.assertEqual([["aaaaaaaaaaaaaaaaaaaa"]], [[r["custom_id"] for r in b] for b in self.batches.sent])
        # Toplu iş bitince sonuçları toplanır: para boşa gitmez.
        self.batches.status[LOST] = "ended"
        self.batches.answers[LOST] = [answer(i) for i in LOST_IDS]
        okuyucu.collect(self.client, state)
        self.assertEqual([okuyucu.published_at(okuyucu.stored(i)) is not None for i in LOST_IDS], [True] * 3)
        self.assertNotIn(LOST, [p["batch"] for p in state["pending"]])

    def test_a_batch_cut_in_its_list_keeps_what_can_be_read(self):
        self.commit(GOOD_STATE)
        okuyucu.STATE.write_text(self.lost_run(f'"{LOST_IDS[1]}"'), encoding="utf-8")
        self.stop()
        self.assertEqual([LOST_IDS[:2]], [p["ids"] for p in okuyucu.load_state()["pending"]])

    def test_a_batch_without_its_listings_cannot_be_kept(self):
        # Kimliği var ama ilanları okunamıyor: eklenmez (en kötü durum: o toplu iş bir kez daha ödenir).
        self.commit(GOOD_STATE)
        okuyucu.STATE.write_text(self.lost_run(LOST + '"'), encoding="utf-8")
        self.stop()
        self.assertEqual([], okuyucu.load_state()["pending"])
        # Git'teki durumda zaten bekleyen toplu iş iki kez eklenmez.
        both = dict(GOOD_STATE, pending=[{"batch": LOST, "ids": LOST_IDS, "sent": "2026-12-15T10:00:00Z"}])
        self.assertEqual([], okuyucu.lost_batches(state_text(both), both))

    def test_a_kept_batch_the_api_does_not_know_is_dropped(self):
        class NotFound(Exception):
            status_code = 404

        def retrieve(bid):
            raise NotFound(f"Error code: 404 - {bid}")
        state = dict(GOOD_STATE, pending=[{"batch": LOST, "ids": LOST_IDS, "sent": "2026-12-15T10:00:00Z", "kurtarildi": "2026-12-15T10:20:00Z"}])
        with mock.patch.object(self.batches, "retrieve", retrieve):
            okuyucu.collect(self.client, state)
            self.assertEqual([], state["pending"])
            # Kendi gönderdiği bir toplu işte aynı hata eskisi gibi çalıştırmayı durdurur.
            state["pending"] = [{"batch": "msgbatch_kendi0000000000000000", "ids": LOST_IDS, "sent": "2026-12-15T10:00:00Z"}]
            with self.assertRaises(NotFound):
                okuyucu.collect(self.client, state)


if __name__ == "__main__":
    unittest.main()
