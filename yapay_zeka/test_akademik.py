# -*- coding: utf-8 -*-
"""Akademik kadro okuması (akademik.py, 2026-12-19). Claude'a ve portala gitmez; toplu iş istemcisi sahtedir:
~/.kadrokpss/venv/bin/python -I -m unittest discover -s yapay_zeka -p 'test_*.py'"""
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akademik  # noqa: E402
import okuyucu  # noqa: E402
from test_okuyucu import Fake, Usage, answer, listing  # noqa: E402

KOTLIN = Path(__file__).resolve().parents[3] / "app/src/main/java/app/kadro/analysis/AcademicAnalyzer.kt"


def row(rank="DR_OGR_UYESI", count=1, **kw) -> dict:
    r = {"no": "1", "rank": rank, "rank_text": "Dr. Öğr. Üyesi", "faculty": "Mühendislik Fakültesi", "department": "Makine Mühendisliği",
         "division": "Termodinamik", "count": count, "grade": "1", "conditions": "Makine Mühendisliği alanında doktora yapmış olmak.",
         "fields": ["Makine Mühendisliği"], "degree": "DOKTORA", "ales_types": [], "ales_min": 0, "language_min": 0,
         "foreign_language_post": False, "vocational": False, "age_limit": 0, "age_rule": ""}
    r.update(kw)
    return r


def reading(rows=None, **kw) -> dict:
    r = {"declared_total": 2, "apply_start": "2026-12-06", "apply_end": "2026-12-20", "apply_end_hour": "23.59", "pre_eval_date": "",
         "exam_date": "", "result_date": "", "apply_method": "Elektronik ortamda", "apply_where": "https://basvuru.atu.edu.tr",
         "general_conditions": ["657 sayılı Kanunun 48. maddesindeki şartları taşımak."], "application_rules": ["Yalnızca bir kadroya başvurulabilir."],
         "rows": rows if rows is not None else [row(), row("DOCENT", rank_text="Doçent", degree="DOCENTLIK")], "notes": ""}
    r.update(kw)
    return r


def ak_answer(lid, result=None, stop="end_turn"):
    a = answer(lid, stop, result=result if result is not None else reading())
    return a


def keys_of(schema) -> int:
    """Şemadaki birleşik (null alabilen) tür sayısı."""
    s = json.dumps(schema)
    return s.count('"anyOf"')


class Sema(unittest.TestCase):
    def test_no_field_is_nullable_and_every_object_is_strict(self):
        self.assertEqual(0, keys_of(akademik.SCHEMA))
        for obj in (akademik.SCHEMA, akademik.ROW):
            self.assertEqual(sorted(obj["properties"]), sorted(obj["required"]))
            self.assertFalse(obj["additionalProperties"])

    def test_ranks_are_the_phones_enum_names(self):
        if not KOTLIN.exists():
            self.skipTest("uygulama deposu yok")
        names = re.findall(r"^\s{4}([A-Z_]+)\(\"", KOTLIN.read_text(encoding="utf-8"), re.M)
        self.assertEqual(sorted(akademik.RANKS), sorted(names))

    def test_same_model_and_limit_and_no_effort_setting(self):
        a, n = akademik.request_params(b"%PDF", "ÜNİ", "16 ÖĞRETİM ÜYESİ ALACAK"), okuyucu.request_params(b"%PDF", "ÜNİ", "16 ÖĞRETİM ÜYESİ ALACAK")
        self.assertEqual((n["model"], n["max_tokens"]), (a["model"], a["max_tokens"]))
        self.assertNotIn("thinking", a)
        self.assertEqual(akademik.SCHEMA, a["output_config"]["format"]["schema"])
        self.assertIn("akademik kadro", a["messages"][0]["content"][-1]["text"])
        self.assertIn("kesildi", akademik.request_params(b"%PDF", "ÜNİ", "X", cut=1)["messages"][0]["content"][-1]["text"])


