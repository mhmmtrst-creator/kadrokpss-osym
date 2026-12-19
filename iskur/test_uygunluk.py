# -*- coding: utf-8 -*-
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oku  # noqa: E402
import uygunluk as u  # noqa: E402

TODAY = dt.date(2026, 12, 19)


def job(i, il="SİNOP", scope="İl Geneli Başvuru", **kw):
    j = oku.new_job(id=str(i), occupation="Temizlik Görevlisi", employer=f"{il} İL SAĞLIK MÜDÜRLÜĞÜ", scope=scope, il=il, ilce="MERKEZ",
                    deadline="2026-12-30", minEducation="İlköğretim", maxEducation="Ortaöğretim (Lise ve Dengi)", method="LOTTERY",
                    specialTerms="1) 18 yaşını tamamlamış, 40 yaşından gün almamış olmak.", detailLoaded=True, detailKey="k")
    j.update(kw)
    return j


def raw(j):
    return {"schema": 2, "id": "x", "institution": u.INSTITUTION, "title": j["occupation"], "range": "", "read_at": "2026-12-19T10:00:00Z",
            "model": "m", "reading": 3,
            "result": {"declared_total": None, "academic": False, "kpss_year": None, "apply_start": None, "apply_end": None,
                       "general_conditions": [], "notes": "",
                       "positions": [{"code": None, "title": j["occupation"], "place": None, "count": None, "places": [],
                                      "education": ["ORTAOGRETIM"], "kpss_types": [], "department_kpss": [], "min_score": None,
                                      "departments": [], "any_department": True, "gender": None, "age_years": 40,
                                      "age_rule": "gun_almamis", "license_classes": [],
                                      "other_conditions": ["18 yaşını tamamlamış, 40 yaşından gün almamış olmak."]}]}}


class Reads:
    def __init__(self):
        self.n = 0

    def __call__(self, j):
        self.n += 1
        return raw(j)


class Text(unittest.TestCase):
    def test_the_text_has_no_employer_province_or_date(self):
        d = u.document(job(1))
        for word in ("SİNOP", "MÜDÜRLÜĞÜ", "MERKEZ", "2026"):
            self.assertNotIn(word, d)
        self.assertEqual(u.key(u.document(job(1))), u.key(u.document(job(2, il="ANKARA"))))
        self.assertNotEqual(u.key(d), u.key(u.document(job(3, maxEducation="Lisans"))))

    def test_turkish_names(self):
        self.assertEqual([u.tr_title(s) for s in ("KIRKLARELİ", "İSTANBUL", "AĞRI", "ŞANLIURFA")],
                         ["Kırklareli", "İstanbul", "Ağrı", "Şanlıurfa"])

    def test_residence_comes_from_the_scope(self):
        self.assertEqual(u.residence(job(1))[1][0]["iller"], ["Sinop"])
        self.assertEqual(u.residence(job(1))[1][0]["ilce"], "")
        self.assertEqual(u.residence(job(1, scope="İlçe Geneli Başvuru"))[1][0]["ilce"], "Merkez")
        self.assertEqual(u.residence(job(1, scope="Ülke Geneli Başvuru")), (None, None))

    def test_the_upper_limit_becomes_a_sentence_once(self):
        r = u.with_limit(raw(job(1)), job(1))
        first = r["result"]["positions"][0]["other_conditions"][0]
        self.assertIn("daha üst öğrenim mezunları başvuramaz", first)
        self.assertEqual(len(u.with_limit(r, job(1))["result"]["positions"][0]["other_conditions"]), 2)
        self.assertEqual(len(u.with_limit(raw(job(1)), job(1, maxEducation=None))["result"]["positions"][0]["other_conditions"]), 1)


