# -*- coding: utf-8 -*-
"""Kapı (kapi.py, 2026-12-19): okumadaki şartları telefonun görüp görmediğinin denenmesi. Claude'a ve portala gitmez; sahte
motorla çalışır (son sınıf gerçek denetim.jar ve javac varsa onları da dener):
~/.kadrokpss/venv/bin/python -m unittest yapay_zeka/test_kapi.py"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import denetim  # noqa: E402
import kapi  # noqa: E402
import sozluk  # noqa: E402
from test_denetim import Rig, post, reading  # noqa: E402

TODAY = dt.date(2026, 12, 19)
W = sozluk.BELGE_GERI
CERT = "Belge: Yüksekte çalışma eğitimi sertifikası"


def phone(motor=60, calls=None):
    """Sahte telefon: cümlesinde "GÖRÜR" geçen şartı eksik sayar, "BİLGİ" geçeni yalnızca bilgi satırına yazar, "PUAN SOR"
    geçen kadroda KPSS'siz adaydan puan ister."""
    def run(files, people, today):
        if calls is not None:
            calls.append([Path(f).name for f in files])
        out = {}
        for f in files:
            r = json.loads(Path(f).read_text(encoding="utf-8"))["result"]
            p = r["positions"][0]
            text = " ".join(p.get("other_conditions") or []) + " " + " ".join(r.get("general_conditions") or [])
            who = {}
            for name, kinds, _, _ in people:
                conds = [{"key": "EDUCATION", "check": "OK", "summary": "Tam Uygun", "penalty": 0}]
                if "GÖRÜR" in text:
                    conds.append({"key": "CERTIFICATE", "check": "WARN", "summary": "Eksik Belge", "penalty": 20})
                if "BİLGİ" in text:
                    conds.append({"key": "SPECIAL", "check": "INFO", "summary": "Başvuru sürecinde aranacak şartlar: " + text.strip(), "penalty": 0})
                if "PUAN SOR" in text and kinds and "kpss-siz" in kinds:
                    conds.append({"key": "KPSS", "check": "FAIL", "summary": "UYGUN DEĞİL!", "penalty": 0})
                bad = [c for c in conds if c["check"] in ("WARN", "FAIL")]
                who[name] = {"tier": "PARTIAL" if bad else "FULL", "percent": 80 if bad else 100, "conds": conds}
            out[Path(f).name] = {"file": str(f), "motor": motor, "adaylar": who}
        return out
    return run


def flags(rec, **kw):
    return kapi.judge([rec], TODAY, engine=phone(**kw)).get(rec["id"], [])


