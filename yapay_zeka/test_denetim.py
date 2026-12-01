"""Okuma denetimi (denetim.py): kurallar, "bir kez denetle" ve harcama korumaları. Claude'a ve portala gitmez; motor,
indirme ve Claude sahteleriyle çalışır (son sınıf gerçek denetim.jar'ı varsa onu da dener):
~/.kadrokpss/venv/bin/python -m unittest yapay_zeka/test_denetim.py"""
import datetime as dt
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import denetim  # noqa: E402
import okuyucu  # noqa: E402

TODAY = dt.date(2026, 12, 1)


def post(title="MEMUR", count=5, **kw) -> dict:
    p = {"code": None, "title": title, "place": None, "count": count, "places": [], "education": ["LISANS"], "kpss_types": ["P3"],
         "department_kpss": [], "min_score": 70, "departments": [], "any_department": True, "gender": None, "age_years": None,
         "age_rule": None, "license_classes": [], "other_conditions": []}
    p.update(kw)
    return p


def reading(lid="a1", posts=None, read_at="2026-12-01T08:00:00Z", rng="14 Aralık - 18 Aralık", **kw) -> dict:
    posts = [post()] if posts is None else posts
    result = {"declared_total": sum(p["count"] or 0 for p in posts), "academic": False, "kpss_year": 2026, "apply_start": None, "apply_end": None,
              "positions": posts, "general_conditions": [], "notes": ""}
    result.update(kw.pop("result", {}))
    rec = {"schema": 2, "id": lid, "institution": "BİR KURUM", "title": "5 MEMUR ALACAK", "range": rng, "read_at": read_at,
           "model": "claude-sonnet-5-5", "result": result, "reading": 3}
    rec.update(kw)
    return rec


# HSK 8 memur, elle düzeltilmeden önceki haliyle (2026-11-29 okuması): sertifika yolu yalnızca cümlede.
HSK_SENTENCE = ("Yukarıdaki bölümlerden mezun olmayanlar için en az lise ve dengi okul mezunu olup, başvuru tarihinde Milli Eğitim Bakanlığınca onaylı "
                "ya da kamu kurum ve kuruluşlarınca düzenlenen kurslar sonucu verilen daktilo veya bilgisayar sertifikasına sahip olmak.")
VHKI = "VERİ HAZIRLAMA VE KONTROL İŞLETMENİ"


def hsk_before() -> dict:
    return reading("hsk", [
        post("İSTATİSTİKÇİ", 1, any_department=False, departments=["Fakültelerin ilgili bölümü"]),
        post(VHKI, 7, education=["ORTAOGRETIM", "ONLISANS", "LISANS"], kpss_types=["P3", "P93", "P94"], any_department=False,
             departments=["Adalet yüksekokulu", "Adalet meslek lisesi"],
             other_conditions=[HSK_SENTENCE, "Belge: Daktilo veya bilgisayar sertifikası (bölüm şartını taşımayanlar için)"]),
    ])


def hsk_after() -> dict:
    rec = hsk_before()
    rec["result"]["positions"][1]["other_conditions"] = []
    rec["result"]["positions"].append(post(VHKI + ", SERTİFİKA İLE", None, education=["ORTAOGRETIM", "ONLISANS", "LISANS"], kpss_types=["P3", "P93", "P94"],
                                           other_conditions=["Belge: Daktilo veya bilgisayar sertifikası"]))
    return rec


def codes(rec, level=denetim.ERROR):
    return [f["code"] for f in denetim.rule_flags(rec) if f["level"] == level]


