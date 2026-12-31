"""Sözlük kuralı (sozluk.py, 2026-12-17): okumanın bölüm adlarını telefonun kelimelerine çevirmesi, çevrilemeyen satırın
"Kısmen – kontrol edin" biçimine düşmesi, denetimin uyarısı. Claude'a ve portala gitmez:
~/.kadrokpss/venv/bin/python -I -m unittest discover -s yapay_zeka -p 'test_sozluk.py'"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import denetim  # noqa: E402
import okuyucu  # noqa: E402
import sozluk  # noqa: E402

# Aşağıdaki testler geri dönüşü AÇIK haliyle sınar (kural öyle yazıldı); canlıdaki kapalı hali GeriDonusKapali'da.
sozluk.GERI_DONUS = True

VOCAB = {
    "bolumler": {
        "ONLISANS": ["Adalet", "Bilgisayar Programcılığı", "Büro Yönetimi ve Yönetici Asistanlığı", "Finans, Bankacılık ve Sigortacılık",
                     "Muhasebe ve Vergi Uygulamaları"],
        "LISANS": ["Hemşirelik", "Hukuk", "İşletme / İşletmecilik", "Makine Mühendisliği", "Petrol ve Doğalgaz Mühendisliği",
                   "Elektrik ve Elektronik Mühendisliği / Elektrik-elektronik Mühendisliği", "Ebelik"],
    },
    "lise_alanlari": ["Muhasebe ve Finansman", "Elektrik-Elektronik Teknolojisi", "Büro Yönetimi ve Yönetici Asistanlığı"],
    "lise_dallari": {"Elektrik-Elektronik Teknolojisi": ["Elektrik-Elektronik Teknolojisi (Bobinaj)"]},
}


def entry(group, ilan, **kw):
    e = {"grup": group, "ilan": ilan, "kaynak": [{"tarih": "2026-12-17", "ilan": "x", "yol": "elle"}]}
    e.update(kw)
    return e


DICT = {"surum": 1, "girdiler": [
    entry("LISANS", "Petrol ve Doğal Gaz Mühendisliği", karsilik=["Petrol ve Doğalgaz Mühendisliği"]),
    entry("LISANS", "Hukuk Fakültesi", oldugu_gibi=True),
    entry("LISANS", "İlgili bölümler", belirsiz=True),
    entry("ONLISANS", "Adalet ön lisans programı", karsilik=["Adalet"]),
    entry("ONLISANS", "Bankacılık programı", karsilik=["Finans, Bankacılık ve Sigortacılık"]),
    entry("LISE", "Muhasebe ve Finansman Alanı", oldugu_gibi=True),
    entry("LISANS", "Sağlık bölümleri", karsilik=["Hemşirelik", "Ebelik"]),
]}


def post(title="MEMUR", **kw) -> dict:
    p = {"code": None, "title": title, "count": 1, "places": [], "education": ["LISANS"], "kpss_types": ["P3"], "department_kpss": [],
         "departments": [], "any_department": False, "gender": None, "other_conditions": []}
    p.update(kw)
    return p


def reading(posts, lid="s1", **kw) -> dict:
    rec = {"schema": 2, "id": lid, "institution": "BİR KURUM", "title": "MEMUR ALACAK", "range": "14 Aralık - 28 Aralık",
           "read_at": "2026-12-01T08:00:00Z", "model": "m", "reading": 3,
           "result": {"academic": False, "positions": posts, "general_conditions": [], "notes": ""}}
    rec.update(kw)
    return rec


class Words(unittest.TestCase):
    def setUp(self):
        self.v = sozluk.Vocab(VOCAB)
        self.d = sozluk.Dictionary(DICT, self.v)

    def test_listed_name_is_the_engines(self):
        # Matcher.listedName: Türkçe harfler katlanır, ayraç içi ve "ve" düşer, noktalama boşluk olur.
        self.assertEqual("elektrik elektronik muhendisligi", sozluk.listed_name("ELEKTRİK VE ELEKTRONİK MÜHENDİSLİĞİ"))
        self.assertEqual("elektrik elektronik muhendisligi", sozluk.listed_name("Elektrik-Elektronik Mühendisliği (İngilizce)"))
        self.assertEqual("isletme", sozluk.listed_name("İŞLETME"))
        self.assertEqual("ilahiyat", sozluk.listed_name("İLAHİYAT"))
        # Anahtar ayraç içini ve "ve"yi tutar (lise dalı ayraçta yazılır).
        self.assertEqual("elektrik elektronik teknolojisi bobinaj", sozluk.key("ELEKTRİK-ELEKTRONİK TEKNOLOJİSİ (Bobinaj)"))
        self.assertEqual("muhasebe ve finansman alani", sozluk.key("Muhasebe ve Finansman Alanı"))

    def test_exact_names_resolve_as_written(self):
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("Hemşirelik", ["LISANS"]))
        # Program iki adla yazılmış: ikisi de karşılanır (telefon profil bölümünü " / "den böler).
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("İşletmecilik", ["LISANS"]))
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("ELEKTRİK-ELEKTRONİK MÜHENDİSLİĞİ", ["LISANS"]))
        # Lise alanı ve dalı adıyla.
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("Muhasebe ve Finansman", ["ORTAOGRETIM"]))
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("ELEKTRİK-ELEKTRONİK TEKNOLOJİSİ (Bobinaj)", ["ORTAOGRETIM"]))
        # Dalın yalnız adı telefonun kelimesi değildir (telefon dalı "Alan (Dal)" diye bilir).
        self.assertEqual("olu", self.d.resolve("Bobinaj", ["ORTAOGRETIM"])[0])
        # Düzeyin sözlüğünde olmayan ad başka düzeyinkiyle karşılanmaz.
        self.assertEqual("olu", self.d.resolve("Hemşirelik", ["ONLISANS"])[0])
        self.assertEqual("olu", self.d.resolve("Hemşirelik", ["ORTAOGRETIM"])[0])

    def test_dictionary_entries(self):
        self.assertEqual(("cevir", ["Petrol ve Doğalgaz Mühendisliği"]), self.d.resolve("PETROL VE DOĞAL GAZ MÜHENDİSLİĞİ", ["LISANS"]))
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("Hukuk Fakültesi", ["LISANS", "YUKSEK_LISANS"]))
        self.assertEqual("olu", self.d.resolve("İlgili bölümler", ["LISANS"])[0])
        self.assertEqual("olu", self.d.resolve("Bilinmeyen Bölüm", ["LISANS"])[0])
        # Birkaç düzeyli satırda her düzeyin girdisi birleşir.
        self.assertEqual(("cevir", ["Adalet"]), self.d.resolve("Adalet ön lisans programı", ["ONLISANS", "LISANS"]))

    def test_a_department_behind_its_faculty(self):
        """TİKA a8de13aa, 2026-12-31: "Mühendislik Fakültesi Makina Mühendisliği" telefonun hiçbir bölümüyle eşleşmiyor, kadro herkesi eliyordu."""
        for name, want in (("Mühendislik Fakültesi Makine Mühendisliği", "Makine Mühendisliği"), ("MÜHENDİSLİK FAKÜLTESİ MAKİNE MÜHENDİSLİĞİ BÖLÜMÜ", "MAKİNE MÜHENDİSLİĞİ"),
                           ("Mühendislik Fakültelerinin Elektrik-Elektronik Mühendisliği", "Elektrik-Elektronik Mühendisliği"),
                           ("Mühendislik Fakültesi Petrol ve Doğal Gaz Mühendisliği", "Petrol ve Doğalgaz Mühendisliği")):
            self.assertEqual(("cevir", [want]), self.d.resolve(name, ["LISANS"]), name)
        # Yalnız fakülte yazan, fakültesinin adı olmayan, birkaç fakülte sayan ya da bölümü bilinmeyen ad olduğu gibi kalır.
        self.assertEqual(("yazildigi_gibi", []), self.d.resolve("Hukuk Fakültesi", ["LISANS"]))
        for name in ("Fakültelerin ilgili bölümü", "Fakültesi Hemşirelik", "Mühendislik Fakültesi", "Mühendislik, Mimarlık Fakültesi Makine Mühendisliği", "Sağlık Bilimleri Fakültesi Uçan Hemşirelik"):
            self.assertEqual("olu", self.d.resolve(name, ["LISANS"])[0], name)
        self.assertEqual("olu", self.d.resolve("Sağlık Fakültesi Hemşirelik", ["ONLISANS"])[0])

    def test_entries_whose_phone_words_are_unknown_are_dropped(self):
        bad = {"girdiler": [entry("LISANS", "X Bölümü", karsilik=["Böyle Bir Program Yok"]), entry("LISANS", "Y", karsilik=[])]}
        d = sozluk.Dictionary(bad, self.v)
        self.assertEqual("olu", d.resolve("X Bölümü", ["LISANS"])[0])
        self.assertEqual(2, len(d.problems))


class Translate(unittest.TestCase):
    def setUp(self):
        self.v = sozluk.Vocab(VOCAB)
        self.d = sozluk.Dictionary(DICT, self.v)

    def tr(self, rec):
        return sozluk.translate(rec, self.d, now="2026-12-17T10:00:00Z", day="2026-12-17")

    def test_nothing_to_do(self):
        rec = reading([post(departments=["Hemşirelik", "Hukuk Fakültesi"]), post(any_department=True)])
        self.assertIsNone(self.tr(rec))

    def test_translated_names_keep_the_original(self):
        rec = reading([post(departments=["Hemşirelik", "Petrol ve Doğal Gaz Mühendisliği"])])
        new = self.tr(rec)
        p = new["result"]["positions"][0]
        self.assertEqual(["Hemşirelik", "Petrol ve Doğalgaz Mühendisliği"], p["departments"])
        self.assertEqual(["Hemşirelik", "Petrol ve Doğal Gaz Mühendisliği"], p["departments_ilan"])
        self.assertEqual("2026-12-17T10:00:00Z", new["read_at"])
        self.assertEqual({"cevrildi": [{"ilan": "Petrol ve Doğal Gaz Mühendisliği", "telefon": ["Petrol ve Doğalgaz Mühendisliği"]}]}, p["sozluk"])
        self.assertEqual(1, new["sozluk"]["cevrilen_satir"])
        self.assertEqual([], new["sozluk"]["geri_donulen"])
        # Girdi değişmedi; ikinci çeviri bir şey değiştirmez.
        self.assertNotIn("departments_ilan", rec["result"]["positions"][0])
        self.assertIsNone(self.tr(new))

    def test_one_name_becomes_several(self):
        new = self.tr(reading([post(departments=["Sağlık bölümleri"])]))
        self.assertEqual(["Hemşirelik", "Ebelik"], new["result"]["positions"][0]["departments"])

    def test_a_single_name_with_a_comma_is_written_twice(self):
        # Telefon tek kalemi virgülden böler ("Finans" ve "Bankacılık ve Sigortacılık"), iki kalemli liste bölünmez.
        new = self.tr(reading([post(education=["ONLISANS"], kpss_types=["P93"], departments=["Bankacılık programı"])]))
        self.assertEqual(["Finans, Bankacılık ve Sigortacılık", "Finans, Bankacılık ve Sigortacılık"], new["result"]["positions"][0]["departments"])

    def test_slash_names_are_written_one_by_one(self):
        d = sozluk.Dictionary({"girdiler": [entry("LISANS", "İşletme bölümü", karsilik=["İşletme / İşletmecilik"])]}, self.v)
        new = sozluk.translate(reading([post(departments=["İşletme bölümü", "Hukuk"])]), d, now="t", day="2026-12-17")
        self.assertEqual(["İşletme", "İşletmecilik", "Hukuk"], new["result"]["positions"][0]["departments"])

    def test_targets_sharing_a_name_write_it_once(self):
        # "Zootekni/Zooteknik" → ["Zootekni", "Zootekni / Zooteknik"]: telefon listede "Zootekni"yi iki kez göstermesin.
        v = sozluk.Vocab({"bolumler": {"LISANS": ["Zootekni", "Zootekni / Zooteknik", "Hukuk"]}, "lise_alanlari": [], "lise_dallari": {}})
        d = sozluk.Dictionary({"girdiler": [entry("LISANS", "Zootekni/Zooteknik", karsilik=["Zootekni", "Zootekni / Zooteknik"])]}, v)
        new = sozluk.translate(reading([post(departments=["Hukuk", "Zootekni/Zooteknik"])]), d, now="t", day="2026-12-18")
        self.assertEqual(["Hukuk", "Zootekni", "Zooteknik"], new["result"]["positions"][0]["departments"])

    def test_unknown_name_falls_back_for_the_whole_row(self):
        rec = reading([post("A", departments=["Hemşirelik", "Bilinmeyen Bölüm"], department_kpss=[{"department": "Hemşirelik", "kpss_types": ["P3"]}]),
                       post("B", departments=["Hukuk"])])
        new = self.tr(rec)
        a, b = new["result"]["positions"]
        # Ön lisans ve üstü: bölüm listesi boşalır, düzey kalır (telefon "Kısmen – Bölüm şartı okunamadı" der).
        self.assertEqual([], a["departments"])
        self.assertEqual([], a["department_kpss"])
        self.assertFalse(a["any_department"])
        self.assertEqual(["LISANS"], a["education"])
        self.assertEqual(["Hemşirelik", "Bilinmeyen Bölüm"], a["departments_ilan"])
        self.assertEqual([{"department": "Hemşirelik", "kpss_types": ["P3"]}], a["department_kpss_ilan"])
        self.assertEqual({"geri": "bolum", "olu": ["Bilinmeyen Bölüm"]}, a["sozluk"])
        self.assertEqual(["Hukuk"], b["departments"])
        self.assertNotIn("sozluk", b)
        self.assertEqual([0], new["sozluk"]["geri_donulen"])
        self.assertEqual(["Bilinmeyen Bölüm"], new["sozluk"]["olu"])

    def test_fallback_keeps_the_score_types_of_department_kpss(self):
        rec = reading([post(kpss_types=[], departments=["X Bölümü"], department_kpss=[{"department": "X Bölümü", "kpss_types": ["P3", "P13"]},
                                                                                        {"department": "Hukuk", "kpss_types": ["P14"]}]), post("B", any_department=True)])
        p = self.tr(rec)["result"]["positions"][0]
        self.assertEqual(["P3", "P13", "P14"], p["kpss_types"])
        self.assertEqual([], p["kpss_types_ilan"])

    def test_lise_rows_fall_back_on_the_education_level(self):
        rec = reading([post(education=["ORTAOGRETIM", "ONLISANS"], kpss_types=["P94", "P93"], departments=["Muhasebe ve Finansman Alanı", "Uçak Bakım"]),
                       post("B", any_department=True)])
        p = self.tr(rec)["result"]["positions"][0]
        # Lise kabul eden satırda yalnızca bölümü boşaltmak "Tam Uygun"a çevirirdi: öğrenim düzeyi de boşalır.
        self.assertEqual([], p["education"])
        self.assertEqual(["ORTAOGRETIM", "ONLISANS"], p["education_ilan"])
        self.assertEqual([], p["departments"])
        self.assertEqual({"geri": "ogrenim", "olu": ["Uçak Bakım"]}, p["sozluk"])

    def test_department_kpss_is_translated_with_the_list(self):
        rec = reading([post(kpss_types=[], departments=["Petrol ve Doğal Gaz Mühendisliği", "Hukuk"],
                            department_kpss=[{"department": "Petrol ve Doğal Gaz Mühendisliği", "kpss_types": ["P1"]}, {"department": "Hukuk", "kpss_types": ["P14"]}])])
        p = self.tr(rec)["result"]["positions"][0]
        self.assertEqual([{"department": "Petrol ve Doğalgaz Mühendisliği", "kpss_types": ["P1"]}, {"department": "Hukuk", "kpss_types": ["P14"]}], p["department_kpss"])
        self.assertEqual(["Petrol ve Doğalgaz Mühendisliği", "Hukuk"], p["departments"])

    def test_a_grown_dictionary_undoes_the_fallback(self):
        rec = reading([post(education=["ORTAOGRETIM", "LISANS"], kpss_types=["P94"], departments=["Hukuk", "Yeni Ad"]), post("B", any_department=True)])
        fallen = self.tr(rec)
        self.assertEqual([], fallen["result"]["positions"][0]["education"])
        grown = copy.deepcopy(DICT)
        grown["girdiler"].append(entry("LISANS", "Yeni Ad", karsilik=["Hukuk"]))
        back = sozluk.translate(fallen, sozluk.Dictionary(grown, self.v), now="2026-12-18T10:00:00Z", day="2026-12-18")
        p = back["result"]["positions"][0]
        self.assertEqual(["ORTAOGRETIM", "LISANS"], p["education"])
        self.assertEqual(["Hukuk"], p["departments"])
        self.assertEqual(["Hukuk", "Yeni Ad"], p["departments_ilan"])
        self.assertNotIn("education_ilan", p)
        self.assertEqual({"cevrildi": [{"ilan": "Yeni Ad", "telefon": ["Hukuk"]}]}, p["sozluk"])
        # Sözlükten çıkarılan çeviri de geri alınır: okuma ilk haline döner.
        plain = sozluk.translate(back, sozluk.Dictionary({"girdiler": [entry("LISANS", "Yeni Ad", oldugu_gibi=True)]}, self.v), now="x", day="d")
        q = plain["result"]["positions"][0]
        self.assertEqual(["Hukuk", "Yeni Ad"], q["departments"])
        for k in ("departments_ilan", "education_ilan", "sozluk"):
            self.assertNotIn(k, q)
        self.assertNotIn("sozluk", plain)

    def test_no_safe_fallback_leaves_the_row_as_read_and_marks_it(self):
        # Tek kadrolu okuma: bölüm listesi boşalırsa telefon ilanın genel cümlelerinden bölüm okur (yayındaki motorla ölçüldü).
        one = reading([post(departments=["Hemşirelik", "Bilinmeyen Bölüm"])])
        new = self.tr(one)
        p = new["result"]["positions"][0]
        self.assertEqual(["Hemşirelik", "Bilinmeyen Bölüm"], p["departments"])
        self.assertNotIn("departments_ilan", p)
        self.assertEqual({"yapilamadi": "tek-kadro", "olu": ["Bilinmeyen Bölüm"]}, p["sozluk"])
        self.assertEqual([0], new["sozluk"]["yapilamadi"])
        self.assertEqual([], new["sozluk"]["geri_donulen"])
        self.assertEqual([(0, p)], sozluk.fallback_rows(new))
        self.assertIsNone(self.tr(new))
        # Lise satırları: düzeyi kalan başka kadro yoksa (hepsi geri dönecekse) telefon ilanın düzeyini okur.
        both = reading([post("A", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=["Uçak Bakım", "Muhasebe ve Finansman"]),
                        post("B", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=["Gemi Yapımı", "Muhasebe ve Finansman"])])
        posts = self.tr(both)["result"]["positions"]
        self.assertEqual([{"yapilamadi": "duzeysiz", "olu": ["Uçak Bakım"]}, {"yapilamadi": "duzeysiz", "olu": ["Gemi Yapımı"]}], [q["sozluk"] for q in posts])
        self.assertEqual([["ORTAOGRETIM"], ["ORTAOGRETIM"]], [q["education"] for q in posts])
        # Bölüm listesi boşalan (lise almayan) satır kendi düzeyini tutar: lise satırına yeter.
        mixed = reading([post("A", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=["Uçak Bakım"]),
                         post("B", departments=["Bilinmeyen Bölüm"])])
        posts = self.tr(mixed)["result"]["positions"]
        self.assertEqual(["ogrenim", "bolum"], [q["sozluk"]["geri"] for q in posts])

    def test_lise_items_count_only_for_lise(self):
        # "… ALANI" kalemini telefon lise kabul eden satırda yalnızca lise mezununa uygular: lisans adıyla karşılanmaz.
        d = sozluk.Dictionary({"girdiler": [entry("LISANS", "HEMŞİRELİK ALANI", oldugu_gibi=True)]}, self.v)
        self.assertEqual("olu", d.resolve("HEMŞİRELİK ALANI", ["ORTAOGRETIM", "LISANS"])[0])
        # Telefon ALANI yazılı kalemi ön lisans ve üstü mezununa hiç uygulamaz (EligibilityAnalyzer.department, liseAlan).
        self.assertEqual("olu", d.resolve("HEMŞİRELİK ALANI", ["LISANS"])[0])
        self.assertEqual("yazildigi_gibi", self.d.resolve("MUHASEBE VE FİNANSMAN ALANI", ["ORTAOGRETIM", "LISANS"])[0])

    def test_lise_lines_follow_the_engine(self):
        # Birden çok kalemli listede ayraçlı / ALANI yazılı kalem varsa lise şartı yalnızca onlardır (Jandarma ve TCDD okumaları).
        items = ["Muhasebe ve Finansman", "Elektrik-Elektronik Teknolojisi (Bobinaj)", "Adalet"]
        self.assertEqual({"Elektrik-Elektronik Teknolojisi (Bobinaj)"}, sozluk.lise_lines(items, ["ORTAOGRETIM", "ONLISANS"]))
        self.assertEqual({"Muhasebe ve Finansman", "Adalet"}, sozluk.lise_lines(["Muhasebe ve Finansman", "Adalet"], ["ORTAOGRETIM", "ONLISANS"]))
        self.assertEqual(set(), sozluk.lise_lines(["Muhasebe ve Finansman"], ["ORTAOGRETIM", "ONLISANS"]))
        self.assertEqual({"Muhasebe ve Finansman"}, sozluk.lise_lines(["Muhasebe ve Finansman"], ["ORTAOGRETIM"]))
        self.assertEqual({"Meslek lisesi Muhasebe"}, sozluk.lise_lines(["Meslek lisesi Muhasebe"], ["ORTAOGRETIM", "ONLISANS"]))
        self.assertEqual(set(), sozluk.lise_lines(["Herhangi bir alan", "Muhasebe ve Finansman"], ["LISANS"]))
        # Satırda lise şartı sayılmayan lise alanı adı ölüdür: telefon o alanın mezununa bakmaz.
        rec = reading([post("A", education=["ORTAOGRETIM", "ONLISANS"], kpss_types=["P94", "P93"],
                            departments=["Muhasebe ve Finansman", "Elektrik-Elektronik Teknolojisi (Bobinaj)", "Adalet"]),
                       post("B", any_department=True)])
        p = self.tr(rec)["result"]["positions"][0]
        self.assertEqual({"geri": "ogrenim", "olu": ["Muhasebe ve Finansman"]}, p["sozluk"])
        # Aynı kalemler ayraçsız: hepsi lise şartı, hepsi tutar, okuma değişmez.
        plain = reading([post("A", education=["ORTAOGRETIM", "ONLISANS"], kpss_types=["P94", "P93"],
                              departments=["Muhasebe ve Finansman", "Elektrik-Elektronik Teknolojisi", "Adalet"]), post("B", any_department=True)])
        self.assertIsNone(self.tr(plain))

    def test_a_name_kept_at_one_level_and_translated_at_another(self):
        # "Büro Yönetimi ve Yönetici Asistanlığı" ön lisansta olduğu gibi tutar; lisedeki karşılığı yanına yazılır.
        d = sozluk.Dictionary({"girdiler": DICT["girdiler"] + [entry("LISE", "Adalet", karsilik=["Büro Yönetimi ve Yönetici Asistanlığı"])]}, self.v)
        self.assertEqual(("cevir", ["Adalet", "Büro Yönetimi ve Yönetici Asistanlığı"]), d.resolve("Adalet", ["ORTAOGRETIM", "ONLISANS"]))
        # Satırda lise şartı sayılmayan adın lise karşılığı yine yazılır (çıktısı lise şartı olur mu, resolve_post bakar).
        d2 = sozluk.Dictionary({"girdiler": [entry("LISE", "Muhasebe ve Finansman Alanı ve dallarının herhangi biri", karsilik=["Muhasebe ve Finansman"])]}, self.v)
        rec = reading([post("A", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=["Muhasebe ve Finansman Alanı ve dallarının herhangi biri"]),
                       post("B", any_department=True)])
        p = sozluk.translate(rec, d2, now="t", day="2026-12-17")["result"]["positions"][0]
        self.assertEqual(["Muhasebe ve Finansman"], p["departments"])
        self.assertIn("cevrildi", p["sozluk"])

    def test_a_translation_must_hold_in_its_own_list(self):
        # Çeviri ayraçlı bir dal yazarsa listedeki ayraçsız lise alanı lise şartı olmaktan çıkar: o zaman çevrilmez, geri dönülür.
        d = sozluk.Dictionary({"girdiler": DICT["girdiler"] + [entry("LISE", "Bobinajcılık", karsilik=["Elektrik-Elektronik Teknolojisi (Bobinaj)"])]}, self.v)
        rec = reading([post("A", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=["Muhasebe ve Finansman", "Bobinajcılık"]),
                       post("B", any_department=True)])
        p = sozluk.translate(rec, d, now="t", day="2026-12-17")["result"]["positions"][0]
        self.assertEqual("ogrenim", p["sozluk"]["geri"])
        self.assertEqual(["Muhasebe ve Finansman"], p["sozluk"]["olu"])
        # Tek başına dal: çevrilir.
        rec = reading([post("A", education=["ORTAOGRETIM"], kpss_types=["P94"], departments=["Bobinajcılık"]), post("B", any_department=True)])
        p = sozluk.translate(rec, d, now="t", day="2026-12-17")["result"]["positions"][0]
        self.assertEqual(["Elektrik-Elektronik Teknolojisi (Bobinaj)"], p["departments"])

    def test_unknown_documents_get_the_phones_own_warning(self):
        line = "Belge: Sağlık Bakanlığınca Klinik Psikolog olarak tescil belgesi"
        d = sozluk.Dictionary({"girdiler": DICT["girdiler"] + [{"grup": "BELGE", "ilan": line, "geri": True}]}, self.v)
        rec = reading([post(departments=["Hemşirelik"], other_conditions=["Vardiyalı çalışmak", line])])
        new = sozluk.translate(rec, d, now="t", day="2026-12-17")
        p = new["result"]["positions"][0]
        self.assertEqual(["Vardiyalı çalışmak", line, sozluk.BELGE_GERI], p["other_conditions"])
        self.assertEqual(["Vardiyalı çalışmak", line], p["other_conditions_ilan"])
        self.assertEqual({"belge": [line]}, p["sozluk"])
        self.assertEqual([0], new["sozluk"]["belge"])
        self.assertEqual([], sozluk.fallback_rows(new))
        self.assertIsNone(sozluk.translate(new, d, now="t2", day="2026-12-18"))

    def test_left_alone(self):
        dead = [post(departments=["Bilinmeyen Bölüm"])]
        for rec in (reading(dead, korunsun=True), reading(dead, denetim_tamam=True),
                    reading(dead, result={"academic": True, "positions": dead}), {"id": "x"}, reading([post(any_department=True, departments=["Bilinmeyen Bölüm"])])):
            self.assertIsNone(self.tr(rec), rec)

    def test_switch(self):
        old = sozluk.SOZLUK
        sozluk.SOZLUK = False
        try:
            self.assertIsNone(self.tr(reading([post(departments=["Bilinmeyen Bölüm"])])))
        finally:
            sozluk.SOZLUK = old


class Wording(unittest.TestCase):
    """karsilik_yazim (2. tur): yalnızca fakülte olabilen ad ("İktisadi ve İdari Bilimler", "Fakültesi" yazılmamış), motorun kendi
    fakülte yoluyla kabul ettiği yazıma çevrilir. Girdi, motorun kabulünün sınandığı telefon sözlüğüne (parmak izi) bağlıdır."""

    FP = "parmak-1"

    def setUp(self):
        self.v = sozluk.Vocab(dict(VOCAB, parmak_izi=self.FP))

    def dic(self, *extra):
        return sozluk.Dictionary({"surum": 1, "girdiler": [
            entry("LISANS", "İktisadi ve İdari Bilimler Fakültesi", oldugu_gibi=True)] + list(extra)}, self.v)

    def iibf(self, fp=None, target="İktisadi ve İdari Bilimler Fakültesi"):
        return entry("LISANS", "İktisadi ve İdari Bilimler", karsilik_yazim=[target], parmak_izi=fp or self.FP)

    def test_a_faculty_name_is_written_as_the_engines_faculty_wording(self):
        d = self.dic(self.iibf())
        self.assertEqual([], d.problems)
        self.assertEqual(("cevir", ["İktisadi ve İdari Bilimler Fakültesi"]), d.resolve("İktisadi ve İdari Bilimler", ["LISANS"]))
        # Şapkalı yazım aynı anahtardır.
        self.assertEqual(("cevir", ["İktisadi ve İdari Bilimler Fakültesi"]), d.resolve("İktisadî ve İdarî Bilimler", ["LISANS"]))
        rec = reading([post(departments=["Hukuk", "İşletme", "İktisadi ve İdari Bilimler"])])
        new = sozluk.translate(rec, d, now="2026-12-18T00:00:00Z", day="2026-12-18")
        p = new["result"]["positions"][0]
        self.assertEqual(["Hukuk", "İşletme", "İktisadi ve İdari Bilimler Fakültesi"], p["departments"])
        self.assertEqual(["Hukuk", "İşletme", "İktisadi ve İdari Bilimler"], p["departments_ilan"])
        self.assertEqual([{"ilan": "İktisadi ve İdari Bilimler", "telefon": ["İktisadi ve İdari Bilimler Fakültesi"]}], p["sozluk"]["cevrildi"])
        self.assertNotIn("yapilamadi", new["sozluk"])
        self.assertIsNone(sozluk.translate(new, d))  # ikinci tur hiçbir şey değiştirmez

    def test_a_wording_proven_on_another_vocabulary_is_not_used(self):
        d = self.dic(self.iibf(fp="parmak-eski"))
        self.assertTrue(any("parmak" in p for p in d.problems), d.problems)
        self.assertEqual("olu", d.resolve("İktisadi ve İdari Bilimler", ["LISANS"])[0])
        new = sozluk.translate(reading([post(departments=["Hukuk", "İktisadi ve İdari Bilimler"])]), d, now="t", day="2026-12-18")
        self.assertEqual("tek-kadro", new["result"]["positions"][0]["sozluk"]["yapilamadi"])

    def test_a_vocabulary_without_a_fingerprint_takes_no_wording(self):
        d = sozluk.Dictionary({"girdiler": [entry("LISANS", "İktisadi ve İdari Bilimler Fakültesi", oldugu_gibi=True), self.iibf()]},
                              sozluk.Vocab(VOCAB))
        self.assertEqual("olu", d.resolve("İktisadi ve İdari Bilimler", ["LISANS"])[0])
        self.assertTrue(d.problems)

    def test_a_wording_the_engine_was_not_shown_to_accept_is_not_used(self):
        d = self.dic(self.iibf(target="Uydurma Bilimler Fakültesi"))
        self.assertTrue(any("Uydurma" in p for p in d.problems), d.problems)
        self.assertEqual("olu", d.resolve("İktisadi ve İdari Bilimler", ["LISANS"])[0])
        # Motorun kabul ettiği yazım listeden sonra gelse de sayılır (girdilerin sırası fark etmez).
        d2 = sozluk.Dictionary({"girdiler": [self.iibf(), entry("LISANS", "İktisadi ve İdari Bilimler Fakültesi", oldugu_gibi=True)]}, self.v)
        self.assertEqual([], d2.problems)
        # Telefonun kendi kelimesi de kabul edilmiş yazımdır.
        d3 = self.dic(entry("LISANS", "Hukuk Fak.", karsilik_yazim=["Hukuk"], parmak_izi=self.FP))
        self.assertEqual(("cevir", ["Hukuk"]), d3.resolve("Hukuk Fak.", ["LISANS"]))

    def test_the_wording_is_not_a_lise_or_other_level_word(self):
        d = self.dic(self.iibf())
        # Yalnızca girdinin düzeyinde: ön lisans satırında aynı ad ölü kalır.
        self.assertEqual("olu", d.resolve("İktisadi ve İdari Bilimler", ["ONLISANS"])[0])


class Installed(unittest.TestCase):
    """yapay_zeka/sozluk/ altındaki gerçek dosyalar: telefonun sözlüğü ve eş anlamlar birbirini tutuyor."""

    def test_the_dictionary_fits_the_phone_vocabulary(self):
        d, why = sozluk.load()
        self.assertIsNone(why)
        self.assertEqual([], d.problems)  # her karşılık telefonun sözlüğünde var
        vocab = json.loads(sozluk.VOCAB_FILE.read_text(encoding="utf-8"))
        data = json.loads(sozluk.DICT_FILE.read_text(encoding="utf-8"))
        self.assertEqual(vocab["parmak_izi"], data["telefon_sozlugu"], "es-anlam.json başka bir telefon sözlüğüyle yapılmış")
        self.assertGreater(len(vocab["bolumler"]["LISANS"]), 500)
        self.assertGreater(len(vocab["lise_alanlari"]), 50)
        for e in data["girdiler"]:
            self.assertIn(e["grup"], sozluk.GROUPS + ("BELGE",))
            self.assertTrue(e.get("kaynak"), e["ilan"])
            self.assertEqual(1, sum(1 for k in ("karsilik", "karsilik_yazim", "oldugu_gibi", "belirsiz", "geri") if e.get(k)), e["ilan"])
            if e.get("karsilik_yazim"):
                self.assertEqual(vocab["parmak_izi"], e["parmak_izi"], e["ilan"])
            if e.get("karsilik_yazim") or (e.get("karsilik") and str(e["kaynak"][0].get("yol", "")).startswith("elle")):
                self.assertTrue(e.get("not"), e["ilan"])  # elle yazılan her çevirinin gerekçesi yazılı


class Files(unittest.TestCase):
    """sweep: ai/ilan'daki okumalar yerinde çevrilir, ai/liste.json yeni read_at'lerle."""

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

    def put(self, rec):
        (okuyucu.RESULTS / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")

    def test_sweep_writes_only_what_changes_and_twice_is_once(self):
        self.put(reading([post(departments=["Hemşirelik"])], lid="a"))
        self.put(reading([post(departments=["Petrol ve Doğal Gaz Mühendisliği", "Hukuk"])], lid="b"))
        self.put(reading([post(departments=["Bilinmeyen"])], lid="c", korunsun=True))
        (okuyucu.RESULTS / "d.json").write_text("{bozuk", encoding="utf-8")
        before = {f.name: f.read_bytes() for f in okuyucu.RESULTS.iterdir()}
        changed = sozluk.sweep()
        self.assertEqual(["b"], changed)
        after = {f.name: f.read_bytes() for f in okuyucu.RESULTS.iterdir()}
        self.assertEqual({k for k in before if before[k] != after[k]}, {"b.json"})
        self.assertEqual([], sozluk.sweep())
        self.assertEqual(after, {f.name: f.read_bytes() for f in okuyucu.RESULTS.iterdir()})
        # Kuru çalıştırma yazmaz.
        self.put(reading([post(departments=["Petrol ve Doğal Gaz Mühendisliği"])], lid="e"))
        self.assertEqual(["e"], sozluk.sweep(dry=True))
        self.assertNotIn("departments_ilan", json.loads((okuyucu.RESULTS / "e.json").read_text(encoding="utf-8"))["result"]["positions"][0])

    def test_the_reader_and_the_auditor_run_it_and_refresh_the_list(self):
        self.put(reading([post(departments=["Petrol ve Doğal Gaz Mühendisliği", "Hukuk"])], lid="b"))
        state = {"pending": [], "attempts": {}, "spent": {}, "listings": {}}
        self.assertEqual(["b"], okuyucu.dictionary_pass(state))
        index = json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"]
        self.assertEqual(json.loads((okuyucu.RESULTS / "b.json").read_text(encoding="utf-8"))["read_at"], index["b"])
        self.assertNotEqual("2026-12-01T08:00:00Z", index["b"])
        self.assertEqual([], denetim.dictionary_pass(False))
        self.put(reading([post(departments=["Petrol ve Doğal Gaz Mühendisliği"])], lid="c"))
        self.assertEqual(["c"], denetim.dictionary_pass(True))
        self.assertNotIn("c", json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"])
        self.assertEqual(["c"], denetim.dictionary_pass(False))
        self.assertIn("c", json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"])
        # Canlı yolda: okuyucu run'dan sonra, denetim run'dan önce ve sonra.
        import inspect
        self.assertIn("dictionary_pass(state)", inspect.getsource(okuyucu.read_and_publish))
        src = inspect.getsource(denetim.main)
        self.assertLess(src.index("dictionary_pass(a.kuru)"), src.index("run(dry="))
        self.assertLess(src.index("run(dry="), src.index("dictionary_pass(False)"))

    def test_missing_or_broken_files_change_nothing(self):
        self.put(reading([post(departments=["Bilinmeyen"])], lid="a"))
        sozluk.DICT_FILE.write_text("{bozuk", encoding="utf-8")
        self.assertEqual([], sozluk.sweep())
        sozluk.DICT_FILE.unlink()
        sozluk.VOCAB_FILE.unlink()
        self.assertEqual([], sozluk.sweep())


class Audit(unittest.TestCase):
    """Denetim: geri dönülen satır uyarı olur ve ilan çözülemeyenler listesine bir kez girer."""

    def test_rule_flag_when_no_safe_fallback(self):
        rec = reading([post("A", departments=["Bilinmeyen Bölüm"], sozluk={"yapilamadi": "tek-kadro", "olu": ["Bilinmeyen Bölüm"]})])
        flags = [f for f in denetim.rule_flags(rec) if f["code"] == "sozluk"]
        self.assertEqual(1, len(flags))
        self.assertIn("olduğu gibi bırakıldı", flags[0]["text"])

    def test_rule_flag(self):
        rec = reading([post("A", departments=[], departments_ilan=["Bilinmeyen Bölüm"], sozluk={"geri": "bolum", "olu": ["Bilinmeyen Bölüm"]}),
                       post("B", departments=["Hukuk"])])
        flags = [f for f in denetim.rule_flags(rec) if f["code"] == "sozluk"]
        self.assertEqual(1, len(flags))
        self.assertEqual(denetim.WARNING, flags[0]["level"])
        self.assertIn("Bilinmeyen Bölüm", flags[0]["text"])
        self.assertEqual([], [f for f in denetim.rule_flags(reading([post(departments=["Hukuk"])])) if f["code"] == "sozluk"])


from test_denetim import TODAY, Rig  # noqa: E402


class AuditRun(Rig):
    def fallen(self, read_at="2026-12-01T08:00:00Z"):
        return reading([post("A", departments=[], departments_ilan=["Bilinmeyen Bölüm"], sozluk={"geri": "bolum", "olu": ["Bilinmeyen Bölüm"]})],
                       lid="g1", read_at=read_at, range="14 Aralık - 28 Aralık")

    def test_a_fallback_is_listed_once_and_leaves_when_translated(self):
        self.put(self.fallen())
        self.run_audit()
        rows = self.report()
        self.assertEqual(["g1"], [u["id"] for u in rows])
        self.assertIn("Bilinmeyen Bölüm", " ".join(rows[0]["flags"]))
        self.assertIn("sözlük", rows[0]["why"])
        first = rows[0]["first_seen"]
        self.assertEqual([], self.calls)  # düzeltme çağrısı yok: Claude ilanın kelimesini değiştiremez
        before = denetim.report_path().read_bytes()
        self.run_audit()
        self.assertEqual(before, denetim.report_path().read_bytes())
        # Sözlük büyüdü, okuma çevrildi (yeni read_at, işaret yok): listeden düşer.
        rec = reading([post("A", departments=["Hukuk"], departments_ilan=["Bilinmeyen Bölüm"], sozluk={"cevrildi": []})], lid="g1",
                      read_at="2026-12-02T08:00:00Z", range="14 Aralık - 28 Aralık")
        self.put(rec)
        self.run_audit()
        self.assertEqual([], self.report())
        self.assertTrue(first)

    def test_the_engine_judges_what_the_reader_read(self):
        # Motor denetimi okuyucunun okuduğunu denetler: geri dönüşle boşalan satır motorun adayını şaşırtıp (düzeysiz satıra
        # "Lisans" adayı) düzeltme çağrısı açtırmaz. Motora giden dosyada satır ilandaki haliyle durur.
        seen = []

        def engine(files):
            out = {}
            for f in files:
                rec = json.loads(Path(f).read_text(encoding="utf-8"))
                seen.append(rec)
                empty = [p for p in rec["result"]["positions"] if not p.get("education")]
                out[Path(f).stem] = {"suspicious": bool(empty), "rows": [
                    {"flagged": True, "title": p["title"], "tier": "Uygun Değil", "candidate": "Lisans", "blockers": [], "warnings": []} for p in empty]}
            return out

        rec = reading([post("A", education=[], education_ilan=["ORTAOGRETIM"], departments=[], departments_ilan=["Bilinmeyen Alan"],
                            sozluk={"geri": "ogrenim", "olu": ["Bilinmeyen Alan"]}), post("B", any_department=True)],
                      lid="g1", read_at="2026-12-01T08:00:00Z", range="14 Aralık - 28 Aralık", sozluk={"tarih": "2026-12-17", "geri_donulen": [0]})
        self.put(rec)
        denetim.run(today=TODAY, engine=engine, fetch=lambda rec: (b"%PDF-1.4", []), client_factory=lambda: object(), call=self.call)
        self.assertEqual([], self.calls)
        self.assertEqual(["ORTAOGRETIM"], seen[0]["result"]["positions"][0]["education"])
        self.assertEqual(["Bilinmeyen Alan"], seen[0]["result"]["positions"][0]["departments"])
        self.assertNotIn("sozluk", seen[0])
        self.assertEqual(["g1"], [u["id"] for u in self.report()])  # sözlük uyarısı yine listede
        # ai/ilan'daki dosya çevrilmiş haliyle kalır.
        self.assertEqual([], self.get("g1")["result"]["positions"][0]["education"])

    def test_a_correction_starts_from_what_the_reader_read(self):
        # Başka bir hatası olan çevrilmiş okuma düzeltmeye ilandaki yazımıyla gider.
        rec = reading([post("A BOZUK", departments=["Hukuk"], departments_ilan=["Hukuk Fakültesi"], sozluk={"cevrildi": [{"ilan": "Hukuk Fakültesi", "telefon": ["Hukuk"]}]})],
                      lid="g2", read_at="2026-12-01T08:00:00Z", range="14 Aralık - 28 Aralık", sozluk={"tarih": "2026-12-17", "cevrilen_satir": 1})
        self.put(rec)
        self.answer = None
        try:
            self.run_audit()
        except Exception:  # noqa: BLE001 - sahte yanıt boş: yalnızca giden istek sınanır
            pass
        self.assertEqual(1, len(self.calls))
        sent = json.dumps(self.calls[0], ensure_ascii=False)
        self.assertIn("Hukuk Fakültesi", sent)
        self.assertNotIn("departments_ilan", sent)
        self.assertNotIn("cevrildi", sent)

    def test_a_translation_does_not_renew_the_correction_right(self):
        # Çeviri yeni read_at yazar (telefonlar yeniden indirsin) ama okuma aynı okumadır: düzeltme hakkı okuyucunun read_at'iyle
        # sayılır, çeviri hakkı yenilemez.
        rec = reading([post("A BOZUK", departments=["Hukuk Fakültesi"])], lid="g3", read_at="2026-12-01T08:00:00Z", range="14 Aralık - 28 Aralık")
        d = sozluk.Dictionary({"girdiler": [entry("LISANS", "Hukuk Fakültesi", karsilik=["Hukuk"])]}, sozluk.Vocab(VOCAB))
        new = sozluk.translate(rec, d, now="2026-12-17T10:00:00Z", day="2026-12-17")
        self.assertEqual("2026-12-01T08:00:00Z", new["okuyucu_read_at"])
        self.assertEqual("2026-12-17T10:00:00Z", new["read_at"])
        again = sozluk.translate(dict(new, result=dict(new["result"], positions=[dict(new["result"]["positions"][0], departments=["Hukuk Fakültesi"])])), d,
                                 now="2026-12-18T10:00:00Z", day="2026-12-18")
        self.assertEqual("2026-12-01T08:00:00Z", again["okuyucu_read_at"])  # ilk okumanınki kalır
        state = denetim.load_audit_state()
        state["attempts"]["g3|2026-12-01T08:00:00Z"] = {"at": "x", "sonuc": "reddedildi", "usd": 0.5}
        state["by_id"]["g3"] = 1
        denetim.save_audit_state(state)
        self.put(new)
        self.run_audit()
        self.assertEqual([], self.calls)

    def test_dry_run_writes_nothing(self):
        self.put(self.fallen())
        self.run_audit(dry=True, everything=True)
        self.assertFalse(denetim.report_path().exists())


class GeriDonusKapali(unittest.TestCase):
    """2026-12-18: geri dönüş kapalıyken çevrilemeyen satır ilanda yazdığı gibi kalır; çözülen satır yine çevrilir."""

    def setUp(self):
        self.addCleanup(setattr, sozluk, "GERI_DONUS", sozluk.GERI_DONUS)
        sozluk.GERI_DONUS = False
        self.v = sozluk.Vocab(VOCAB)
        self.d = sozluk.Dictionary({"girdiler": [entry("LISANS", "Hukuk Fakültesi", karsilik=["Hukuk"])]}, self.v)

    def test_olu_adli_satir_oldugu_gibi_kalir(self):
        rec = reading([post("A", departments=["Hemşirelik", "Bilinmeyen Bölüm"]), post("B", departments=["Ebelik"])])
        new = sozluk.translate(rec, self.d, now="2026-12-18T05:00:00Z", day="2026-12-18")
        p = new["result"]["positions"][0]
        self.assertEqual(["Hemşirelik", "Bilinmeyen Bölüm"], p["departments"])
        self.assertEqual(["LISANS"], p["education"])
        self.assertNotIn("departments_ilan", p)
        self.assertEqual({"yapilamadi": "kapali", "olu": ["Bilinmeyen Bölüm"]}, p["sozluk"])
        self.assertEqual([], new["sozluk"]["geri_donulen"])

    def test_cozulen_satir_yine_cevrilir(self):
        rec = reading([post("A", departments=["Hukuk Fakültesi"]), post("B", departments=["Bilinmeyen Bölüm"])])
        new = sozluk.translate(rec, self.d, now="2026-12-18T05:00:00Z", day="2026-12-18")
        a, b = new["result"]["positions"]
        self.assertEqual(["Hukuk"], a["departments"])
        self.assertEqual(["Hukuk Fakültesi"], a["departments_ilan"])
        self.assertEqual(["Bilinmeyen Bölüm"], b["departments"])

    def test_dusmus_okuma_ilandaki_haline_doner(self):
        rec = reading([post("A", departments=["Hemşirelik", "Bilinmeyen Bölüm"]), post("B", departments=["Ebelik"])])
        sozluk.GERI_DONUS = True
        fallen = sozluk.translate(rec, self.d, now="2026-12-18T04:45:00Z", day="2026-12-18")
        self.assertEqual([], fallen["result"]["positions"][0]["departments"])
        sozluk.GERI_DONUS = False
        back = sozluk.translate(fallen, self.d, now="2026-12-18T05:00:00Z", day="2026-12-18")
        p = back["result"]["positions"][0]
        self.assertEqual(["Hemşirelik", "Bilinmeyen Bölüm"], p["departments"])
        self.assertNotIn("departments_ilan", p)
        self.assertEqual("2026-12-18T05:00:00Z", back["read_at"])

    def test_korunan_okumada_yalnizca_cevrilen_ad_degisir(self):
        """2026-12-18: korunan (elle yazılmış) okumada sözlükteki ad çevrilir; işaret, geri dönüş ve belge cümlesi eklenmez."""
        line = "Bilinmeyen bir belge sahibi olmak"
        d = sozluk.Dictionary({"girdiler": [entry("LISANS", "Hukuk Fakültesi", karsilik=["Hukuk"]), {"grup": "BELGE", "ilan": line, "geri": True}]}, self.v)
        posts = [post("A", departments=["Hukuk Fakültesi", "Bilinmeyen Bölüm"]), post("B", departments=["Bilinmeyen Bölüm"], other_conditions=[line]),
                 post("C", departments=["Hukuk Fakültesi"])]
        for flag in ("korunsun", "denetim_tamam"):
            for fallback in (False, True):
                sozluk.GERI_DONUS = fallback
                rec = reading(posts, **{flag: True})
                new = sozluk.translate(rec, d, now="2026-12-18T19:00:00Z", day="2026-12-18")
                a, b, c = new["result"]["positions"]
                self.assertEqual(["Hukuk", "Bilinmeyen Bölüm"], a["departments"])
                self.assertEqual(["Hukuk Fakültesi", "Bilinmeyen Bölüm"], a["departments_ilan"])
                self.assertEqual({"cevrildi": [{"ilan": "Hukuk Fakültesi", "telefon": ["Hukuk"]}]}, a["sozluk"])
                self.assertEqual(posts[1], b)  # çevrilemeyen satır elle yazıldığı gibi: işaret yok, belge cümlesi yok, boşaltma yok
                self.assertEqual(["Hukuk"], c["departments"])
                self.assertTrue(new[flag])
                self.assertEqual(2, new["sozluk"]["cevrilen_satir"])
                self.assertNotIn("yapilamadi", new["sozluk"])
                self.assertEqual("2026-12-01T08:00:00Z", new["okuyucu_read_at"])
                self.assertIsNone(sozluk.translate(new, d, now="2026-12-18T19:15:00Z", day="2026-12-18"))
                # Sözlükten girdi çıkınca ilandaki hale döner.
                back = sozluk.translate(new, sozluk.Dictionary({"girdiler": []}, self.v), now="2026-12-18T19:30:00Z", day="2026-12-18")
                self.assertEqual(posts, back["result"]["positions"])
                self.assertNotIn("sozluk", back)

    def test_korunan_okumada_cevrilecek_ad_yoksa_dokunulmaz(self):
        for fallback in (False, True):
            sozluk.GERI_DONUS = fallback
            rec = reading([post("A", departments=["Bilinmeyen Bölüm"]), post("B", departments=["Hemşirelik"])], korunsun=True)
            self.assertIsNone(sozluk.translate(rec, self.d, now="2026-12-18T19:00:00Z", day="2026-12-18"))

    def test_olu_adin_yanindaki_ad_yine_cevrilir(self):
        """2026-12-18: ölü adı olan satırda çözülen ad çevrilir, ölü ad yazıldığı gibi kalır (o ad zaten kimseyle eşleşmiyor)."""
        rec = reading([post("A", departments=["Hukuk Fakültesi", "Bilinmeyen Bölüm", "Hemşirelik"]), post("B", departments=["Ebelik"])])
        new = sozluk.translate(rec, self.d, now="2026-12-18T19:00:00Z", day="2026-12-18")
        p = new["result"]["positions"][0]
        self.assertEqual(["Hukuk", "Bilinmeyen Bölüm", "Hemşirelik"], p["departments"])
        self.assertEqual(["Hukuk Fakültesi", "Bilinmeyen Bölüm", "Hemşirelik"], p["departments_ilan"])
        self.assertEqual("kapali", p["sozluk"]["yapilamadi"])
        self.assertEqual(["Bilinmeyen Bölüm"], p["sozluk"]["olu"])
        self.assertEqual([{"ilan": "Hukuk Fakültesi", "telefon": ["Hukuk"]}], p["sozluk"]["cevrildi"])
        self.assertEqual([0], new["sozluk"]["yapilamadi"])
        # İkinci çalıştırma hiçbir şeyi değiştirmez; ilandaki hal geri kurulabilir.
        self.assertIsNone(sozluk.translate(new, self.d, now="2026-12-18T19:15:00Z", day="2026-12-18"))
        self.assertEqual(["Hukuk Fakültesi", "Bilinmeyen Bölüm", "Hemşirelik"], sozluk.restore(p)["departments"])

    def test_lise_sartini_bozan_kismi_ceviri_yapilmaz(self):
        """Çevrilen ad yeni listede lise şartı sayılmayacaksa (listede ayraçlı kalem var: telefon yalnızca onu lise şartı sayar)
        satıra dokunulmaz (Tarım ve Orman 9cf48ec7, 14. satır)."""
        d = sozluk.Dictionary({"girdiler": [entry("LISE", "Muhasebe ve Finansman Alanı ve Dalları", karsilik=["Muhasebe ve Finansman"])]}, self.v)
        deps = ["Muhasebe ve Finansman Alanı ve Dalları", "Elektrik-Elektronik Teknolojisi (Bobinaj)", "Bilinmeyen Alanı - Bilinmeyen Dalı"]
        rec = reading([post("A", education=["ORTAOGRETIM"], departments=list(deps)), post("B", departments=["Ebelik"])])
        new = sozluk.translate(rec, d, now="2026-12-18T19:00:00Z", day="2026-12-18")
        p = new["result"]["positions"][0]
        self.assertEqual(deps, p["departments"])
        self.assertNotIn("departments_ilan", p)
        self.assertEqual({"yapilamadi": "kapali", "olu": ["Bilinmeyen Alanı - Bilinmeyen Dalı"]}, p["sozluk"])


class Ikizler(unittest.TestCase):
    """Aynı programın telefondaki iki yazılışı (ikiz-adlar.json, 2026-12-22): biri geçerse öbürü de yazılır."""

    T = {("LISANS", sozluk.listed_name("Grafik Tasarım")): ["Grafik Tasarımı"], ("LISANS", sozluk.listed_name("Grafik Tasarımı")): ["Grafik Tasarım"]}

    def test_the_other_spelling_is_added_and_the_original_kept(self):
        q = sozluk.with_twins(post(departments=["Hukuk", "GRAFİK TASARIMI"]), self.T)
        self.assertEqual(q["departments"], ["Hukuk", "GRAFİK TASARIMI", "Grafik Tasarım"])
        self.assertEqual(q["departments_ilan"], ["Hukuk", "GRAFİK TASARIMI"])
        self.assertEqual(sozluk.restore(q), post(departments=["Hukuk", "GRAFİK TASARIMI"]))

    def test_score_types_go_with_the_name(self):
        q = sozluk.with_twins(post(departments=["Grafik Tasarım"], department_kpss=[{"department": "Grafik Tasarım", "kpss_types": ["P3"]}]), self.T)
        self.assertEqual([e["department"] for e in q["department_kpss"]], ["Grafik Tasarım", "Grafik Tasarımı"])

    def test_nothing_to_add(self):
        for p in (post(departments=["Hukuk"]), post(departments=["Grafik Tasarım", "Grafik Tasarımı"]), post(any_department=True),
                  post(departments=["Grafik Tasarımı"], education=["ONLISANS"])):
            self.assertIs(sozluk.with_twins(p, self.T), p)

    def test_the_installed_list_fits_the_phone_vocabulary(self):
        phone = json.loads(sozluk.VOCAB_FILE.read_text(encoding="utf-8"))["bolumler"]
        data = json.loads(sozluk.TWIN_FILE.read_text(encoding="utf-8"))
        for g in ("ONLISANS", "LISANS"):
            names = [n for pair in data[g] for n in pair]
            self.assertEqual([n for n in names if n not in phone[g]], [])
            self.assertEqual(len(names), len(set(names)))
        self.assertTrue(sozluk.twins())


class SozlukEki(unittest.TestCase):
    """sozluk-ek.json (deponun kökü, telefonlar main dalından indirir; analysis/ExtraVocab.kt): yalnızca telefonun kendi
    sözlüğünde olmayan adlar, var olan bir alanın altında, uygulamanın sınırları içinde. Sözlük kuralının bu dosyayı
    okumasına gerek yok: lise dalı ayraçlı yazıldığında listed_name ayraç içini zaten atar (alanın adına iner)."""

    FILE = Path(__file__).resolve().parent.parent / "sozluk-ek.json"

    def test_only_missing_names_under_known_alanlar(self):
        if not self.FILE.exists():
            self.skipTest("sozluk-ek.json yok")
        ek = json.loads(self.FILE.read_text(encoding="utf-8"))
        phone = json.loads(sozluk.VOCAB_FILE.read_text(encoding="utf-8"))
        self.assertEqual(1, ek["schema"])
        self.assertLessEqual(set(ek), {"schema", "bolumler", "lise_alanlari", "lise_dallari", "belgeler"})
        alanlar = set(phone["lise_alanlari"]) | set(ek.get("lise_alanlari") or [])
        known = set(phone["lise_alanlari"]) | {d for ds in phone["lise_dallari"].values() for d in ds}
        names = 0
        for alan, dals in (ek.get("lise_dallari") or {}).items():
            self.assertIn(alan, alanlar)
            for d in dals:
                names += 1
                self.assertTrue(d.startswith(alan + " (") and d.endswith(")"), d)
                self.assertNotIn(d, known)
                self.assertLessEqual(len(d), 120)
        for a in ek.get("lise_alanlari") or []:
            names += 1
            self.assertNotIn(a, known)
        self.assertLessEqual(names, 2000)
        # Ayraçlı dal adı sözlük kuralında olduğu gibi kalır (ölü sayılmaz).
        d = sozluk.Dictionary({"girdiler": []}, sozluk.Vocab(phone))
        for dals in (ek.get("lise_dallari") or {}).values():
            for n in dals:
                self.assertEqual(("yazildigi_gibi", []), d.resolve(n, ["ORTAOGRETIM"]))


if __name__ == "__main__":
    unittest.main()