class Sentences(unittest.TestCase):
    def test_a_certificate_is_a_requirement_and_paperwork_is_not(self):
        self.assertTrue(kapi.is_certificate(CERT, W))
        self.assertTrue(kapi.is_certificate("ISTQB yazılım test uzmanı sertifikasına sahip olmak.", W))
        self.assertTrue(kapi.is_certificate(W, W))  # kalıbın eklediği "belge istiyor" cümlesi de denenir
        for s in ("Belge: Sağlık kurulu raporu", "Belge: Diploma fotokopisi", "Tercihen proje yönetimi sertifikasına sahip olmak.",
                  "Belge: SGK hizmet dökümü",
                  # Öğrenim cümlesi; belge sözü yalnızca parantez içinde (Sağlık Bakanlığı temizlik görevlisi, 2026-12-21).
                  "Öğrenim: En az 5 yıllık ilkokul mezunu olmak (Yetişkinler II. Kademe Eğitimi Başarı Belgesine sahip olanlar dahil)."):
            self.assertFalse(kapi.is_certificate(s, W), s)
        # Parantez dışında da belge isteyen mezuniyet cümlesi belgedir.
        self.assertTrue(kapi.is_certificate("Bilgisayar programcılığı mezunu olmak ve ECDL sertifikasına sahip olmak.", W))

    def test_residence(self):
        self.assertTrue(kapi.is_residence("Artvin ilinde ikamet etmek."))
        self.assertTrue(kapi.is_residence("Kütahya ili Emet ilçesinde ikamet ediyor olmak."))
        self.assertFalse(kapi.is_residence("İkamet şartı aranmaz."))
        self.assertFalse(kapi.is_residence("Adres kayıt sisteminde ikamet bilgisi görünen adaylar dikkate alınır."))

    def test_experience(self):
        self.assertTrue(kapi.is_experience("Alanında en az 3 yıl deneyim sahibi olmak."))
        self.assertTrue(kapi.is_experience("En az iki yıl büyük ölçekli bilgi işlem merkezinde çalışmış olmak."))
        self.assertFalse(kapi.is_experience("Deneyim şartı yoktur"))
        self.assertFalse(kapi.is_experience("Halen sözleşmeli er olanlar için başvuru tarihi itibarıyla en az üç yıl görev yapmış olmak."))
        self.assertFalse(kapi.is_experience("En az 2 yıl deneyim tercih sebebidir."))

    def test_driving_licence(self):
        self.assertTrue(kapi.is_driving("En az (B) sınıfı sürücü belgesine sahip olmak."))
        self.assertFalse(kapi.is_driving("Genel ve özel şartların (eğitim, sertifika, ehliyet vb.) ilan tarihi itibarıyla sağlanıyor olması gerekir."))
        self.assertFalse(kapi.is_driving("B sınıfı sürücü belgesi tercih sebebidir."))
        self.assertFalse(kapi.is_driving("Medeni hakları kullanma ehliyetine sahip olmak."))
        self.assertTrue(kapi.is_driving("Medeni hakları kullanma ehliyetine ve B sınıfı sürücü belgesine sahip olmak."))

    def test_language_score(self):
        self.assertTrue(kapi.is_language("İngilizce YDS/E-YDS sınavından en az 60 puan almış olmak."))
        self.assertFalse(kapi.is_language("Yabancı dil puanı için son beş yıl içinde YDS'den alınan puan esas alınır (puanı olmayanın puanı 0 sayılır)."))

    def test_height(self):
        self.assertTrue(kapi.is_height("Boy en az 1,67 metre olmak (aç karnına ölçülür)."))
        self.assertTrue(kapi.is_height("Boy ve kilo, Ek-2 standartları içinde olmalıdır: 164 cm: 51-72 kg; 165 cm: 52-72 kg"))
        self.assertFalse(kapi.is_height("Boy ve kilo ölçümü sağlık kurulunca yapılır."))

    def test_fields_count_and_are_emptied(self):
        p = post(experience={"min_days": 720}, license_classes=["B"], other_conditions=["Türk vatandaşı olmak."])
        self.assertEqual(len(kapi.found("deneyim", p, [], W)), 1)
        self.assertEqual(len(kapi.found("ehliyet", p, [], W)), 1)
        q, g = kapi.strip({"deneyim", "ehliyet"}, p, [], W)
        self.assertIsNone(q["experience"])
        self.assertEqual(q["license_classes"], [])
        self.assertEqual(q["other_conditions"], ["Türk vatandaşı olmak."])
        self.assertEqual(p["license_classes"], ["B"])  # asıl kadro değişmez

    def test_kpss_free_is_only_tried_on_a_post_without_a_score_type(self):
        self.assertEqual(kapi.found("kpss-siz", post(other_conditions=["KPSS şartı aranmaz."]), [], W), [])
        self.assertEqual(len(kapi.found("kpss-siz", post(kpss_types=[], min_score=None, other_conditions=["KPSS şartı aranmaz."]), [], W)), 1)

    def test_general_conditions_count(self):
        self.assertEqual(kapi.found("ikamet", post(), ["Artvin ilinde ikamet etmek."], W), ["Artvin ilinde ikamet etmek."])