class Rules(unittest.TestCase):
    def test_hsk_before_the_fix_is_flagged_and_after_it_passes(self):
        self.assertEqual(["yol"], codes(hsk_before()))
        self.assertEqual([], codes(hsk_after()))
        # "ilgili bölüm" yalnızca uyarıdır.
        self.assertEqual(["belirsiz"], codes(hsk_after(), denetim.WARNING))

    def test_other_route_wordings(self):
        for s in ("Bölüm şartını taşımayanlar için bilgisayar işletmenliği sertifikası.",
                  "İlgili bölümlerden mezun olmak veya en az lise mezunu olup bilgisayar sertifikasına sahip olmak."):
            self.assertEqual(["yol"], codes(reading(posts=[post(other_conditions=[s])])), s)
        # Denklik ikinci yol değildir; sıradan şartlar da değildir.
        for s in ("Listedeki bölümlerden mezun olmayanlar için YÖK'ten alınmış eşdeğerlik belgesi.", "Belge: Bilgisayar işletmenliği sertifikası",
                  "B sınıfı veya en az 3 yıllık sürücü belgesine sahip olmak."):
            self.assertEqual([], codes(reading(posts=[post(other_conditions=[s])])), s)

    def test_declared_total(self):
        self.assertEqual(["toplam"], codes(reading(posts=[post(count=3)], result={"declared_total": 5})))
        # Yerlere dağılmış sayılar ve kontenjanı paylaşan (sayısız) ikiz satır toplamı bozmaz.
        shared = [post(count=None, places=[{"place": "ANKARA", "count": 2}, {"place": "İZMİR", "count": 3}]), post("MEMUR, SERTİFİKA İLE", None)]
        self.assertEqual([], codes(reading(posts=shared, result={"declared_total": 5})))
        self.assertEqual([], codes(reading(result={"declared_total": None})))

    def test_several_kpss_years_only_in_the_notes(self):
        note = {"kpss_year": 2025, "notes": "KPSS 2025 veya 2026 yılı kabul ediliyor; şemada tek yıl alanı olduğu için 2025 yazıldı."}
        self.assertEqual(["yil"], codes(reading(result=note)))
        # Şartlarda iki yılı yazan cümle varsa uygulama ikisini de kabul eder: işaret yok.
        ok = dict(note, general_conditions=["2025 veya 2026 yılı KPSS'den en az 70 puan almış olmak."])
        self.assertEqual([], codes(reading(result=ok)))
        self.assertEqual([], codes(reading(result={"kpss_year": 2026, "notes": "2026 KPSS sonuçları 01.01.2026 tarihinden sonra açıklandı."})))

    def test_end_day(self):
        self.assertEqual(dt.date(2026, 12, 18), denetim.end_day(reading()))
        self.assertEqual(dt.date(2027, 1, 8), denetim.end_day(reading(rng="28 Aralık - 8 Ocak", read_at="2026-12-20T08:00:00Z")))
        self.assertEqual(dt.date(2026, 11, 22), denetim.end_day(reading(rng="9 Kasım - 22 Kasım", read_at="2026-11-21T08:00:00Z")))
        self.assertEqual(dt.date(2026, 12, 9), denetim.end_day(reading(rng="", result={"apply_end": "2026-12-09"})))
        self.assertTrue(denetim.ended(reading(rng="9 Kasım - 22 Kasım", read_at="2026-11-21T08:00:00Z"), TODAY, None))
        self.assertFalse(denetim.ended(reading(), TODAY, None))
        self.assertTrue(denetim.ended(reading(), TODAY, {"baska"}))


class Usage:
    def __init__(self, inp=100_000, out=20_000):
        self.input_tokens, self.output_tokens, self.cache_read_input_tokens, self.cache_creation_input_tokens = inp, out, 0, 0


def message(result, stop="end_turn"):
    return types.SimpleNamespace(usage=Usage(), stop_reason=stop, model="claude-sonnet-5-5",
                                 content=[types.SimpleNamespace(type="text", text=json.dumps(result, ensure_ascii=False))])


COST = (100_000 * 2.0 + 20_000 * 10.0) / 1e6  # doğrudan çağrı tam fiyat: 0,40 $