class Apply(unittest.TestCase):
    def run_once(self, jobs, store, reader, gate=lambda recs, today: {}, **kw):
        doc = {"v": 1, "jobs": jobs}
        got = u.apply(doc, kw.pop("prev", None), full=False, today=TODAY, reader=reader, gate=gate, store=Path(store), log=lambda *_: None, **kw)
        return doc, got

    def test_jobs_with_the_same_terms_share_one_reading(self):
        with tempfile.TemporaryDirectory() as t:
            r = Reads()
            doc, got = self.run_once([job(1), job(2, il="ANKARA"), job(3, il="AĞRI", detailLoaded=False)], t, r)
            self.assertEqual((r.n, got["okunan"]), (1, 1))
            a, b, c = doc["jobs"]
            self.assertEqual(a["reading"], b["reading"])
            self.assertIsNone(c["reading"])                       # sayfası okunmamış ilan okumasız kalır
            self.assertEqual(c["kod"][0]["iller"], ["Ağrı"])      # ama ikamet kodu yazılır
            self.assertEqual(list(doc["readings"]), [a["reading"]])
            p = doc["readings"][a["reading"]]["result"]["positions"]
            self.assertEqual(len(p), 1)
            self.assertIn("daha üst öğrenim", p[0]["other_conditions"][0])
            r2 = Reads()
            doc2, got2 = self.run_once([job(1)], t, r2)            # ikinci çalıştırma: saklanan okuma, yeni harcama yok
            self.assertEqual((r2.n, got2["okunan"], doc2["jobs"][0]["reading"]), (0, 0, a["reading"]))

    def test_a_run_reads_only_so_many(self):
        with tempfile.TemporaryDirectory() as t:
            r = Reads()
            jobs = [job(i, specialTerms=f"şart {i}") for i in range(u.MAX_READS + 5)]
            doc, got = self.run_once(jobs, t, r)
            self.assertEqual((r.n, got["okunan"], got["bekleyen"]), (u.MAX_READS, u.MAX_READS, 5))

    def test_what_the_gate_sees_becomes_a_check_code(self):
        with tempfile.TemporaryDirectory() as t:
            gate = lambda recs, today: {recs[0]["id"]: [{"tur": "belge", "sartlar": ["Kule vinç operatör belgesi olmak."]}]}  # noqa: E731
            doc, _ = self.run_once([job(1)], t, Reads(), gate=gate)
            kod = doc["readings"][doc["jobs"][0]["reading"]]["result"]["positions"][0]["kod"]
            self.assertIn({"tur": "kontrol", "metin": "Kule vinç operatör belgesi olmak."}, kod)

    def test_a_reading_with_two_rows_is_not_used(self):
        with tempfile.TemporaryDirectory() as t:
            def two(j):
                r = raw(j)
                r["result"]["positions"] *= 2
                return r
            doc, _ = self.run_once([job(1)], t, two)
            self.assertIsNone(doc["jobs"][0]["reading"])
            self.assertEqual(doc["readings"], {})

    def test_a_failed_read_stops_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            def bad(j):
                raise RuntimeError("ağ")
            doc, got = self.run_once([job(1)], t, bad)
            self.assertIsNone(doc["jobs"][0]["reading"])
            self.assertEqual(got["bekleyen"], 1)

    def test_the_kind_is_kept_between_full_reads(self):
        with tempfile.TemporaryDirectory() as t:
            doc, _ = self.run_once([job(1)], t, Reads(), prev={"jobs": [dict(job(1), kind="DISABLED")]})
            self.assertEqual(doc["jobs"][0]["kind"], "DISABLED")


class Off(unittest.TestCase):
    def test_switched_off_the_list_is_written_as_before(self):
        self.assertFalse(u.UYGUNLUK)
        j = job(1, kind="GENERAL", reading="abc", kodlu=["ikamet"], kod=[{"tur": "ikamet"}])
        doc = {"v": 1, "jobs": [j], "readings": {"abc": {}}}
        u.strip(doc)
        self.assertNotIn("readings", doc)
        self.assertEqual(set(oku.out_job(j)) & set(u.EXTRA), set())
        self.assertEqual(json.loads(oku.dumps_list(doc))["jobs"][0].get("kind"), None)


if __name__ == "__main__":
    unittest.main()