class Decision(unittest.TestCase):
    def test_a_requirement_the_phone_does_not_see_is_flagged(self):
        f = flags(reading("a1", [post("TEKNİSYEN", other_conditions=[CERT])]))
        self.assertEqual([(x["satir"], x["tur"], x["nasil"], x["karar"]) for x in f], [(0, "belge", "gormuyor", "FULL")])
        self.assertIn("Yüksekte çalışma", f[0]["sartlar"][0])

    def test_a_requirement_the_phone_sees_is_not(self):
        self.assertEqual(flags(reading("a1", [post(other_conditions=["Belge: GÖRÜR eğitimi sertifikası"])])), [])

    def test_only_an_information_line_is_flagged_as_such(self):
        f = flags(reading("a1", [post(other_conditions=["Belge: BİLGİ eğitimi sertifikası"])]))
        self.assertEqual([(x["tur"], x["nasil"]) for x in f], [("belge", "yalniz-bilgi")])

    def test_each_kind_is_tried_alone(self):
        # Görülen sertifika, görülmeyen ikameti gizlemez: her tür yalnızca kendi şartını taşıyan kadroyla denenir.
        f = flags(reading("a1", [post(other_conditions=["Belge: GÖRÜR eğitimi sertifikası", "Artvin ilinde ikamet etmek."])]))
        self.assertEqual([(x["tur"], x["nasil"]) for x in f], [("ikamet", "gormuyor")])

    def test_general_condition_is_tried_on_every_post(self):
        rec = reading("a1", [post("A"), post("B")], result={"general_conditions": ["Artvin ilinde ikamet etmek."]})
        self.assertEqual([(x["satir"], x["tur"]) for x in flags(rec)], [(0, "ikamet"), (1, "ikamet")])

    def test_a_general_condition_naming_another_post_is_not_tried_on_this_one(self):
        rec = reading("a1", [post("TEMİZLİK GÖREVLİSİ"), post("ŞOFÖR")],
                      result={"general_conditions": ["Temizlik görevlisi kadrosu için Artvin ilinde ikamet etmek."]})
        self.assertEqual([(x["satir"], x["tur"]) for x in flags(rec)], [(0, "ikamet")])

    def test_kpss_free_post_must_not_be_asked_for_a_score(self):
        free = dict(kpss_types=[], min_score=None)
        self.assertEqual(flags(reading("a1", [post(other_conditions=["KPSS şartı aranmaz."], **free)])), [])
        f = flags(reading("a1", [post(other_conditions=["KPSS şartı aranmaz. PUAN SOR"], **free)]))
        self.assertEqual([(x["tur"], x["nasil"]) for x in f], [("kpss-siz", "puan-istiyor")])

    def test_higher_education_ban_waits_for_the_engine_that_knows_it(self):
        rec = reading("a1", [post(education=["ORTAOGRETIM"], kpss_types=["P94"], other_conditions=["Üst öğrenim mezunu olmamak."])])
        self.assertEqual(flags(rec, motor=60), [])
        self.assertEqual([(x["tur"], x["nasil"]) for x in flags(rec, motor=61)], [("ust-ogrenim", "gormuyor")])
        # Lisans kadrosunda üstü olan aday yoktur: denenmez.
        self.assertEqual(flags(reading("a1", [post(other_conditions=["Üst öğrenim mezunu olmamak."])]), motor=61), [])

    def test_nothing_to_try_does_not_start_the_engine(self):
        calls = []
        rec = reading("a1", [post(other_conditions=["Türk vatandaşı olmak.", "Sağlık durumu görevini yapmaya engel olmamak."])])
        self.assertEqual(kapi.judge([rec], TODAY, engine=phone(calls=calls)), {})
        self.assertEqual(calls, [])

    def test_academic_and_empty_readings_are_skipped(self):
        calls = []
        recs = [reading("a1", [post(other_conditions=[CERT])], result={"academic": True}), reading("a2", [])]
        self.assertEqual(kapi.judge(recs, TODAY, engine=phone(calls=calls)), {})
        self.assertEqual(calls, [])

    def test_no_engine_means_no_verdict(self):
        self.assertIsNone(kapi.judge([reading("a1", [post(other_conditions=[CERT])])], TODAY, engine=lambda files, people, today: None))

    def test_switch(self):
        with mock.patch.object(kapi, "KAPI", False):
            self.assertEqual(kapi.judge([reading("a1", [post(other_conditions=[CERT])])], TODAY, engine=phone()), {})

    def test_the_reading_is_not_changed(self):
        rec = reading("a1", [post(other_conditions=[CERT], departments=["Hukuk"], any_department=False)])
        before = json.dumps(rec, ensure_ascii=False, sort_keys=True)
        flags(rec)
        self.assertEqual(json.dumps(rec, ensure_ascii=False, sort_keys=True), before)

    def test_single_post_reading(self):
        rec = reading("a1", [post("A", departments=["Hukuk"], any_department=False), post("B")])
        one = kapi.single(rec, rec["result"]["positions"][0], ["x"], TODAY)["result"]
        self.assertEqual([p["title"] for p in one["positions"]], ["A"])
        self.assertTrue(one["positions"][0]["any_department"])
        self.assertEqual(one["positions"][0]["departments"], [])
        self.assertEqual((one["apply_start"], one["apply_end"]), ("2026-12-16", "2026-12-29"))
        self.assertEqual(len(rec["result"]["positions"]), 2)

    def test_the_candidate_lives_where_the_listing_does_not_ask(self):
        seen = {}

        def engine(files, people, today):
            seen["city"] = people[0][3]["homeCity"]
            return phone()(files, people, today)
        kapi.judge([reading("a1", [post(other_conditions=["Bartın ilinde ikamet etmek."])])], TODAY, engine=engine)
        self.assertEqual(seen["city"], "Kilis")

    def test_candidates(self):
        people = kapi.candidates(TODAY, "Bartın")
        bare = [p for n, kinds, _, p in people if kinds is None]
        self.assertEqual(len(bare), 6)
        for p in bare:
            self.assertTrue(p["licenseNone"] and p["neverWorked"])
            self.assertNotIn("heightCm", p)
            self.assertNotIn("certs", p)
        self.assertEqual(len(kapi.relevant("kpss-siz", post(), people)), 3)
        self.assertEqual(len(kapi.relevant("boy", post(), people)), 6)
        self.assertEqual(kapi.relevant("ust-ogrenim", post(education=["ONLISANS"]), people), ["yalın LISANS ERKEK", "yalın LISANS KADIN"])

    def test_texts(self):
        f = flags(reading("a1", [post(f"K{i}", other_conditions=[CERT]) for i in range(10)]))
        t = kapi.texts(f)
        self.assertEqual(len(t), 9)
        self.assertIn("\"K0\" kadrosunda sertifika / yetki belgesi şartı var, telefon bu şartı görmüyor", t[0])
        self.assertEqual(t[-1], "… ve aynı durumda 2 kadro daha.")