class Denetim(unittest.TestCase):
    def test_a_good_reading_passes_unchanged_apart_from_the_hour(self):
        clean, problems, fatal = akademik.check(reading(), "2 ÖĞRETİM ÜYESİ ALACAK")
        self.assertIsNone(fatal)
        self.assertEqual([], problems)
        self.assertEqual("23:59", clean["apply_end_hour"])
        self.assertEqual(["DR_OGR_UYESI", "DOCENT"], [r["rank"] for r in clean["rows"]])
        self.assertEqual(list(akademik.ROW["properties"]), list(clean["rows"][0]))

    def test_a_rank_outside_the_list_stops_the_reading(self):
        _, _, fatal = akademik.check(reading([row("REKTOR")]))
        self.assertIn("unvanı", fatal)
        self.assertEqual("şemaya uymayan yanıt", akademik.check({"rows": None})[2])
        self.assertEqual("satır da not da yok", akademik.check(reading([]))[2])
        self.assertIsNone(akademik.check(reading([], notes="İptal duyurusu, kadro yok."))[2])

    def test_totals_dates_and_scores_are_checked(self):
        clean, problems, fatal = akademik.check(reading([row(count=0), row(ales_min=300, language_min=45)], declared_total=16,
                                                        apply_end="20.12.2026", exam_date="2027-02-30"), "16 ÖĞRETİM ÜYESİ ALACAK")
        self.assertIsNone(fatal)
        self.assertEqual(1, clean["rows"][0]["count"])
        self.assertEqual((0, 45), (clean["rows"][1]["ales_min"], clean["rows"][1]["language_min"]))
        self.assertEqual(("", ""), (clean["apply_end"], clean["exam_date"]))
        text = " | ".join(problems)
        for part in ("kadro sayısı yok", "ales_min 300", "apply_end gün değil", "exam_date gün değil", "açıklanan toplam 16, satırların toplamı 2"):
            self.assertIn(part, text)
        # Toplam açıklanmamışsa başlıktaki sayıyla karşılaştırılır.
        self.assertIn("başlıktaki sayı 16, satırların toplamı 2", " | ".join(akademik.check(reading(declared_total=0), "16 ÖĞRETİM ÜYESİ ALACAK")[1]))

    def test_two_identical_rows_are_flagged(self):
        _, problems, _ = akademik.check(reading([row(), row()]))
        self.assertTrue(any("birebir aynı" in p for p in problems))


class Kayit(Fake):
    """Eski telefonlar: dosyanın biçimi ve ai/liste.json, ai/portal.json'daki "ai"."""

    def test_an_academic_only_file_is_not_listed_and_old_phones_see_okunmayacak(self):
        clean, problems, _ = akademik.check(reading())
        rec = akademik.record("ak1", {"institution": "ÜNİ", "title": "2 ÖĞRETİM ÜYESİ ALACAK", "range": "6 Aralık - 20 Aralık"},
                              clean, problems, "claude-sonnet-5-5", None, "2026-12-19T10:00:00Z")
        # Telefonun AiReading.File'ı: schema 1..2, result.academic true, positions boş (merge / alone ilk satırda döner).
        self.assertIn(rec["schema"], (1, 2))
        self.assertIs(True, rec["result"]["academic"])
        self.assertEqual([], rec["result"]["positions"])
        self.assertTrue(rec["akademik_yalniz"])
        okuyucu.write_atomic(okuyucu.RESULTS / "ak1.json", json.dumps(rec, ensure_ascii=False, indent=1))
        okuyucu.save_state(self.state)
        self.assertEqual({}, json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"])
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("ak1", "2 ÖĞRETİM ÜYESİ ALACAK"), self.state))
        # Normal okumaya da gitmez (dosya var, başlık akademik).
        okuyucu.submit(self.client, self.state, [listing("ak1", "2 ÖĞRETİM ÜYESİ ALACAK")], dry=False)
        self.assertEqual([], self.batches.sent)

    def test_a_normal_reading_keeps_its_result_and_read_at(self):
        old = {"schema": 2, "id": "n1", "institution": "BURSA TEKNİK ÜNİVERSİTESİ", "title": "3 ALACAK", "range": "", "read_at": "2026-12-07T21:06:25Z",
               "model": "claude-sonnet-5-5", "result": {"academic": True, "positions": [{"title": "X"}], "notes": "n"}, "reading": 3}
        okuyucu.write_atomic(okuyucu.RESULTS / "n1.json", json.dumps(old, ensure_ascii=False, indent=1))
        okuyucu.save_state(self.state)
        before = (okuyucu.OUT / "liste.json").read_bytes()
        clean, problems, _ = akademik.check(reading())
        rec = akademik.record("n1", {}, clean, problems, "m", old, "2026-12-19T10:00:00Z")
        self.assertEqual({k: v for k, v in rec.items() if k != "akademik"}, old)
        okuyucu.write_atomic(okuyucu.RESULTS / "n1.json", json.dumps(rec, ensure_ascii=False, indent=1))
        okuyucu.save_state(self.state)
        self.assertEqual(before, (okuyucu.OUT / "liste.json").read_bytes())
        self.assertEqual("okundu", okuyucu.ai_status(listing("n1", "3 ALACAK"), self.state))


