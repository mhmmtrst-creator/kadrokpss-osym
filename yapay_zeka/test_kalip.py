# -*- coding: utf-8 -*-
"""Kalıp çevirisi (kalip.py, 2026-12-19): telefonun serbest cümleden okuduğu şartların telefonun kalıbına çevrilmesi, sözlük
turunun içinde. Claude'a ve portala gitmez:
~/.kadrokpss/venv/bin/python -I -m unittest discover -s yapay_zeka -p 'test_kalip.py'"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kalip  # noqa: E402
import kural  # noqa: E402
import okuyucu  # noqa: E402
import sozluk  # noqa: E402
from test_sozluk import DICT, post, reading  # noqa: E402

VOCAB = {
    "bolumler": {"ONLISANS": ["Adalet"], "LISANS": ["Hemşirelik", "Hukuk"]},
    "lise_alanlari": ["Elektrik-Elektronik Teknolojisi", "Makine Teknolojisi"],
    "lise_dallari": {"Elektrik-Elektronik Teknolojisi": ["Elektrik-Elektronik Teknolojisi (Bobinaj)"]},
    "belgeler": [{"id": "hijyen", "ad": "Hijyen Eğitimi Belgesi", "anahtar": ["hijyen eğitim", "hijyen belge"]},
                 {"id": "ogg", "ad": "Özel Güvenlik Kimlik Kartı", "anahtar": ["özel güvenlik görevlisi kimlik"]}],
}
KEYS = ["hijyen eğitim", "hijyen belge", "özel güvenlik görevlisi kimlik"]
W = sozluk.BELGE_GERI


def lise(title="İŞÇİ", **kw):
    return post(title, **dict({"education": ["ORTAOGRETIM"], "kpss_types": ["P94"], "any_department": True}, **kw))


class Seen:
    """İkinci okumanın tanığı yerine (kural.Witness'ın kendisi test_kural.WitnessOfTheRules'da denenir)."""

    def __init__(self, service=True, born=()):
        self.service, self.days = service, set(born)

    def usual_service(self, asked):
        return self.service

    def closed(self, i, p):
        return False

    def born(self, i):
        return self.days


def seen_by(case, witness):
    p = mock.patch.object(kural, "witness", lambda rec, a=None: witness)
    p.start()
    case.addCleanup(p.stop)


class Sentences(unittest.TestCase):
    """Kuralların tek tek cümlelerdeki kararı (telefonun kalıpları kalip.py'de birebir yazılıdır)."""

    def test_residence(self):
        self.assertEqual("Kastamonu ilinde ikamet ediyor olmak.", kalip.residence("Kastamonu ilinde ikamet etmek."))
        self.assertEqual("Adayın Emet ilçesinde ikamet ediyor olmak.", kalip.residence("Adayın Emet ilçesinde ikamet etmesi şarttır."))
        for s in ("Kastamonu ilinde ikamet ediyor olmak.",  # telefon zaten tanıyor
                  "İkamet şartı aranmaz.", "Kastamonu ilinde ikamet edenlere öncelik tanınır.",
                  "İkametgâh belgesi adres kayıt sisteminden alınır.", "Vardiyalı çalışmaya engel durumu olmamak."):
            self.assertIsNone(kalip.residence(s), s)

    def test_higher_education_ban(self):
        for s in ("En fazla ortaöğretim mezunu olmak.", "Ön lisans, lisans ve üzeri mezunların başvuruları geçersiz sayılır.",
                  "Yalnızca ilköğretim ve ortaöğretim mezunları başvurabilir."):
            self.assertTrue(kalip.bars_higher(s), s)
        for s in ("En az ilköğretim mezunu olmak.", "En az ortaöğretim mezunu olmak.", "Üst öğrenim mezunları da başvurabilir.",
                  "Lisans mezunu olup ön lisans mezunu olmayan adaylar başvurabilir.",
                  "Belirtilen iki bölümün haricinde başka bir lisans bölümü mezuniyeti ile başvuru kabul edilmez."):
            self.assertFalse(kalip.bars_higher(s), s)
        # 2026-12-21 canlı okumalarda kuralı tetikleyen öteki cümleler yine yasak sayılır.
        for s in ("En fazla ön lisans mezunu olmak; daha üst öğrenim mezunları başvuramaz.",
                  "En fazla lisans mezunu olmak; daha üst öğrenim mezunları başvuramaz.",
                  "Sadece ortaöğretim mezunlarının başvurusu kabul edilir; yükseköğretim kurumlarında örgün öğretime devam eden öğrencilerin başvurusu kabul edilmez (açık öğretim hariç).",
                  "En az ilköğretim mezunu olmak; en çok ortaöğretim (lise ve dengi) mezunu olmak."):
            self.assertTrue(kalip.bars_higher(s), s)

    def test_silent_certificates(self):
        for s in ("Belge: ISTQB yazılım test sertifikası", "Yüksekte çalışma eğitimi sertifikasına sahip olmak.",
                  "Belge: Tehlikeli ve çok tehlikeli işlerde çalışacaklar için mesleki eğitim belgesi", "Belge: Kokpit görevlisi kimlik kartı"):
            self.assertTrue(kalip.silent_certificate(s, KEYS, W), s)
        for s in ("Belge: Sağlık kurulu raporu", "Belge: T.C. kimlik kartı fotokopisi", "Belge: Kimlik kartı", "Belge: Adli sicil belgesi",
                  "Tercihen ISTQB test sertifikasına sahip olmak.", "Sertifika servisleri (PKI/CA) konularında bilgi ve tecrübe sahibi olmak.",
                  "Belge: Hijyen eğitimi belgesi",  # telefon adıyla tanıyor
                  "Belge: Arıcılık kursu bitirme belgesi",  # telefon kendi kuralıyla uyarıyor
                  "Belge: SGK hizmet dökümü", "En az iki yıl çalıştığını gösteren belge sunmak.", W, ""):
            self.assertFalse(kalip.silent_certificate(s, KEYS, W), s)

    def test_height_table(self):
        table = "Boy ve kilo, Ek-2 standartları içinde olmalıdır: 164 cm: 51-72 kg; 165 cm: 52-72 kg; 166 cm: 52-72 kg; 210 cm: 84-115 kg"
        self.assertEqual("Boy ve kilo: boy en az 164 cm, en çok 210 cm olmalı ve kilo ilandaki tablodaki sınırlar içinde olmalıdır.",
                         kalip.height_table(table))
        for s in ("Boy en az 1,67 metre olmak.", "Boy ve kilo: boy en az 165 cm, en çok 190 cm olmalı ve kilo nomogramdaki sınırlar içinde olmalıdır.",
                  "Boy en az 164 cm olmalıdır (164 cm: 51-72 kg; 165 cm: 52-72 kg; 166 cm: 52-72 kg).", "Kilo: 164 cm: 51-72 kg; 165 cm: 52-72 kg; 166 cm: 52-72 kg",
                  "Boy ve kilo: 164 cm: 51-72 kg; 165 cm: 52-72 kg"):
            self.assertIsNone(kalip.height_table(s), s)

    def test_fancy_lise_field(self):
        self.assertEqual("Elektrik-Elektronik Teknolojisi", kalip.lise_plain("Meslek liseleri Elektrik-Elektronik Teknolojisi alanı (herhangi bir dalı)"))
        self.assertEqual("Makine Teknolojisi", kalip.lise_plain("Makine Teknolojisi alanının herhangi bir dalı"))
        for s in ("Elektrik-Elektronik Teknolojisi Alanı", "Meslek liseleri Elektrik-Elektronik Teknolojisi alanı", "Elektrik-Elektronik Teknolojisi",
                  "Elektrik-Elektronik Teknolojisi (Bobinaj)", "herhangi bir dalı", ""):
            self.assertIsNone(kalip.lise_plain(s), s)


class Translate(unittest.TestCase):
    def setUp(self):
        self.d = sozluk.Dictionary(DICT, sozluk.Vocab(VOCAB))

    def tr(self, rec):
        return sozluk.translate(rec, self.d, now="2026-12-19T10:00:00Z", day="2026-12-19")

    def stable(self, rec, new):
        """İkinci tur hiçbir şey değiştirmez; okuyucunun okuduğu geri alınabilir."""
        self.assertIsNone(sozluk.translate(new, self.d, now="t2", day="2026-12-20"))
        back = sozluk.restored(new)
        self.assertEqual(rec["result"], back["result"])
        self.assertNotIn("sozluk", back)

    def test_nothing_to_do(self):
        rec = reading([lise(other_conditions=["Kastamonu ilinde ikamet ediyor olmak.", "Belge: Hijyen eğitimi belgesi", "Belge: Sağlık kurulu raporu",
                                              "En az ilköğretim mezunu olmak."])])
        rec["result"]["general_conditions"] = ["Türk vatandaşı olmak.", "KPSS şartı aranmaz."]
        self.assertIsNone(self.tr(rec))

    def test_residence_in_a_row_and_in_the_general_conditions(self):
        rec = reading([lise(other_conditions=["Vardiyalı çalışmak.", "Artvin ilinde ikamet etmek."])])
        rec["result"]["general_conditions"] = ["Türk vatandaşı olmak.", "Emet ilçesinde ikamet etmesi şarttır."]
        new = self.tr(rec)
        p = new["result"]["positions"][0]
        self.assertEqual(["Vardiyalı çalışmak.", "Artvin ilinde ikamet ediyor olmak."], p["other_conditions"])
        self.assertEqual(["Vardiyalı çalışmak.", "Artvin ilinde ikamet etmek."], p["other_conditions_ilan"])
        self.assertEqual({"kalip": ["ikamet"]}, p["sozluk"])
        self.assertEqual(["Türk vatandaşı olmak.", "Emet ilçesinde ikamet ediyor olmak."], new["result"]["general_conditions"])
        self.assertEqual(["Türk vatandaşı olmak.", "Emet ilçesinde ikamet etmesi şarttır."], new["sozluk"]["genel_ilan"])
        self.assertEqual([0], new["sozluk"]["kalip"])
        self.assertEqual(["ikamet"], new["sozluk"]["genel"])
        self.assertEqual("2026-12-01T08:00:00Z", new["okuyucu_read_at"])
        self.assertEqual("2026-12-19T10:00:00Z", new["read_at"])
        self.assertEqual([], sozluk.fallback_rows(new))
        self.stable(rec, new)

    def test_only_the_general_conditions_change(self):
        rec = reading([lise()])
        rec["result"]["general_conditions"] = ["Bartın ilinde ikamet etmek."]
        new = self.tr(rec)
        self.assertEqual(["Bartın ilinde ikamet ediyor olmak."], new["result"]["general_conditions"])
        self.assertNotIn("sozluk", new["result"]["positions"][0])
        self.stable(rec, new)

    def test_higher_education_ban(self):
        rec = reading([lise("BÜRO İŞÇİSİ", other_conditions=["En fazla ortaöğretim mezunu olmak."]),
                       lise("TEMİZLİK GÖREVLİSİ", other_conditions=["En az ilköğretim mezunu olmak."]), lise("BEKÇİ")])
        rec["result"]["general_conditions"] = ["Bekçi kadrosuna ön lisans ve lisans mezunlarının başvuruları kabul edilmeyecektir."]
        new = self.tr(rec)
        a, b, c = new["result"]["positions"]
        self.assertEqual([kalip.UST, "En fazla ortaöğretim mezunu olmak."], a["other_conditions"])
        self.assertEqual(["En az ilköğretim mezunu olmak."], b["other_conditions"])  # "en az" yasak değildir
        self.assertNotIn("sozluk", b)
        self.assertEqual([kalip.UST], c["other_conditions"])  # genel şart kadronun adını anıyor
        self.assertEqual([], c["other_conditions_ilan"])
        self.assertEqual(rec["result"]["general_conditions"], new["result"]["general_conditions"])
        self.assertNotIn("genel_ilan", new["sozluk"])
        self.stable(rec, new)

    def test_a_general_ban_that_names_no_post_goes_to_the_general_conditions(self):
        rec = reading([lise()])
        rec["result"]["general_conditions"] = ["Ön lisans, lisans ve üzeri mezunların başvuruları geçersiz sayılır."]
        new = self.tr(rec)
        self.assertEqual(rec["result"]["general_conditions"] + [kalip.UST], new["result"]["general_conditions"])
        self.assertEqual(["ust-ogrenim"], new["sozluk"]["genel"])
        self.stable(rec, new)

    def test_a_post_without_kpss(self):
        rec = reading([lise("TELKARİ USTASI", kpss_types=[], other_conditions=["Bu kadro KPSS puanı şartından muaftır."]),
                       lise("MEMUR", other_conditions=["KPSS puanı şartından muaf değildir, P94 aranır."]),
                       lise("USTA", kpss_types=[], other_conditions=["KPSS şartı aranmaz."])])
        new = self.tr(rec)
        a, b, c = new["result"]["positions"]
        self.assertEqual([kalip.KPSSSIZ, "Bu kadro KPSS puanı şartından muaftır."], a["other_conditions"])
        self.assertNotIn("sozluk", b)  # puan türü yazılı kadroya dokunulmaz
        self.assertNotIn("sozluk", c)  # telefon bu sözü zaten tanıyor
        self.stable(rec, new)

    def test_an_unknown_certificate_gets_the_phones_own_warning(self):
        own = ["Belge: ISTQB yazılım test sertifikası", "Belge: Sağlık kurulu raporu"]
        rec = reading([lise("TEST UZMANI", other_conditions=own), lise("AŞÇI", other_conditions=["Belge: Hijyen eğitimi belgesi"])])
        new = self.tr(rec)
        a, b = new["result"]["positions"]
        self.assertEqual(own + [W], a["other_conditions"])
        self.assertEqual(own, a["other_conditions_ilan"])
        self.assertEqual({"kalip": ["belge"]}, a["sozluk"])
        self.assertNotIn("sozluk", b)
        self.stable(rec, new)

    def test_the_dictionarys_own_document_sentence_is_not_doubled(self):
        line = "Belge: Sağlık Bakanlığınca Klinik Psikolog olarak tescil belgesi"
        d = sozluk.Dictionary({"girdiler": DICT["girdiler"] + [{"grup": "BELGE", "ilan": line, "geri": True}]}, sozluk.Vocab(VOCAB))
        rec = reading([lise(other_conditions=[line, "Artvin ilinde ikamet etmek."])])
        new = sozluk.translate(rec, d, now="t", day="2026-12-19")
        p = new["result"]["positions"][0]
        self.assertEqual([line, "Artvin ilinde ikamet ediyor olmak.", W], p["other_conditions"])
        self.assertEqual([line, "Artvin ilinde ikamet etmek."], p["other_conditions_ilan"])
        self.assertEqual({"belge": [line], "kalip": ["ikamet"]}, p["sozluk"])
        self.assertIsNone(sozluk.translate(new, d, now="t2", day="2026-12-20"))
        self.assertEqual(rec["result"], sozluk.restored(new)["result"])

    def test_fancy_lise_field_is_translated_by_the_dictionary(self):
        name = "Meslek liseleri Elektrik-Elektronik Teknolojisi alanı (herhangi bir dalı)"
        rec = reading([post("TEKNİSYEN", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=[name])])
        new = self.tr(rec)
        p = new["result"]["positions"][0]
        self.assertEqual(["Elektrik-Elektronik Teknolojisi"], p["departments"])
        self.assertEqual([name], p["departments_ilan"])
        self.assertEqual([], sozluk.fallback_rows(new))
        self.stable(rec, new)
        # Alan telefonun listesinde yoksa ad çözülmez (satır bugünkü gibi kalır).
        other = reading([post("TEKNİSYEN", education=["ORTAOGRETIM"], departments=["Meslek liseleri Uçak Bakım alanı (herhangi bir dalı)"])])
        self.assertEqual(["Meslek liseleri Uçak Bakım alanı (herhangi bir dalı)"], (self.tr(other) or other)["result"]["positions"][0]["departments"])

    def test_height_table_in_the_rows_or_in_the_general_conditions(self):
        table = "Boy ve kilo, Ek-2 standartları içinde olmalıdır: 164 cm: 51-72 kg; 165 cm: 52-72 kg; 166 cm: 52-72 kg; 210 cm: 84-115 kg"
        said = "Boy ve kilo: boy en az 164 cm, en çok 210 cm olmalı ve kilo ilandaki tablodaki sınırlar içinde olmalıdır."
        rec = reading([lise("UZMAN ERBAŞ", other_conditions=["Türk vatandaşı olmak.", table]), lise("BEKÇİ")])
        rec["result"]["general_conditions"] = [table]
        new = self.tr(rec)
        self.assertEqual([said, "Türk vatandaşı olmak.", table], new["result"]["positions"][0]["other_conditions"])
        self.assertEqual({"kalip": ["boy"]}, new["result"]["positions"][0]["sozluk"])
        self.assertNotIn("sozluk", new["result"]["positions"][1])
        self.assertEqual([table], new["result"]["general_conditions"])  # kadroda varsa genel şartlara eklenmez
        self.stable(rec, new)
        only = reading([lise("UZMAN ERBAŞ"), lise("BEKÇİ")])
        only["result"]["general_conditions"] = ["Türk vatandaşı olmak.", table]
        new = self.tr(only)
        self.assertEqual(["Türk vatandaşı olmak.", table, said], new["result"]["general_conditions"])
        self.assertEqual(["boy"], new["sozluk"]["genel"])
        self.stable(only, new)

    def test_protected_and_academic_readings_are_left_alone(self):
        posts = [lise(other_conditions=["Artvin ilinde ikamet etmek.", "Belge: ISTQB yazılım test sertifikası"])]
        for rec in (reading(posts, korunsun=True), reading(posts, denetim_tamam=True), reading(posts, result={"academic": True, "positions": posts})):
            self.assertIsNone(self.tr(rec), rec)

    def test_switch_brings_the_listing_wording_back(self):
        rec = reading([lise(other_conditions=["Artvin ilinde ikamet etmek."])])
        rec["result"]["general_conditions"] = ["Emet ilçesinde ikamet etmek."]
        new = self.tr(rec)
        old = kalip.KALIP
        kalip.KALIP = False
        try:
            self.assertIsNone(self.tr(rec))
            back = self.tr(new)
            self.assertEqual(rec["result"], back["result"])
            self.assertNotIn("sozluk", back)
        finally:
            kalip.KALIP = old

    def test_a_correction_of_the_general_conditions_is_not_overwritten_by_the_old_backup(self):
        rec = reading([lise()])
        rec["result"]["general_conditions"] = ["Emet ilçesinde ikamet etmek."]
        new = self.tr(rec)
        fixed = copy.deepcopy(new)  # denetimin düzeltmesi: yeni sonuç, eski işaretler yerinde
        fixed["result"]["general_conditions"] = ["Simav ilçesinde ikamet etmek.", "Türk vatandaşı olmak."]
        again = self.tr(fixed)
        self.assertEqual(["Simav ilçesinde ikamet ediyor olmak.", "Türk vatandaşı olmak."], again["result"]["general_conditions"])
        self.assertEqual(["Simav ilçesinde ikamet etmek.", "Türk vatandaşı olmak."], again["sozluk"]["genel_ilan"])
        self.assertEqual(fixed["result"]["general_conditions"], sozluk.restored(again)["result"]["general_conditions"])

    def test_rows_without_a_list_of_conditions(self):
        p = lise("BEKÇİ")
        p["other_conditions"] = None
        rec = reading([p])
        rec["result"]["general_conditions"] = ["Bekçi kadrosuna lisans mezunları başvuramaz."]
        new = self.tr(rec)
        self.assertEqual([kalip.UST], new["result"]["positions"][0]["other_conditions"])
        self.assertIsNone(sozluk.translate(new, self.d, now="t2", day="2026-12-20"))


class Files(unittest.TestCase):
    """sweep: kalıp çevirisi sözlük turunun içinde yazılır; ikinci tur dosyalara dokunmaz."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = (okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH, sozluk.VOCAB_FILE, sozluk.DICT_FILE)
        okuyucu.OUT = Path(self.dir.name) / "ai"
        okuyucu.RESULTS = okuyucu.OUT / "ilan"
        okuyucu.STATE = okuyucu.OUT / "durum.json"
        okuyucu.HEALTH = okuyucu.OUT / "saglik.json"
        okuyucu.RESULTS.mkdir(parents=True)
        sozluk.VOCAB_FILE = Path(self.dir.name) / "telefon-sozlugu.json"
        sozluk.DICT_FILE = Path(self.dir.name) / "es-anlam.json"
        sozluk.VOCAB_FILE.write_text(json.dumps(VOCAB, ensure_ascii=False), encoding="utf-8")
        sozluk.DICT_FILE.write_text(json.dumps(DICT, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH, sozluk.VOCAB_FILE, sozluk.DICT_FILE = self.old
        self.dir.cleanup()

    def test_twice_is_once(self):
        for lid, own in (("a", ["Artvin ilinde ikamet etmek."]), ("b", ["Belge: ISTQB yazılım test sertifikası"]), ("c", ["Vardiyalı çalışmak."])):
            rec = reading([lise(other_conditions=own)], lid=lid)
            (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        self.assertEqual(["a", "b"], sozluk.sweep())
        after = {f.name: f.read_bytes() for f in okuyucu.RESULTS.iterdir()}
        self.assertEqual([], sozluk.sweep())
        self.assertEqual([], sozluk.sweep())
        self.assertEqual(after, {f.name: f.read_bytes() for f in okuyucu.RESULTS.iterdir()})


class Installed(unittest.TestCase):
    def test_the_phone_vocabulary_carries_what_the_rules_need(self):
        d, why = sozluk.load()
        self.assertIsNone(why)
        self.assertGreater(len(d.vocab.cert_keys), 80)
        self.assertGreater(len(d.vocab.fields), 50)
        self.assertIn("Elektrik-Elektronik Teknolojisi", d.vocab.fields.values())
        self.assertFalse(kalip.silent_certificate("Belge: Hijyen eğitimi belgesi", d.vocab.cert_keys, W))
        self.assertTrue(kalip.silent_certificate("Belge: Yüksekte çalışma eğitimi sertifikası", d.vocab.cert_keys, W))


class CardAndBmi(unittest.TestCase):
    """7. ve 8. kurallar (2026-12-21, Trabzon Üni koruma ve güvenlik)."""
    CARD = ("Belge: İlk başvuru tarihi itibarıyla geçerlilik süresi dolmamış silahlı/silahsız özel güvenlik görevlisi kartı "
            "(Asıl listeye giren adayların atama için bu belgeyi ibraz edecekleri zaman belgenin geçerlilik süresinin dolmamış olması gerekir)")
    BMI = "Beden kitle endeksi 18 (dahil) ile 27 (dahil) arasında olmak"

    def test_alias_sentences(self):
        self.assertEqual(self.CARD + " (Özel Güvenlik Görevlisi Kimlik Kartı)", kalip.cert_alias(self.CARD, KEYS))
        self.assertEqual("Belge: Kepçe operatörü belgesi (İş Makinesi / Forklift Operatörlüğü Belgesi).",
                         kalip.cert_alias("Belge: Kepçe operatörü belgesi.", KEYS))
        self.assertEqual("Belge: ADR temel ve ADR tanker eğitimi belgesi (ADR belgesi)", kalip.cert_alias("Belge: ADR temel ve ADR tanker eğitimi belgesi", KEYS))
        self.assertIn("Gemiadamı Yeterlik", kalip.cert_alias("Belge: Gemici veya yağcı gemiadamı yeterlilik belgelerinden birine sahip olmak", KEYS))
        self.assertIn("İş Güvenliği Uzmanlığı", kalip.cert_alias("Belge: C sınıfı iş sağlığı ve güvenliği sertifikası", KEYS))
        for s in ("Özel güvenlik görevlisi kimliğine sahip olmak", "Belge: Özel güvenlik görevlisi çalışma izni belgesi", "Belge: ÖGG kimlik kartı"):
            self.assertTrue(kalip.cert_alias(s, KEYS).endswith("(Özel Güvenlik Görevlisi Kimlik Kartı)"), s)
        for s in ["Belge: Silahlı özel güvenlik görevlisi kimlik kartı",          # telefon zaten tanıyor
                  "Özel güvenlik görevlisi eğitim sertifikasıyla yapılan başvuru geçersizdir",
                  "'Özel güvenlik görevlisi olur' ibareli sağlık raporu",
                  "Kepçe operatörü belgesi tercih sebebidir",
                  "İş sağlığı ve güvenliği eğitimi almış olmak",
                  "Adres beyanı"]:
            self.assertIsNone(kalip.cert_alias(s, KEYS), s)

    def test_bmi_table(self):
        t = kalip.bmi_table(self.BMI, 170)
        self.assertTrue(t.startswith("Beden kitle endeksinin 18-27 aralığına göre boya göre kilo sınırları (boy cm: kilo kg): 170: 53-78; 171: 53-78;"), t)
        self.assertIn("180: 59-87;", t)
        self.assertIn("185: 62-92;", t)
        self.assertTrue(t.endswith("230: 96-142"), t)
        self.assertNotIn(". ", t)  # telefon tabloyu tek cümlede arar
        self.assertIn("172: 55-79", kalip.bmi_table("Vücut kitle indeksi 18,5-27 arasında olmak", 170))
        self.assertIn("180: 30-97", kalip.bmi_table("Beden kitle indeksi 30'un altında olmak", 165))
        self.assertIn("180: 59-170", kalip.bmi_table("Beden kitle indeksi en az 18 olmak", 165))
        for s, start in [(self.BMI, None), ("Beden kitle endeksi erkeklerde 18-27, kadınlarda 18-25 arasında olmak", 165),
                         ("Boyu 170 cm'den kısa olmamak", 170), (t, 170)]:
            self.assertIsNone(kalip.bmi_table(s, start), s)
        self.assertEqual(170, kalip.min_height(["Boyu 170 cm'den kısa olmamak", self.BMI]))
        self.assertEqual(165, kalip.min_height(["Erkeklerde en az 1.70 metre, kadınlarda en az 1,65 metre boyunda olmak"]))
        self.assertIsNone(kalip.min_height([self.BMI]))

    def test_translate(self):
        d = sozluk.Dictionary(DICT, sozluk.Vocab(VOCAB))
        own = [self.CARD, "Boyu 170 cm'den kısa olmamak", self.BMI, "Vardiyalı çalışmayı kabul etmek"]
        rec = reading([lise("KORUMA VE GÜVENLİK GÖREVLİSİ", other_conditions=list(own)), lise("TEMİZLİK", other_conditions=[self.BMI])])
        new = sozluk.translate(rec, d, now="2026-12-21T10:00:00Z", day="2026-12-21")
        a, b = new["result"]["positions"]
        self.assertEqual(self.CARD + " (Özel Güvenlik Görevlisi Kimlik Kartı)", a["other_conditions"][0])
        self.assertEqual(self.BMI, a["other_conditions"][2])
        self.assertTrue(a["other_conditions"][3].startswith("Beden kitle endeksinin 18-27 aralığına göre boya göre kilo sınırları"))
        self.assertNotIn(W, a["other_conditions"])  # tanınan belgeye "belge istiyor" eklenmez
        self.assertEqual(own, a["other_conditions_ilan"])
        self.assertEqual([self.BMI], b["other_conditions"])  # boyu olmayan kadroya tablo yok
        self.assertIsNone(sozluk.translate(new, d, now="t2", day="2026-12-22"))
        self.assertEqual(rec["result"], sozluk.restored(new)["result"])

    def test_installed_names_are_known_to_the_phone(self):
        d, why = sozluk.load()
        self.assertIsNone(why)
        for _, name in kalip.CERT_ALIAS:
            self.assertTrue(any(k in kalip.lower(name) for k in d.vocab.cert_keys), name)

    def test_legal_capacity_is_not_a_driving_licence(self):
        # Kıyı Emniyeti 00009939322 (2026-12-21): "ehliyet" geçen her cümle telefonda sürücü belgesiydi.
        for s, want in (("Medeni hakları kullanma ehliyetine sahip olmak.", "Medeni hakları kullanma yetkisine sahip olmak."),
                        ("MEDENİ HAKLARI KULLANMA EHLİYETİNE SAHİP OLMAK", "MEDENİ HAKLARI KULLANMA YETKİSİNE SAHİP OLMAK"),
                        ("Medeni haklardan yararlanma ve bu hakları kullanma ehliyetine sahip olmak.",
                         "Medeni haklardan yararlanma ve bu hakları kullanma yetkisine sahip olmak."),
                        ("Fiil ehliyetine sahip olmak.", "Fiil yetkisine sahip olmak."),
                        ("Medeni haklarını kullanma ehliyetine ve B sınıfı sürücü ehliyetine sahip olmak.",
                         "Medeni haklarını kullanma yetkisine ve B sınıfı sürücü ehliyetine sahip olmak.")):
            self.assertEqual(want, kalip.no_legal_licence(s))
        for s in ("Araç kullanma ehliyetine sahip olmak.", "B sınıfı ehliyete sahip olmak.", "Yönetmelik hakkında bilgi ve araç kullanma ehliyeti",
                  "Haklarını bilen, araç kullanma ehliyeti olan", "Medeni hakları kullanmaya engel bir durumu bulunmamak."):
            self.assertEqual(s, kalip.no_legal_licence(s))
        d = sozluk.Dictionary(DICT, sozluk.Vocab(VOCAB))
        rec = reading([lise("OPERATÖR", other_conditions=["Medeni hakları kullanma ehliyetine sahip olmak."])])
        rec["result"]["general_conditions"] = ["Fiil ehliyetine sahip olmak."]
        new = sozluk.translate(rec, d, now="t", day="2026-12-21")
        self.assertEqual(["Medeni hakları kullanma yetkisine sahip olmak."], new["result"]["positions"][0]["other_conditions"])
        self.assertEqual(["Fiil yetkisine sahip olmak."], new["result"]["general_conditions"])
        self.assertIsNone(sozluk.translate(new, d, now="t2", day="2026-12-22"))
        self.assertEqual(rec["result"], sozluk.restored(new)["result"])


if __name__ == "__main__":
    unittest.main()


class LevelTypes(unittest.TestCase):
    """10. kural (2026-12-25): düzeye göre puan türü cümlesi varken telefon kadronun kendi türünü sorsun."""
    GRAD = "2026 KPSS (B) grubundan lisans mezunları için KPSSP3, ön lisans mezunları için KPSSP93, ortaöğretim mezunları için KPSSP94 puan türünden en az 60 puan almış olmak."

    def setUp(self):
        self.d = sozluk.Dictionary(DICT, sozluk.Vocab(VOCAB))

    def tr(self, rec):
        return sozluk.translate(rec, self.d, now="2026-12-25T10:00:00Z", day="2026-12-25")

    def test_sentences(self):
        self.assertTrue(kalip.level_types([self.GRAD]))
        self.assertTrue(kalip.level_types(["Lisans mezunları için 2026 KPSS (B) grubu P3, ön lisans mezunları için P93, ortaöğretim mezunları için P94 puanı esas alınır."]))
        self.assertTrue(kalip.level_types(["2026 KPSS'den lisans mezunları için P3, ortaöğretim mezunları için P94 puanına sahip olmak."]))
        # Tek düzey, mezun sözü olmayan yazım, türü kadroya bağlayan cümle: telefon düzeye göre tür kurmuyor.
        self.assertFalse(kalip.level_types(["Lisans mezunları için KPSS P3 puan türünden en az 70 almış olmak."]))
        self.assertFalse(kalip.level_types(["2026 KPSS (B) grubu puan türüne sahip olmak: ortaöğretim için P94, ön lisans için P93, lisans için P3."]))
        self.assertFalse(kalip.level_types([self.GRAD, "Lisans pozisyonları için KPSSP3, ön lisans pozisyonları için KPSSP93 puanı esas alınır."]))
        self.assertFalse(kalip.level_types([self.GRAD, kalip.DUZEY]))

    def test_translate(self):
        rec = reading([lise("DESTEK PERSONELİ"), post("TEKNİKER", education=["ONLISANS"], kpss_types=["P93"], any_department=True)])
        rec["result"]["general_conditions"] = ["Türk vatandaşı olmak.", self.GRAD]
        new = self.tr(rec)
        self.assertEqual(["Türk vatandaşı olmak.", self.GRAD, kalip.DUZEY], new["result"]["general_conditions"])
        self.assertEqual(["Türk vatandaşı olmak.", self.GRAD], new["sozluk"]["genel_ilan"])
        self.assertEqual(["puan-duzeyi"], new["sozluk"]["genel"])
        self.assertNotIn("sozluk", new["result"]["positions"][0])
        self.assertIsNone(sozluk.translate(new, self.d, now="t2", day="2026-12-26"))
        self.assertEqual(rec["result"], sozluk.restored(new)["result"])
        plain = reading([lise()])
        plain["result"]["general_conditions"] = ["Lisans mezunları için KPSS P3 puan türünden en az 70 almış olmak."]
        self.assertIsNone(self.tr(plain))

    def test_posts_that_need_the_level_types_keep_them(self):
        """"En az lise mezunu", "üst öğrenimi bitirenler de", iki düzeyli ya da türü düzeyini tutmayan kadro: cümle eklenmez."""
        own = post("TEKNİKER", education=["ONLISANS"], kpss_types=["P93"], any_department=True)
        for row in (lise("İTFAİYE ERİ", other_conditions=["En az lise veya dengi okul mezunu olmak."]),
                    lise("BEKÇİ", other_conditions=["Üst öğrenimi bitirenler de başvurabilir."]),
                    post("BÜRO", education=["ORTAOGRETIM", "ONLISANS"], kpss_types=["P94"], any_department=True),
                    post("BÜRO", education=["ORTAOGRETIM", "ONLISANS"], kpss_types=["P94", "P93"], any_department=True),
                    post("BÜRO", education=["ONLISANS"], kpss_types=["P94"], any_department=True)):
            rec = reading([row, copy.deepcopy(own)])
            rec["result"]["general_conditions"] = [self.GRAD]
            new = self.tr(rec)
            self.assertTrue(new is None or kalip.DUZEY not in new["result"]["general_conditions"], row["title"])
        tied = reading([lise("KORUMA", other_conditions=["Silahlı olarak görev yapacaklar için en az lise veya dengi okul mezunu olmak."]), own])
        tied["result"]["general_conditions"] = [self.GRAD]
        self.assertIn(kalip.DUZEY, self.tr(tied)["result"]["general_conditions"])
        self.assertTrue(kalip.plain_levels([post("UZMAN", education=["YUKSEK_LISANS"], kpss_types=["P3"]), {"title": "İŞÇİ"}]))


class BornBefore(unittest.TestCase):
    """11. kural (2026-12-25, Şırnak Üniversitesi): doğum günüyle yazılmış en az yaş, telefonun tanıdığı en az yaş cümlesi olur."""
    OWN = "1 Ocak 2000 öncesi doğumlu olmak."

    def setUp(self):
        seen_by(self, Seen(born=["1999-12-31"]))
        self.d = sozluk.Dictionary(DICT, sozluk.Vocab(VOCAB))

    def tr(self, rec):
        return sozluk.translate(rec, self.d, now="t1", day="2026-12-25")

    def rec(self, *own, general=(), end="2027-01-11", **kw):
        r = reading([lise(other_conditions=list(own), **dict({"age_rule": None}, **kw)), lise("MEMUR")])
        r["result"].update(general_conditions=list(general), apply_end=end)
        return r

    def test_sentences(self):
        for s, out in ((self.OWN, "31.12.2026 tarihi itibarıyla en az 27 yaşında olmak (1 Ocak 2000 öncesi doğumlu olmak)"),
                       ("01.01.2000 tarihinden önce doğmuş olmak", "31.12.2026 tarihi itibarıyla en az 27 yaşında olmak (01.01.2000 tarihinden önce doğmuş olmak)"),
                       ("1999 yılı ve öncesi doğumlu olmak", "31.12.2026 tarihi itibarıyla en az 27 yaşında olmak (1999 yılı ve öncesi doğumlu olmak)"),
                       ("01.01.2009 tarihinde veya bu tarihten önce doğmuş olmak", "01.01.2027 tarihi itibarıyla en az 18 yaşında olmak (01.01.2009 tarihinde veya bu tarihten önce doğmuş olmak)")):
            self.assertEqual(out, kalip.born_before(s, "2027-01-11"), s)

    def test_sentences_the_phone_reads_or_that_say_something_else(self):
        for s in ("1 Ocak 2000 sonrası doğumlu olmak.", "01.01.1991 ile 31.12.2000 arasında doğanlar", "1 Ocak 2000 öncesi doğumlu olmamak",
                  "1 Ocak 2000 öncesi doğumlu olanlar tercih edilir", "01.01.2000 tarihinden önce mezun olmak", "18 yaşını doldurmuş olmak",
                  "Müracaatların son günü itibarıyla 18 yaşını tamamlamış olmak (27 Kasım 2008 ve daha önce doğanlar başvurabilir)", None):
            self.assertIsNone(kalip.born_before(s, "2027-01-11"), s)
        self.assertIsNone(kalip.born_before(self.OWN, None))

    def test_translate(self):
        rec = self.rec(self.OWN, "Vardiyalı çalışmak.", general=["18 yaşını tamamlamış olmak."])
        new = self.tr(rec)
        p = new["result"]["positions"][0]
        self.assertEqual(kalip.born_before(self.OWN, "2027-01-11"), p["age_rule"])
        self.assertEqual([self.OWN, "Vardiyalı çalışmak."], p["other_conditions"])
        self.assertEqual({"kalip": ["dogum-oncesi"]}, p["sozluk"])
        self.assertNotIn("sozluk", new["result"]["positions"][1])
        self.assertIsNone(self.tr(new))
        self.assertEqual(rec["result"], sozluk.restored(new)["result"])

    def test_the_second_reading_has_to_say_the_same_day(self):
        for witness in (None, Seen(), Seen(born=["2000-01-01"])):
            with mock.patch.object(kural, "witness", lambda rec, a=None: witness):
                self.assertIsNone(self.tr(self.rec(self.OWN)))

    def test_another_age_limit_or_no_last_day_changes_nothing(self):
        for rec in (self.rec(self.OWN, "35 yaşından gün almamış olmak."), self.rec(self.OWN, general=["35 yaşını doldurmamış olmak."]),
                    self.rec(self.OWN, age_years=35), self.rec(self.OWN, age_rule="35 yaşını doldurmamış olmak"), self.rec(self.OWN, end=None)):
            self.assertIsNone(self.tr(rec))


class Service(unittest.TestCase):
    """12. kural (2026-12-25): olağan askerlik şartı "Yapmadım" diyen erkeği düşürmez; "yapmış olmak" isteyen ilan olduğu gibi kalır."""
    USUAL = "Erkek adaylar için askerlikle ilgisi bulunmamak veya askerlik çağına gelmemiş olmak ya da askerlik çağına gelmiş ise muvazzaf askerlik hizmetini yapmış, ertelenmiş veya yedek sınıfa geçirilmiş olmak."
    TIE = "Erkek adaylar için askerlik ile ilişiği bulunmamak."
    LAW = "657 sayılı Devlet Memurları Kanunu'nun 48. maddesinin (A) bendindeki şartları taşımak."
    DONE = "Askerlik hizmetini yapmış olmak (son başvuru tarihi itibarıyla)."
    EXEMPT = "Erkek adaylar için askerlikle ilişiği bulunmamak (terhis veya muaf olduğunu gösterir belge)."

    NAMED = kalip.ASKER + kalip.ASKER_BELGE  # ilan "askerlik" diyor

    def setUp(self):
        seen_by(self, Seen())
        self.d = sozluk.Dictionary(DICT, sozluk.Vocab(VOCAB))

    def tr(self, rec):
        return sozluk.translate(rec, self.d, now="t1", day="2026-12-25")

    def rec(self, *own, general=(), **kw):
        r = reading([lise(other_conditions=list(own)), lise("MEMUR")], **kw)
        r["result"]["general_conditions"] = list(general)
        return r

    def test_our_sentence_says_only_what_it_must(self):
        """Telefonun "şart aranmıyor" kalıbındadır; askerlik kuralı, cinsiyet, puan türü, öğrenim, yaş ya da belge şartı gibi okunmaz."""
        for text in (kalip.ASKER, self.NAMED):
            l = kalip.lower(text)
            self.assertRegex(l, kalip.P_ASKER_FREE)
            self.assertIsNone(kalip.service(text))
            for word in ("erkek", "kadın", "kpss", "p93", "p94", "lise", "lisans", "öğretim", "yaş", "yıl", "ikamet", "sertifika", "deneyim", "ehliyet", "engel", "öğrenci", "zorunlu"):
                self.assertNotIn(word, l)
            self.assertFalse(kalip.says_age(text) or kalip.bars_higher(text) or kalip.level_types([text]))
            self.assertIsNone(kalip.residence(text))
            # Telefonun başvuru yolu saydığı sözler (RequirementExtractor.channels): "e-Devlet'ten alınır" 75 ilanda "Başvuru
            # e-Devlet üzerinden yapılıyor" dedirtiyordu.
            self.assertNotRegex(l, r"e-devlet|turkiye\.gov|kariyer|işkur|şahsen|elden|posta|kargo|noter|kura(?!l)|sınav|mülakat|\.tr\b")
        # Belge satırı (rehber) yalnızca ilan askerliği adıyla anıyorsa; yoksa rehbere satır eklenmez.
        self.assertNotIn("askerlik durum", kalip.lower(kalip.ASKER))
        self.assertIn("askerlik durum belgesi", kalip.lower(self.NAMED))

    def test_usual_and_other_sentences(self):
        for s in (self.USUAL, self.TIE, "Askerlikle ilişiği olmamak.", "Askerlik: Yapmış, muaf veya tecilli olmak",
                  "Erkek adaylar için askerlikle ilişkisi bulunmamak (askerliğini yapmış, tecilli ya da muaf olmak)."):
            self.assertTrue(kalip.usual_service(s), s)
        for s in (self.DONE, self.EXEMPT, "Askerliğini yapmış olmak veya askerlikten muaf olmak", "Askerlik hizmetini yapmış veya tamamlamış sayılmak.",
                  "Askerlik görevini yapıyor olmak veya terhis olmak ya da muaf tutulmak.", "Askerliğini yapmış veya en az 2 yıl tecilli olmak.",
                  "Askerlik hizmetini yapmakta iken başvuranlar nitelik belgesi almalıdır.", "Askerlikle ilişiği olmamak (askerliğini yapmış veya muaf)"):
            self.assertFalse(kalip.usual_service(s), s)

    def test_the_usual_rule_gets_the_sentence(self):
        for general in ([self.USUAL], [self.TIE], ["Türk vatandaşı olmak.", self.LAW]):
            rec = self.rec("Vardiyalı çalışmak.", general=general)
            new = self.tr(rec)
            self.assertEqual(general + [kalip.ASKER if general[-1] == self.LAW else self.NAMED], new["result"]["general_conditions"])
            self.assertEqual(rec["result"]["positions"], new["result"]["positions"])
            self.assertEqual((["askerlik"], general), (new["sozluk"]["genel"], new["sozluk"]["genel_ilan"]))
            self.assertIsNone(self.tr(new))
            self.assertEqual(rec["result"], sozluk.restored(new)["result"])

    def test_the_second_reading_has_to_agree(self):
        """Tanık yoksa ya da ilanda ertelemeyi kabul etmeyen bir şart gördüyse okuma olduğu gibi kalır; sonradan gelince cümle eklenir, gidince silinir."""
        for rec in (self.rec(general=[self.USUAL]), self.rec(self.TIE, general=[self.TIE], korunsun=True)):
            new = self.tr(rec)
            for witness in (None, Seen(service=False)):
                with mock.patch.object(kural, "witness", lambda rec, a=None: witness):
                    self.assertIsNone(self.tr(rec))
                    self.assertEqual(rec["result"], self.tr(new)["result"])

    def test_a_listing_that_wants_the_service_done_is_left_alone(self):
        for general in ([self.DONE], [self.EXEMPT], [self.USUAL, self.DONE], [self.LAW, self.EXEMPT],
                        ["Askerlik hizmetini yapma şartı aranmamaktadır."], ["Türk vatandaşı olmak."], []):
            self.assertIsNone(self.tr(self.rec("Vardiyalı çalışmak.", general=general)), general)

    def test_words_that_are_no_service_rule_do_not_stop_it(self):
        crime = "Affa uğramış olsa bile halkı askerlikten soğutma, zimmet ve rüşvet suçlarından mahkûm olmamak."
        self.assertEqual([crime, self.TIE, self.NAMED], self.tr(self.rec(general=[crime, self.TIE]))["result"]["general_conditions"])

    def test_the_rows_own_usual_sentence_moves_and_a_strict_one_stays(self):
        own = "Erkek adaylar için askerlik hizmetini yapmış, tecilli veya muaf olmak."
        rec = self.rec("Vardiyalı çalışmak.", own)
        new = self.tr(rec)
        p = new["result"]["positions"][0]
        self.assertEqual((["Vardiyalı çalışmak."], ["Vardiyalı çalışmak.", own]), (p["other_conditions"], p["other_conditions_ilan"]))
        self.assertEqual([own, self.NAMED], new["result"]["general_conditions"])
        self.assertIsNone(self.tr(new))
        self.assertEqual(rec["result"], sozluk.restored(new)["result"])
        strict = self.rec(self.DONE, general=[self.TIE])
        new = self.tr(strict)
        self.assertEqual(strict["result"]["positions"], new["result"]["positions"])
        self.assertEqual([self.TIE, self.NAMED], new["result"]["general_conditions"])
        # Telefonun görmediği yazım ("askerliğini …") yerinde kalır.
        self.assertIsNone(self.tr(self.rec("Erkek adaylar için askerliğini yapmış, tecilli veya muaf olmak.")))
        # Başka bir şart da taşıyan cümle yerinde kalır; satırda ikisi birden varsa ikisi de.
        for own in (["Erkek adaylar için askerlikle ilişiği bulunmamak ve B sınıfı sürücü belgesine sahip olmak."], [self.TIE, self.DONE]):
            self.assertIsNone(self.tr(self.rec(*own)), own)

    def test_a_reading_without_general_conditions(self):
        rec = reading([lise(other_conditions=["Askerlikle ilişiği bulunmamak"])])
        rec["result"].pop("general_conditions", None)
        new = self.tr(rec)
        self.assertEqual(["Askerlikle ilişiği bulunmamak", self.NAMED], new["result"]["general_conditions"])
        self.assertIsNone(self.tr(new))
        self.assertEqual(rec["result"]["positions"], sozluk.restored(new)["result"]["positions"])

    def test_a_listing_that_says_it_asks_none(self):
        s = "Askerlik ve KPSS şartı aranmaz; adaylar noter kurasıyla belirlenir."
        out = "Askerlik yapma şartı aranmaz ve KPSS şartı aranmaz; adaylar noter kurasıyla belirlenir."
        self.assertEqual(out, kalip.service_free(s))
        self.assertRegex(kalip.lower(out), kalip.P_ASKER_FREE)
        for x in ("Kadın adaylar için askerlik şartı aranmaz.", "Askerlik hizmetini yapma şartı aranmaz.", "Mavi kartlılar hariç askerlik şartı aranmaz.", self.TIE):
            self.assertIsNone(kalip.service_free(x), x)
        self.assertEqual([out], self.tr(self.rec(s))["result"]["positions"][0]["other_conditions"])

    def test_protected_readings_get_this_rule_alone(self):
        row = ["Artvin ilinde ikamet etmek.", "Askerlikle ilişiği bulunmamak."]
        for mark in ("korunsun", "denetim_tamam"):
            rec = self.rec(*row, general=["Emet ilçesinde ikamet etmek.", self.TIE], **{mark: True})
            new = self.tr(rec)
            self.assertEqual(["Emet ilçesinde ikamet etmek.", self.TIE, row[1], self.NAMED], new["result"]["general_conditions"])
            self.assertEqual([row[0]], new["result"]["positions"][0]["other_conditions"])
            self.assertTrue(new[mark])
            self.assertIsNone(self.tr(new))
            self.assertEqual(rec["result"], sozluk.restored(new)["result"])
        self.assertIsNone(self.tr(reading([lise()], result={"academic": True, "positions": [lise()], "general_conditions": [self.TIE]})))
        with mock.patch.object(kalip, "KALIP", False):
            self.assertIsNone(self.tr(self.rec(general=[self.TIE])))
            self.assertIsNone(self.tr(self.rec(general=[self.TIE], korunsun=True)))


class ClosedToHigher(unittest.TestCase):
    """13. kural (2026-12-25): önlisans mezunu yalnız P94 isteyen, lisans mezunu yalnız P94 / P93 isteyen kadroya giremez."""

    def row(self, edu, types, *own, **kw):
        return post("KADRO", education=edu, kpss_types=types, other_conditions=list(own), **kw)

    def test_closed(self):
        for p in (self.row(["ORTAOGRETIM"], ["P94"]), self.row(["ORTAOGRETIM"], ["P94", "P122"]), self.row(["ONLISANS"], ["P93"]), self.row(["ONLISANS"], ["P123"]),
                  self.row(["ORTAOGRETIM", "ONLISANS"], ["P94", "P93"]),
                  self.row(["ONLISANS"], ["P93"], "Silahlı olarak görev yapacaklar için en az lise veya dengi okul mezunu olmak.")):
            self.assertTrue(kalip.closed_to_higher(p), p)

    def test_open(self):
        for p in (self.row(["ORTAOGRETIM"], ["P94"], "En az lise veya dengi okul mezunu olmak."), self.row(["ONLISANS"], ["P93"], "En az ön lisans mezunu olmak."),
                  self.row(["ORTAOGRETIM"], ["P94"], "Üst öğrenimi bitirenler de başvurabilir."), self.row(["ORTAOGRETIM"], []), self.row([], ["P94"]),
                  self.row(["ORTAOGRETIM"], ["P93", "P94"]), self.row(["ORTAOGRETIM", "ONLISANS", "LISANS"], ["P94", "P93", "P3"]), self.row(["LISANS"], ["P3"]),
                  self.row(["ONLISANS", "LISANS"], ["P93"]), self.row(["ORTAOGRETIM"], ["P94", "EKPSSP1"]),
                  self.row(["ORTAOGRETIM"], ["P94"], department_kpss=[{"department": "Adalet", "types": ["P93"]}]), {"title": "KADRO"}):
            self.assertFalse(kalip.closed_to_higher(p), p)