class WithCodes(unittest.TestCase):
    """Kod dili (kod.py) ile: kodu anlayan sahte telefon, "kod" alanındaki şartı görür."""

    @staticmethod
    def coder(result, full=None, i=0):
        for p in result["positions"]:
            if any("ikamet" in c for c in p.get("other_conditions") or []):
                p["kodlu"], p["kod"] = ["ikamet"], [{"tur": "ikamet", "iller": ["Artvin"], "metin": "GÖRÜR"}]

    @staticmethod
    def coding_phone(files, people, today):
        """Kodun "metin"ini de okuyan sahte telefon; "DÜŞÜR" yazan kod, kadronun kendi "GÖRÜR" şartını siler."""
        for f in files:
            rec = json.loads(Path(f).read_text(encoding="utf-8"))
            p = rec["result"]["positions"][0]
            words = [e.get("metin", "") for e in p.get("kod") or []]
            if "DÜŞÜR" in words:
                p["other_conditions"] = [c for c in p["other_conditions"] if "GÖRÜR" not in c]
            p["other_conditions"] = p["other_conditions"] + [w for w in words if w != "DÜŞÜR"]
            Path(f).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return phone()(files, people, today)

    def test_a_coded_requirement_is_seen(self):
        rec = reading("a1", [post(other_conditions=["Artvin ilinde ikamet etmek."])])
        self.assertEqual([x["tur"] for x in kapi.judge([rec], TODAY, engine=self.coding_phone).get("a1", [])], ["ikamet"])
        self.assertEqual(kapi.judge([rec], TODAY, engine=self.coding_phone, coder=self.coder), {})

    def test_a_dropped_requirement_loses_its_code_too(self):
        # İŞKUR okuması kapıya kodlarıyla gelir (iskur/uygunluk.finish): çıkarılan şartın kodu kalırsa yalın kadro da şartı taşır,
        # kapı "görmüyor" sanıp "kontrol" kodu ekletiyordu (2026-12-21, en çok ön lisans isteyen üç ilan).
        ban = "En fazla ön lisans mezunu olmak; daha üst öğrenim mezunları başvuramaz."
        codes = [{"tur": "ust_ogrenim_yok", "metin": ban}, {"tur": "belge", "kimlik": ["ehliyet"], "metin": "B sınıfı"},
                 {"tur": "belge", "kimlik": [], "metin": "Belge"}, {"tur": "kontrol", "metin": "x"}]
        p = post(education=["ONLISANS"], other_conditions=[ban], kod=codes, kodlu=["ust_ogrenim_yok", "belge"])
        left = lambda kinds: [(c["tur"], c.get("kimlik")) for c in kapi.strip(kinds, p, [], W)[0]["kod"]]  # noqa: E731
        self.assertEqual(left({"ust-ogrenim"}), [("belge", ["ehliyet"]), ("belge", []), ("kontrol", None)])
        self.assertEqual(left({"ehliyet"}), [("ust_ogrenim_yok", None), ("belge", []), ("kontrol", None)])
        self.assertEqual(left({"belge"}), [("ust_ogrenim_yok", None), ("belge", ["ehliyet"]), ("kontrol", None)])
        self.assertEqual(len(p["kod"]), 4)  # asıl kadro değişmez

    def test_codes_must_not_make_a_verdict_better(self):
        def drops(result, full=None, i=0):
            for p in result["positions"]:
                if p["title"] == "TEKNİSYEN":
                    p["kodlu"], p["kod"] = ["belge"], [{"tur": "kontrol", "metin": "DÜŞÜR"}]
        rec = reading("a1", [post("TEKNİSYEN", other_conditions=["Belge: GÖRÜR eğitimi sertifikası"]), post("MEMUR")])
        out = kapi.looser([rec], drops, TODAY, engine=self.coding_phone)
        self.assertEqual([(x["satir"], x["kodsuz"], x["kodlu"]) for x in out], [(0, "PARTIAL", "FULL")])
        self.assertEqual(kapi.looser([rec], self.coder, TODAY, engine=self.coding_phone), [])  # kod yazılmayan kadro sorulmaz
        self.assertIsNone(kapi.looser([rec], drops, TODAY, engine=lambda files, people, today: None))


