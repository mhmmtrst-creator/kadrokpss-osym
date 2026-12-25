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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kalip  # noqa: E402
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