class Messages:
    """client.messages: create (deneme isteği) + batches."""

    def __init__(self, batches, canary_ok=True):
        self.batches, self.calls, self.ok = batches, [], canary_ok

    def create(self, **p):
        self.calls.append(p)
        body = reading([row("ARASTIRMA_GOREVLISI")], declared_total=1) if self.ok else {"rows": None}
        return types.SimpleNamespace(stop_reason="end_turn", usage=Usage(1000, 500),
                                     content=[types.SimpleNamespace(type="text", text=json.dumps(body, ensure_ascii=False))])


class Kanca(Fake):
    def setUp(self):
        super().setUp()
        self.messages = Messages(self.batches)
        self.client = types.SimpleNamespace(messages=self.messages)
        self.ak = listing("ak1", "16 ÖĞRETİM ÜYESİ ALACAK", "ADANA ALPARSLAN TÜRKEŞ BİLİM VE TEKNOLOJİ ÜNİVERSİTESİ", "6 Aralık - 20 Aralık")
        self.memur = listing("m1")

    def run_once(self, on=True):
        with mock.patch.object(akademik, "AKADEMIK", on):
            okuyucu.submit(self.client, self.state, [self.ak, self.memur], dry=False)
            okuyucu.save_state(self.state)
            okuyucu.write_portal([self.ak, self.memur], self.state)

    def portal(self) -> dict:
        return {r["id"]: r for r in json.loads((okuyucu.OUT / "portal.json").read_text(encoding="utf-8"))["ilanlar"]}

    def test_off_nothing_academic_happens(self):
        self.run_once(on=False)
        self.assertEqual(1, len(self.batches.sent))
        self.assertEqual(["m1"], [r["custom_id"] for r in self.batches.sent[0]])
        self.assertEqual([], self.messages.calls)
        self.assertFalse((okuyucu.OUT / akademik.INDEX).exists())
        p = self.portal()
        self.assertEqual({"id", "institution", "title", "range", "ai"}, set(p["ak1"]))
        self.assertEqual("okunmayacak", p["ak1"]["ai"])
        self.assertNotIn("akademik_config", self.state)

    def test_on_the_academic_listing_goes_in_its_own_batch_and_old_phones_see_no_change(self):
        self.run_once()
        self.assertEqual(1, len(self.messages.calls))  # deneme isteği, akademik şemayla
        self.assertEqual(akademik.SCHEMA, self.messages.calls[0]["output_config"]["format"]["schema"])
        self.assertEqual(akademik.config_key(), self.state["akademik_config"])
        self.assertEqual(2, len(self.batches.sent))
        ak_batch = next(p for p in self.state["pending"] if p.get("kip") == "akademik")
        self.assertEqual(["ak1"], ak_batch["ids"])
        self.assertEqual(akademik.SYSTEM, self.batches.sent[0][0]["params"]["system"][0]["text"])
        p = self.portal()
        self.assertEqual(("okunmayacak", "okunuyor"), (p["ak1"]["ai"], p["ak1"]["akademik"]))
        self.assertNotIn("akademik", p["m1"])
        # Sonuçlar
        self.batches.answers[ak_batch["batch"]] = [ak_answer("ak1", reading(declared_total=16))]
        self.batches.answers[next(p["batch"] for p in self.state["pending"] if not p.get("kip"))] = [answer("m1")]
        okuyucu.collect(self.client, self.state)
        rec = json.loads((okuyucu.RESULTS / "ak1.json").read_text(encoding="utf-8"))
        self.assertTrue(rec["akademik_yalniz"])
        self.assertEqual(2, len(rec["akademik"]["rows"]))
        self.assertIn("açıklanan toplam 16, satırların toplamı 2", rec["akademik"]["uyarilar"])
        liste = json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"]
        self.assertEqual(["m1"], sorted(liste))
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.save_state(self.state)
            okuyucu.write_portal([self.ak, self.memur], self.state)
        self.assertEqual(["ak1"], sorted(json.loads((okuyucu.OUT / akademik.INDEX).read_text(encoding="utf-8"))["ilanlar"]))
        p = self.portal()
        self.assertEqual(("okunmayacak", "okundu"), (p["ak1"]["ai"], p["ak1"]["akademik"]))
        self.assertEqual("okundu", p["m1"]["ai"])
        # Okunmuş akademik ilan yeniden gönderilmez.
        n = len(self.batches.sent)
        self.run_once()
        self.assertEqual(n, len(self.batches.sent))
        self.assertGreater(self.state["spent"][okuyucu.month()], 0)

    def test_a_failed_canary_sends_nothing_academic(self):
        self.messages.ok = False
        self.run_once()
        self.assertEqual([["m1"]], [[r["custom_id"] for r in b] for b in self.batches.sent])
        self.assertNotIn("akademik_config", self.state)

    def test_bad_answers_use_up_the_academic_tries_only(self):
        self.state["akademik_config"] = akademik.config_key()
        for i in range(akademik.MAX_ATTEMPTS):
            with mock.patch.object(akademik, "AKADEMIK", True):
                okuyucu.submit(self.client, self.state, [self.ak], dry=False)
            b = self.state["pending"][-1]
            self.batches.answers[b["batch"]] = [ak_answer("ak1", reading([row("REKTOR")]))]
            okuyucu.collect(self.client, self.state)
            self.assertEqual(i + 1, self.state["listings"]["ak1"]["ak_deneme"])
        n = len(self.batches.sent)
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.submit(self.client, self.state, [self.ak], dry=False)
            self.assertEqual("okunmayacak", akademik.status(self.ak, self.state))
        self.assertEqual(n, len(self.batches.sent))
        self.assertNotIn("ak1", self.state["attempts"])
        self.assertFalse((okuyucu.RESULTS / "ak1.json").exists())

    def test_a_cut_answer_is_asked_once_more_shorter(self):
        self.state["akademik_config"] = akademik.config_key()
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.submit(self.client, self.state, [self.ak], dry=False)
        self.batches.answers[self.state["pending"][-1]["batch"]] = [ak_answer("ak1", stop="max_tokens")]
        okuyucu.collect(self.client, self.state)
        self.assertEqual(1, self.state["listings"]["ak1"]["ak_kesildi"])
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.submit(self.client, self.state, [self.ak], dry=False)
        self.assertIn("kesildi", self.batches.sent[-1][0]["params"]["messages"][0]["content"][-1]["text"])

    def test_limits_month_and_run(self):
        self.state["akademik_config"] = akademik.config_key()
        self.state["spent"][okuyucu.month()] = okuyucu.MONTHLY_LIMIT_USD
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.submit(self.client, self.state, [self.ak], dry=False)
        self.assertEqual([], self.batches.sent)
        self.state["spent"] = {}
        many = [listing(f"a{i}", f"{i} ÖĞRETİM ELEMANI ALACAK") for i in range(40)]
        with mock.patch.object(akademik, "AKADEMIK", True), mock.patch.object(okuyucu, "MAX_PER_RUN", 5):
            okuyucu.submit(self.client, self.state, many + [listing(f"m{i}") for i in range(3)], dry=False)
        self.assertEqual([2, 3], sorted(len(b) for b in self.batches.sent))  # 3 normal + kalan 2 akademik
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.submit(self.client, self.state, many, dry=False)
        self.assertEqual(akademik.MAX_PER_RUN, len(self.batches.sent[-1]))

    def test_protected_and_round_readings_are_left_alone(self):
        for k in ("korunsun", "osym_round"):
            okuyucu.write_atomic(okuyucu.RESULTS / "ak1.json", json.dumps({"schema": 2, "id": "ak1", "read_at": "x", k: True,
                                                                         "result": {"academic": True, "positions": []}}))
            with mock.patch.object(akademik, "AKADEMIK", True):
                self.assertFalse(akademik.due(self.ak, okuyucu.stored("ak1"), self.state))

    def test_a_normal_reading_that_says_academic_is_read_again_in_the_academic_mode(self):
        l = listing("bt1", "3 ALACAK", "BURSA TEKNİK ÜNİVERSİTESİ")
        okuyucu.write_atomic(okuyucu.RESULTS / "bt1.json", json.dumps({"schema": 2, "id": "bt1", "read_at": "2026-12-07T21:06:25Z", "reading": 3,
                                                                     "result": {"academic": True, "positions": []}}))
        self.state["akademik_config"] = akademik.config_key()
        with mock.patch.object(akademik, "AKADEMIK", True):
            okuyucu.submit(self.client, self.state, [l], dry=False)
        self.assertEqual(["bt1"], [r["custom_id"] for r in self.batches.sent[-1]])
        self.batches.answers[self.state["pending"][-1]["batch"]] = [ak_answer("bt1")]
        okuyucu.collect(self.client, self.state)
        rec = okuyucu.stored("bt1")
        self.assertEqual("2026-12-07T21:06:25Z", rec["read_at"])
        self.assertNotIn("akademik_yalniz", rec)
        self.assertEqual(akademik.TALIMAT, rec["akademik"]["talimat"])

    def test_dry_run_only_names_the_candidates(self):
        with mock.patch.object(akademik, "AKADEMIK", True), mock.patch("builtins.print") as out:
            okuyucu.submit(None, self.state, [self.ak, self.memur], dry=True)
        printed = " ".join(str(c.args[0]) for c in out.call_args_list)
        self.assertIn("akademik aday: ak1", printed)
        self.assertEqual([], self.batches.sent)


if __name__ == "__main__":
    unittest.main()