class InTheAudit(Rig):
    """Denetim turunda kapı: uyarıdır, düzeltme çağrısı açmaz, ilan çözülemeyenler listesine girer."""

    def gate(self, todo, today):
        return {rec["id"]: [denetim.flag("kapi", denetim.WARNING, "\"MEMUR\" kadrosunda ikamet şartı var, telefon bu şartı görmüyor")]
                for _, rec in todo if rec["id"] == "a1"}

    def test_a_gate_flag_goes_to_the_report_without_a_correction_call(self):
        self.put(reading("a1"))
        self.put(reading("a2"))
        s = self.run_audit(gate=self.gate)
        self.assertEqual((s["flagged"], s["calls"], s["unresolved_new"]), (0, 0, ["a1"]))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.state()["audited"]["a1"]["sonuc"], denetim.WARNED)
        self.assertEqual(self.state()["audited"]["a2"]["sonuc"], denetim.CLEAN)
        rep = self.report()
        self.assertEqual([x["id"] for x in rep], ["a1"])
        self.assertIn("kapı:", rep[0]["why"])
        self.assertIn("telefon bu şartı görmüyor", rep[0]["flags"][0])

    def test_the_next_good_reading_leaves_the_report(self):
        self.put(reading("a1"))
        self.run_audit(gate=self.gate)
        self.put(reading("a1", read_at="2026-12-01T09:00:00Z"))
        self.run_audit(gate=lambda todo, today: {})
        self.assertEqual(self.report(), [])

    def test_a_fake_engine_run_does_not_start_the_real_gate(self):
        self.put(reading("a1", [post(other_conditions=[CERT])]))
        with mock.patch.object(kapi, "judge", side_effect=AssertionError("kapı çağrılmamalıydı")):
            s = self.run_audit()
        self.assertEqual(s["unresolved_new"], [])

    def test_a_broken_gate_does_not_stop_the_audit(self):
        with mock.patch.object(kapi, "judge", side_effect=RuntimeError("bozuk")):
            self.assertEqual(denetim.gate_flags([(None, reading("a1"))], TODAY), {})
        with mock.patch.object(kapi, "judge", return_value=None):
            self.assertEqual(denetim.gate_flags([(None, reading("a1"))], TODAY), {})