class Guards(unittest.TestCase):
    """Sahte motor: başlığında "BOZUK" geçen satırı olan okuma şüphelidir."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = (okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE)
        okuyucu.OUT = Path(self.dir.name) / "ai"
        okuyucu.RESULTS = okuyucu.OUT / "ilan"
        okuyucu.STATE = okuyucu.OUT / "durum.json"
        okuyucu.RESULTS.mkdir(parents=True)
        okuyucu.save_state({"pending": [], "attempts": {}, "spent": {}, "listings": {}})
        self.calls, self.engine_runs, self.answer = [], [], None

    def tearDown(self):
        okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE = self.old
        self.dir.cleanup()

    def put(self, rec):
        (okuyucu.RESULTS / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")

    def get(self, lid):
        return json.loads((okuyucu.RESULTS / f"{lid}.json").read_text(encoding="utf-8"))

    def engine(self, files):
        self.engine_runs.append([Path(f).stem for f in files])
        out = {}
        for f in files:
            rec = json.loads(Path(f).read_text(encoding="utf-8"))
            bad = [p for p in rec["result"]["positions"] if "BOZUK" in p["title"]]
            out[Path(f).stem] = {"suspicious": bool(bad), "rows": [
                {"flagged": True, "title": p["title"], "tier": "Uygun Değil", "candidate": "Lisans", "blockers": [{"title": "KPSS", "summary": "tutmuyor"}], "warnings": []} for p in bad]}
        return out

    def call(self, client, params):
        self.calls.append(params)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def run_audit(self, **kw):
        return denetim.run(today=TODAY, engine=self.engine, fetch=lambda rec: (b"%PDF-1.4", []), client_factory=lambda: object(), call=self.call, **kw)

    def state(self):
        return denetim.load_audit_state()

    def report(self):
        return json.loads(denetim.report_path().read_text(encoding="utf-8"))["unresolved"] if denetim.report_path().exists() else []

    def bad(self, lid="b1", **kw):
        return reading(lid, [post("BOZUK MEMUR")], **kw)

    def test_a_clean_reading_is_audited_once_and_never_sent(self):
        self.put(reading())
        self.run_audit()
        self.run_audit()
        self.assertEqual([["a1"]], self.engine_runs)  # ikinci turda motor bile çalışmaz
        self.assertEqual([], self.calls)
        self.assertEqual("temiz", self.state()["audited"]["a1"]["sonuc"])
        self.assertFalse(denetim.report_path().exists())

    def test_an_accepted_correction_is_written_once_and_counted_twice(self):
        self.put(self.bad())
        self.answer = message(reading()["result"])
        s = self.run_audit()
        self.assertEqual((1, 1), (s["calls"], s["fixed"]))
        new = self.get("b1")
        self.assertTrue(new["denetlendi"])
        self.assertNotEqual("2026-12-01T08:00:00Z", new["read_at"])
        self.assertEqual(okuyucu.READING_VERSION, new["reading"])
        self.assertEqual("MEMUR", new["result"]["positions"][0]["title"])
        # Harcama iki sayaçta da: denetimin kendi sayacı ve okuyucunun aylık toplamı.
        m = okuyucu.month()
        self.assertAlmostEqual(COST, self.state()["spent"][m])
        self.assertAlmostEqual(COST, okuyucu.load_state()["spent"][m])
        # Telefonların indirdiği liste yeni read_at'i taşır.
        self.assertEqual(new["read_at"], json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"]["b1"])
        # İstek okuyucunun isteğidir (aynı model, talimat, şema) + işaretler.
        p = self.calls[0]
        self.assertEqual((okuyucu.MODEL, okuyucu.SYSTEM), (p["model"], p["system"][0]["text"]))
        self.assertIn("[motor]", p["messages"][0]["content"][-1]["text"])
        self.assertEqual([], self.report())
        # Düzeltilmiş okuma bir daha denetime de düzeltmeye de girmez.
        self.run_audit()
        self.run_audit()
        self.assertEqual(1, len(self.calls))
        self.assertEqual(2, len(self.engine_runs))  # ilk denetim + düzeltmenin kabul denetimi; sonraki turlarda motor da çalışmaz

    def test_a_correction_that_still_fails_keeps_the_old_reading_and_is_never_retried(self):
        self.put(self.bad())
        self.answer = message(self.bad()["result"])
        self.run_audit()
        self.assertEqual("2026-12-01T08:00:00Z", self.get("b1")["read_at"])
        self.assertNotIn("denetlendi", self.get("b1"))
        self.assertEqual(["b1"], [u["id"] for u in self.report()])
        self.assertIn("motor denetiminden geçmedi", self.report()[0]["why"])
        for _ in range(5):
            self.run_audit()
        self.assertEqual(1, len(self.calls))
        self.assertAlmostEqual(COST, self.state()["spent"][okuyucu.month()])  # reddedilen düzeltmenin parası da sayılır

    def test_a_worse_or_broken_answer_is_refused(self):
        for lid, answer in (("w1", message(dict(reading()["result"], positions=[]))), ("w2", message(reading()["result"], stop="max_tokens")),
                            ("w3", types.SimpleNamespace(usage=Usage(), stop_reason="end_turn", model="m", content=[types.SimpleNamespace(type="text", text="{bozuk")]))):
            self.put(reading(lid, [post("BOZUK A"), post("BOZUK B"), post("BOZUK C")]))
            self.answer = answer
            self.run_audit()
            self.assertNotIn("denetlendi", self.get(lid), lid)
        self.assertEqual({"w1", "w2", "w3"}, {u["id"] for u in self.report()})

    def test_an_api_error_uses_the_attempt_and_stops_the_run(self):
        for lid in ("e1", "e2"):
            self.put(self.bad(lid))
        self.answer = RuntimeError("bağlantı koptu sk-ant-" + "x" * 30)
        self.run_audit()
        self.assertEqual(1, len(self.calls))  # ikinci ilan için çağrı yapılmadı
        self.assertEqual("api_hatasi", self.state()["attempts"]["e1|2026-12-01T08:00:00Z"]["sonuc"])
        self.assertEqual({"e1", "e2"}, {u["id"] for u in self.report()})
        self.answer = message(reading()["result"])
        for _ in range(3):
            self.run_audit()
        self.assertEqual(1, len(self.calls))  # sonraki turlar da yeniden denemez

    def test_at_most_three_calls_per_run_and_the_rest_are_not_retried(self):
        for i in range(5):
            self.put(self.bad(f"m{i}"))
        self.answer = message(self.bad()["result"])
        self.run_audit()
        self.assertEqual(denetim.MAX_CORRECTIONS_PER_RUN, len(self.calls))
        self.assertEqual(5, len(self.report()))
        self.assertIn("en çok 3", [u for u in self.report() if u["id"] == "m4"][0]["why"])
        self.run_audit()
        self.assertEqual(3, len(self.calls))

    def test_the_audits_own_monthly_cap(self):
        s = self.state()
        s["spent"][okuyucu.month()] = denetim.AUDIT_MONTHLY_LIMIT_USD - denetim.RESERVE_USD + 0.01
        denetim.save_audit_state(s)
        self.put(self.bad())
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertIn("aylık sınırı", self.report()[0]["why"])

    def test_the_readers_monthly_limit_stops_corrections(self):
        st = okuyucu.load_state()
        st["spent"][okuyucu.month()] = okuyucu.MONTHLY_LIMIT_USD
        okuyucu.save_state(st)
        self.put(self.bad())
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertIn("okuyucunun aylık sınırı", self.report()[0]["why"])

    def test_a_protected_reading_is_flagged_only(self):
        self.put(self.bad(korunsun=True))
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertIn("korunan", self.report()[0]["why"])
        # Elle bakılıp onaylanınca (yeni read_at + denetim_tamam) listeden düşer.
        self.put(self.bad(korunsun=True, denetim_tamam=True, read_at="2026-12-02T08:00:00Z"))
        self.run_audit()
        self.assertEqual([], self.report())

    def test_a_corrected_reading_is_never_corrected_again_even_if_flagged(self):
        self.put(self.bad(denetlendi=True))
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertEqual(1, len(self.report()))

    def test_a_listing_is_corrected_at_most_twice_in_its_life(self):
        self.answer = message(self.bad()["result"])
        for day in (1, 2, 3, 4):  # okuyucu ilanı her gün yeniden okumuş olsun
            self.put(self.bad(read_at=f"2026-12-0{day}T08:00:00Z"))
            self.run_audit()
        self.assertEqual(denetim.MAX_CORRECTIONS_PER_ID, len(self.calls))

    def test_no_key_no_call(self):
        self.put(self.bad())
        denetim.run(today=TODAY, engine=self.engine, fetch=lambda rec: (b"%PDF", []), client_factory=lambda: None, call=self.call)
        self.assertEqual([], self.calls)
        self.assertIn("anahtarı yok", self.report()[0]["why"])

    def test_an_ended_listing_is_not_audited_and_leaves_the_list(self):
        self.put(self.bad("eski", rng="9 Kasım - 22 Kasım", read_at="2026-11-21T08:00:00Z"))
        self.put(self.bad("acik"))
        self.answer = message(self.bad()["result"])
        self.run_audit()
        self.assertEqual(["acik"], [u["id"] for u in self.report()])
        self.assertEqual("kapali", self.state()["audited"]["eski"]["sonuc"])
        # Başvurusu bitince listeden düşer.
        denetim.run(today=dt.date(2026, 12, 19), engine=self.engine, client_factory=lambda: None, call=self.call)
        self.assertEqual([], self.report())

    def test_a_later_good_reading_leaves_the_list(self):
        self.put(self.bad(korunsun=True))
        self.run_audit()
        self.assertEqual(1, len(self.report()))
        self.put(reading("b1", read_at="2026-12-02T09:00:00Z"))
        self.run_audit()
        self.assertEqual([], self.report())

    def test_the_report_is_not_rewritten_when_nothing_changes(self):
        self.put(self.bad(korunsun=True))
        self.run_audit()
        first = denetim.report_path().read_text(encoding="utf-8")
        state = denetim.state_path().read_text(encoding="utf-8")
        self.run_audit()
        self.assertEqual(first, denetim.report_path().read_text(encoding="utf-8"))
        self.assertEqual(state, denetim.state_path().read_text(encoding="utf-8"))

    def test_dry_run_writes_nothing_and_calls_nobody(self):
        for i in range(5):
            self.put(self.bad(f"k{i}"))
        s = denetim.run(dry=True, today=TODAY, engine=self.engine, client_factory=lambda: self.fail("anahtar okunmamalı"), call=self.call)
        self.assertEqual(3, len(s["would_fix"]))  # çalıştırma sınırı kuru çalıştırmada da görünür
        self.assertEqual([], self.calls)
        self.assertFalse(denetim.state_path().exists())
        self.assertFalse(denetim.report_path().exists())

    def test_without_the_engine_nothing_is_marked_audited(self):
        self.put(self.bad())
        denetim.run(today=TODAY, engine=lambda files: None, client_factory=lambda: self.fail("çağrı olmamalı"), call=self.call)
        self.assertEqual({}, self.state()["audited"])
        self.assertEqual([], self.calls)


@unittest.skipUnless(denetim.jar_path() and (Path(__file__).resolve().parent.parent / "ai" / "ilan" / "a400a053973cf0d6608e.json").exists(), "denetim.jar ya da HSK okuması yok")
class RealEngine(unittest.TestCase):
    def test_the_fixed_hsk_reading_passes_both_checks(self):
        f = Path(__file__).resolve().parent.parent / "ai" / "ilan" / "a400a053973cf0d6608e.json"
        rec = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual([], codes(rec))
        self.assertEqual([], denetim.engine_flags(denetim.run_engine([f])[f.stem]))


if __name__ == "__main__":
    unittest.main()