JAR = kapi.jar_path()


def engine_version(jar) -> int:
    """denetim.jar'ın motor sürümü (RequirementExtractor.VERSION); okunamazsa -1."""
    import re
    import subprocess
    javap = shutil.which("javap") or "/usr/bin/javap"
    try:
        out = subprocess.run([javap, "-cp", str(jar), "-constants", "app.kadro.analysis.RequirementExtractor"], capture_output=True, timeout=60).stdout.decode()
    except (OSError, subprocess.TimeoutExpired):
        return -1
    m = re.search(r"VERSION = (\d+)", out)
    return int(m.group(1)) if m else -1


MOTOR = engine_version(JAR) if JAR else -1


@unittest.skipUnless(JAR and (shutil.which("javac") or Path("/usr/bin/javac").exists()), "denetim.jar ya da javac yok")
class RealEngine(unittest.TestCase):
    """Gerçek motorla (mağazadaki sürümün denetim.jar'ı): 2026-12-19 gecesi elle bulunan kaçakları kapı kendisi bulur."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.old = os.environ.get("KADRO_KAPI_SINIF")
        os.environ["KADRO_KAPI_SINIF"] = cls.dir.name

    @classmethod
    def tearDownClass(cls):
        if cls.old is None:
            os.environ.pop("KADRO_KAPI_SINIF", None)
        else:
            os.environ["KADRO_KAPI_SINIF"] = cls.old
        cls.dir.cleanup()

    def kinds(self, rec):
        got = kapi.judge([rec], TODAY)
        self.assertIsNotNone(got)
        return [(x["tur"], x["nasil"]) for x in got.get(rec["id"], [])]

    def lise(self, *conditions, **kw):
        return reading("a1", [post("İŞÇİ", **dict({"education": ["ORTAOGRETIM"], "kpss_types": ["P94"], "other_conditions": list(conditions)}, **kw))])

    def test_an_unknown_certificate_name_is_caught_and_the_fallback_sentence_cures_it(self):
        self.assertEqual(self.kinds(self.lise(CERT)), [("belge", "gormuyor")])
        self.assertEqual(self.kinds(self.lise(CERT, W)), [])

    def test_residence_wording(self):
        self.assertEqual(self.kinds(self.lise("Artvin ilinde ikamet etmek.")), [("ikamet", "gormuyor")])
        self.assertEqual(self.kinds(self.lise("Artvin ilinde ikamet ediyor olmak.")), [])

    def test_fields_the_phone_reads(self):
        self.assertEqual(self.kinds(self.lise(license_classes=["B"], experience={"min_days": 720, "jobs": ["diger"], "job_text": "güvenlik"})), [])

    def test_height(self):
        self.assertEqual(self.kinds(self.lise("Boy en az 1,67 metre olmak.")), [])
        table = "Boy ve kilo, Ek-2 standartları içinde olmalıdır: 164 cm: 51-72 kg; 165 cm: 52-72 kg; 166 cm: 52-72 kg"
        # Motor 64 (Android 1.4.9, iPhone 1.1.6) boy-kilo tablosunu kendisi okuyor; mağazadaki eski motor (60) görmüyordu
        # (2026-12-20, iki jar'la ölçüldü). Kalıp çevirisinin (kalip.py 6. kural) yazdığı cümleyi ikisi de görür.
        self.assertEqual(self.kinds(self.lise(table)), [] if MOTOR >= 64 else [("boy", "gormuyor")])
        self.assertEqual(self.kinds(self.lise(kapi.kalip.height_table(table))), [])

    def test_paperwork_is_left_alone(self):
        self.assertEqual(self.kinds(self.lise("Belge: Sağlık kurulu raporu", "Belge: Adli sicil kaydı", "Türk vatandaşı olmak.")), [])


if __name__ == "__main__":
    unittest.main()
