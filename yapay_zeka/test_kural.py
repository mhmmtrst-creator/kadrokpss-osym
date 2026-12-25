"""kural.py testleri: python -I yapay_zeka/test_kural.py. Ağa çıkmaz, okuyucuya istek atmaz."""
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kural  # noqa: E402
import sozluk  # noqa: E402

D, WHY = sozluk.load()
TABLE = sozluk.twins()


def m(alan, *v, **k):
    return {"alan": alan, "degerler": list(v), "en_az": None, "en_cok": None, "gun": "", "ek": "", "isler": [], "kodlar": [], **k}


def s(i, *ways, sinif="karsilastir", baslik="ozel", metin="Şart."):
    return {"id": i, "baslik": baslik, "metin": metin, "kaynak": "", "sinif": sinif, "yollar": [{"hepsi": list(w)} for w in ways]}


def raw(*sartlar, rows=None):
    return {"sartlar": list(sartlar), "kadrolar": rows or [{"no": 0, "sartlar": [x["id"] for x in sartlar]}], "eksik_kadro": [], "notlar": ""}


def post(**k):
    return {"title": "MEMUR", "education": ["LISANS"], "departments": ["Hukuk"], "any_department": False, **k}


def out(*sartlar, p=None):
    """Tek kadrolu okumanın telefona giden şartları (ilk okumayla karşılaştırma ayrı denenir: Guard)."""
    rec = {"result": {"positions": [p or post()]}}
    clean, _ = kural.check(raw(*sartlar), 1)
    with mock.patch.object(kural, "differences", lambda *_: []):
        done, warn = kural.compiled(rec, clean, D, TABLE)
    rules = done["result"]["kurallar"]["sartlar"]
    return [rules[i] for i in done["result"]["positions"][0]["kural"]], warn


def one(*ways, **k):
    rules, warn = out(s(1, *ways, **k))
    return rules[0]


class Check(unittest.TestCase):
    def test_a_broken_measure_becomes_check_yourself_and_is_never_dropped(self):
        for bad in (m("uydurma"), m("cinsiyet"), m("cinsiyet", "HERKES"), m("yas", en_cok=35), m("yas", ek="doldurmamis"), m("boy"), m("dogum", "1999", ek="ve_sonra"),
                    m("kpss", "Lisans"), m("kpss", "P3", en_az=7), m("kpss", "P3", ek="son iki yıl"), m("yas", en_cok=350, ek="doldurmamis"), m("ehliyet", "B sınıfı"), m("ehliyet", "B", gun="yakında"),
                    m("dogum", "1999-01-01", "1990-01-01", ek="arasi"), m("bolum", "Tıp", ek="herhalde"), m("deneyim", kodlar=["83"]), m("akademik_alan", "Tarih", ek="ONLISANS"), m("kilo_tablosu", "165:52-72", "165:54-74"),
                    m("ikamet", "Adana", ek="isyeri"), m("boy", en_az=190, en_cok=160), m("kilo_tablosu", "165 cm 52-72"), m("kilo_tablosu", "165:72-52"), m("kamu_gorevlisi_degil", "HERKES"), m("yas", en_cok=35, ek="doldurmamis", gun="yakında")):
            clean, warn = kural.check(raw(s(1, [bad])), 1)
            self.assertEqual(("kontrol", []), (clean["sartlar"][0]["sinif"], clean["sartlar"][0]["yollar"]), bad)
            self.assertEqual(1, len(warn))

    def test_missing_rows_and_unknown_ids_are_reported(self):
        _, warn = kural.check(raw(s(1, [m("emekli_degil")]), s(2, [m("ogrenci_degil")]), rows=[{"no": 0, "sartlar": [1, 9]}]), 2)
        self.assertEqual(3, len(warn))      # tanımsız 9, şartsız kadro 1, hiçbir kadroya bağlanmayan 1 ve 2

    def test_a_post_with_an_unknown_or_doubled_condition_gets_no_rules(self):
        a, b = s(1, [m("emekli_degil")]), s(1, [m("ogrenci_degil")])
        self.assertEqual({0: []}, kural.check(raw(a, rows=[{"no": 0, "sartlar": [1, 9]}]), 1)[0]["kadrolar"])
        self.assertEqual({0: []}, kural.check(raw(a, b, rows=[{"no": 0, "sartlar": [1]}]), 1)[0]["kadrolar"])
        self.assertEqual({0: []}, kural.check(raw(a, rows=[{"no": 0, "sartlar": [1]}, {"no": 0, "sartlar": [1]}]), 1)[0]["kadrolar"])

    def test_the_lisans_program_of_an_academic_post_is_a_bolum(self):
        clean, _ = kural.check(raw(s(1, [m("ogrenim", "LISANS"), m("akademik_alan", "Tarih", ek="LISANS")])), 1)
        self.assertEqual(("bolum", ""), tuple(clean["sartlar"][0]["yollar"][0]["hepsi"][1][k] for k in ("alan", "ek")))


class Compile(unittest.TestCase):
    def test_age_wordings(self):
        age = lambda **k: one([m("yas", **k)], baslik="yas")["yollar"][0][0]
        self.assertEqual(39, age(en_cok=40, ek="doldurmamis", gun="ilk_gun")["en_cok"])
        self.assertEqual(33, age(en_cok=35, ek="gun_almamis")["en_cok"])
        self.assertEqual((34, "sinir"), (age(en_cok=35, ek="bitirmemis")["en_cok"], age(en_cok=35, ek="bitirmemis")["ek"]))
        self.assertEqual(18, age(en_az=18, ek="doldurmus")["en_az"])
        self.assertEqual("kontrol", one([m("yas", en_cok=35, ek="doldurmus")], baslik="yas")["sinif"])

    def test_education_of_two_sentences_is_one_condition(self):
        rules, _ = out(s(1, [m("ogrenim", "LISANS")], metin="Lisans mezunu olmak."), s(2, [m("bolum", ek="okuma")], metin="Hukuk mezunu olmak."))
        self.assertEqual([[[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]]], [r["yollar"] for r in rules])
        self.assertEqual("Lisans mezunu olmak. Hukuk mezunu olmak.", rules[0]["metin"])

    def test_an_empty_list_of_the_first_reader_is_not_every_program(self):
        r = out(s(1, [m("ogrenim", "LISANS"), m("bolum", ek="okuma")], baslik="ogrenim"), p=post(departments=[]))[0][0]
        self.assertEqual("kontrol", r["sinif"])
        r = out(s(1, [m("ogrenim", "LISANS"), m("bolum", ek="okuma")], baslik="ogrenim"), p=post(departments=[], any_department=True))[0][0]
        self.assertEqual({"alan": "egitim", "degerler": ["LISANS"], "her": True}, r["yollar"][0][0])

    def test_lise_conditions_bind_lise_graduates_only(self):
        r = one([m("ogrenim", "ORTAOGRETIM", "ONLISANS"), m("lise_turu", "MESLEK")], baslik="ogrenim")
        self.assertEqual([{"alan": "egitim", "degerler": ["ORTAOGRETIM"], "her": True, "lise": "MESLEK"}, {"alan": "egitim", "degerler": ["ONLISANS"], "her": True}], [w[0] for w in r["yollar"]])
        r = one([m("ogrenim", "ORTAOGRETIM", "ONLISANS"), m("lise_alani", "Adalet"), m("bolum", "Adalet")], baslik="ogrenim")
        self.assertEqual([["ORTAOGRETIM"], ["ONLISANS"]], [w[0]["degerler"] for w in r["yollar"]])
        self.assertEqual("kontrol", one([m("ogrenim", "LISANS"), m("lise_turu", "MESLEK")], baslik="ogrenim")["sinif"])

    def test_programs_shut_out(self):
        r = one([m("ogrenim", "LISANS"), m("bolum", "Hukuk", ek="haric")], baslik="ogrenim")
        self.assertEqual({"alan": "egitim", "degerler": ["LISANS"], "her": True, "haric": ["Hukuk"]}, r["yollar"][0][0])

    def test_a_way_that_cannot_hold_is_not_dropped_in_silence(self):
        self.assertEqual("kontrol", one([m("ogrenim", "LISANS")], [m("ogrenim", "LISANS"), m("ogrenim", "ONLISANS")], baslik="ogrenim")["sinif"])
        # Düzeyi ayrı iki cümlenin birbirini tutmayan birleşimleri olağandır; her yol bir birleşimde kaldığı sürece kural kurulur.
        rules, _ = out(s(1, [m("ogrenim", "LISANS")], [m("ogrenim", "ONLISANS")]), s(2, [m("ogrenim", "LISANS"), m("bolum", "Hukuk")], [m("ogrenim", "ONLISANS"), m("bolum", "Adalet")]))
        self.assertEqual([["Hukuk"], ["Adalet"]], [w[0]["bolum"] for w in rules[0]["yollar"]])

    def test_engineering_as_a_whole_takes_every_engineering_programme(self):
        """İpekyolu Kalkınma Ajansı eafff0ab: listede "Mühendislik Bölümleri" yazınca adı "Mühendisliği" ile bitmeyen mühendislik bölümü dışarıda kalıyordu."""
        listed = lambda *v: one([m("ogrenim", "LISANS"), m("bolum", *v)], baslik="ogrenim")["yollar"][0][0]["bolum"]
        self.assertEqual(["Mühendislik Bölümleri", "İşletme", *kural.MUHENDISLIKLER], listed("Mühendislik Bölümleri", "İşletme"))
        self.assertEqual(["Makine Mühendisliği", "İşletme"], listed("Makine Mühendisliği", "İşletme"))

    def test_religious_studies_are_the_faculties_of_the_regulation(self):
        """Diyanet 41e2076e, 209ca2b0: "dört yıllık dini yükseköğrenim" sorusu yönetmelikteki fakültelerle karşılaştırılır; ilahiyat mezunu "Kısmen" kalmaz."""
        level = s("a", [m("ogrenim", "LISANS")], baslik="ogrenim", metin="En az dört yıllık yükseköğrenim (lisans) mezunu olmak.")
        ask = lambda metin: out(level, s("b", sinif="kontrol", baslik="ogrenim", metin=metin))[0]
        r = ask("Mezun olunan en az dört yıllık programın dini yükseköğrenim programı olması gerekir.")
        self.assertEqual([("karsilastir", kural.DINI_FAKULTE)], [(x["sinif"], x["yollar"][0][0]["bolum"]) for x in r])
        self.assertEqual({"karsilastir", "kontrol"}, {x["sinif"] for x in ask("Mezun olunan programın denizcilikle ilgili olması gerekir.")})

    def test_a_score_type_left_out_is_the_first_reading_s(self):
        """İŞKUR d0c9ef57: "KPSS puan sıralaması; puan türü yazmıyor": tür ilk okumada varsa karşılaştırılır, yoksa sorulur."""
        ask = lambda metin, **k: out(s("a", sinif="kontrol", baslik="kpss", metin=metin), p=post(**k))[0]
        said = "Adaylar KPSS puan sıralamasına göre belirlenir; ilan metninde puan türü ve taban puan yazmamaktadır."
        self.assertEqual([("karsilastir", [[{"alan": "kpss", "degerler": ["P3"]}]])], [(x["sinif"], x["yollar"]) for x in ask(said, kpss_types=["P3"])])
        self.assertEqual(["kontrol"], [x["sinif"] for x in ask(said, kpss_types=[])])
        self.assertEqual(["kontrol"], [x["sinif"] for x in ask("KPSS puanıyla daha önce bir kadroya yerleştirilmemiş olmak.", kpss_types=["P3"])])

    def test_department_with_its_own_score_type(self):
        r = one([m("bolum", "Hukuk"), m("kpss", "P3", en_az=70)], [m("bolum", "Maliye"), m("kpss", "P20", en_az=70)], baslik="kpss")
        self.assertEqual([("Hukuk", "P3"), ("Maliye", "P20")], [(w[0]["bolum"][0], w[1]["degerler"][0]) for w in r["yollar"]])

    def test_a_deferral_accepted_accepts_not_served(self):
        """Kullanıcı, 2026-12-25: "Yapmadım" diyen erkek olağan askerlik şartında Uygun kalır; "yapmış olmak" isteyende kalmaz."""
        states = lambda metin, *v: one([m("askerlik", *v)], baslik="askerlik", metin=metin)["yollar"][0][0]["degerler"]
        self.assertEqual({"YAPTI", "TECILLI", "YAPMADI", "CAGI_GELMEMIS"}, set(states("Askerliğini yapmış ya da tecilli olmak.", "YAPTI", "TECILLI")))
        self.assertEqual(["YAPTI", "MUAF"], states("Askerliğini yapmış ya da muaf olmak.", "YAPTI", "MUAF"))
        self.assertEqual(["YAPTI"], states("Askerliğini yapmış olmak.", "YAPTI"))
        self.assertEqual(["YAPTI", "TECILLI"], states("Askerliğini yapmış ya da en az 2 yıl tecilli olmak.", "YAPTI", "TECILLI"))

    def test_a_condition_open_to_those_now_serving(self):
        """b70d1333 (uzman erbaş): "askerlik görevini yapıyor olmak, terhis ya da muaf" elemez; "Yapmadım" yazandan o adayın belgesi sorulur."""
        serving = s(1, [m("askerlik", "YAPTI", "MUAF")], baslik="askerlik", metin="Askerlik görevini yapıyor olmak, terhis olmuş ya da muaf tutulmuş olmak.")
        paper = s(2, sinif="bilgi", baslik="askerlik", metin="Askerliğini yapmakta iken başvuranlar birliğinden nitelik belgesi almış olmalıdır.")
        rules, _ = out(serving, paper)
        self.assertEqual(1, len(rules))
        self.assertEqual(serving["metin"] + " " + paper["metin"], rules[0]["metin"])
        first, second = rules[0]["yollar"]
        self.assertEqual([["YAPTI", "MUAF"]], [x["degerler"] for x in first])
        self.assertEqual([("askerlik", ["YAPMADI"], None), ("belge", ["Birlik komutanlığından nitelik belgesi"], [[]])], [(x["alan"], x["degerler"], x.get("kimlik")) for x in second])
        # Belgesi yazılmamışsa telefon "durumunuzu kontrol edin" der (listede olmayan "Yapmadım", TECILLI varken elenmez).
        self.assertEqual([["YAPTI", "MUAF"], ["YAPMADI"], ["YAPTI", "MUAF", "TECILLI"]], [x["degerler"] for w in one([m("askerlik", "YAPTI", "MUAF")], baslik="askerlik", metin=serving["metin"])["yollar"] for x in w])
        for done in ("Askerliğini yapmış ya da muaf olmak.", "Askerliğini yapıyor olmamak, yapmış ya da muaf olmak."):
            self.assertEqual(1, len(one([m("askerlik", "YAPTI", "MUAF")], baslik="askerlik", metin=done)["yollar"]), done)

    def test_the_age_is_told_before_the_service(self):
        """c3496c4a (sözleşmeli er): askerliğe göre ayrı yaş sınırında 18 yaşındaki "Yapmadım" adaya askerlik değil yaş söylenir."""
        r = one([m("askerlik", "YAPTI"), m("dogum", "2001-01-02", ek="ve_sonra")], [m("askerlik", "YAPMADI", "TECILLI"), m("dogum", "2001-01-01", "2006-12-31", ek="arasi")], baslik="yas")
        self.assertEqual([["dogum", "askerlik"]] * 2, [[x["alan"] for x in w] for w in r["yollar"]])
        self.assertEqual([True, False], ["YAPMADI" in w[1]["degerler"] for w in r["yollar"]])

    def test_a_service_condition_everybody_meets_is_information(self):
        """Her durumu kabul eden askerlik şartı kimseyi elemez: askerliğini ya da cinsiyetini yazmamış aday "Kısmen"e inmez."""
        usual = ("YAPTI", "MUAF", "TECILLI")
        self.assertEqual("bilgi", one([m("askerlik", *usual)], baslik="askerlik", metin="Askerlikle ilişiği bulunmamak.")["sinif"])
        self.assertEqual("bilgi", one([m("cinsiyet", "KADIN")], [m("askerlik", *usual)], baslik="askerlik", metin="Erkek adaylar için askerliğini yapmış, muaf ya da tecilli olmak.")["sinif"])
        self.assertEqual("karsilastir", one([m("askerlik", *usual)], baslik="askerlik", metin="Askerliğini yapmış, muaf ya da en az bir yıl tecilli olmak.")["sinif"])
        self.assertEqual("karsilastir", one([m("askerlik", *usual), m("cinsiyet", "ERKEK")], baslik="askerlik", metin="Erkek olmak, askerliğini yapmış, muaf ya da tecilli olmak.")["sinif"])

    def test_a_p94_post_is_closed_to_graduates_of_a_higher_level(self):
        """Kullanıcı, 2026-12-25: ön lisans mezunu P94 ile, lisans mezunu P93 / P94 ile atanamaz; "en az lise" açık kalır."""
        def ek(level, types, *own, metin="Lise mezunu olmak.", rule=None, **k):
            p = post(education=[level] if isinstance(level, str) else level, departments=[], any_department=True, kpss_types=types, other_conditions=list(own))
            r = out(s(1, [m("ogrenim", *(rule or p["education"]), **k)], baslik="ogrenim", metin=metin), p=p)[0][0]
            return [w[0].get("ek") for w in r["yollar"]]
        self.assertEqual(["ust_olmaz"], ek("ORTAOGRETIM", ["P94"]))
        self.assertEqual(["ust_olmaz"], ek("ONLISANS", ["P93"], metin="Ön lisans mezunu olmak."))
        self.assertEqual(["ust_olmaz"], ek(["ORTAOGRETIM", "ONLISANS"], ["P94", "P93"], metin="Lise ya da ön lisans mezunu olmak."))
        self.assertEqual([None], ek("LISANS", ["P3"], metin="Lisans mezunu olmak."))
        self.assertEqual([None], ek("ORTAOGRETIM", []))
        self.assertEqual([None], ek("ORTAOGRETIM", ["P94"], "En az lise mezunu olmak."))
        self.assertEqual([None], ek("ORTAOGRETIM", ["P94"], metin="En az lise mezunu olmak."))
        self.assertEqual([None], ek("ORTAOGRETIM", ["P94"], "Bir üst öğrenimi bitirenler de başvurabilir."))
        self.assertEqual([None], ek("ORTAOGRETIM", ["P94"], rule=["ORTAOGRETIM", "ONLISANS", "LISANS"]))
        self.assertEqual(["ust_olmaz"], ek("ORTAOGRETIM", [], ek="ust_olmaz"))

    def test_public_staff(self):
        self.assertEqual({"alan": "kamu_gorevlisi_degil", "degerler": ["SOZLESMELI"]}, one([m("kamu_gorevlisi_degil", ek="4/B sözleşmeli personel")])["yollar"][0][0])
        self.assertIn("ek", one([m("kamu_gorevlisi_degil", ek="sözleşmeli olarak aynı pozisyonda çalışanlar")])["yollar"][0][0])
        self.assertEqual({"alan": "kamu_gorevlisi_degil"}, one([m("kamu_gorevlisi_degil")])["yollar"][0][0])

    def test_yokdil(self):
        self.assertEqual(["yokdil_haric"], one([m("dil", "İngilizce", en_az=70, ek="YDS, e-YDS (YÖKDİL hariç)")], baslik="dil")["yollar"][0][0]["kodlar"])
        self.assertNotIn("kodlar", one([m("dil", "İngilizce", en_az=70, ek="YDS, YÖKDİL")], baslik="dil")["yollar"][0][0])

    def test_ales_exemption_of_teaching_staff(self):
        r = one([m("ales", "SAYISAL", en_az=70)], [m("deneyim", "Yükseköğretim kurumlarında öğretim elemanı kadrolarında çalışmış olmak")], baslik="akademik")
        self.assertEqual({"alan": "ogretim_elemani"}, r["yollar"][1][0])
        self.assertEqual("deneyim", one([m("deneyim", "öğretim elemanı", en_az=720)], baslik="deneyim")["yollar"][0][0]["alan"])

    def test_the_specialist_of_an_ales_exemption_is_a_doctor_of_the_profile(self):
        """Profilin "Doktora" seçeneği uzmanlığı da kapsıyor: ayrı belge yolu ALES'i olmayana "belge isteniyor" derdi."""
        r = one([m("ales", "SAYISAL", en_az=70)], [m("akademik_derece", "DOKTORA", "TIPTA_UZMANLIK")], [m("belge", "Eczacılıkta uzmanlık belgesi", "Veteriner hekimlikte uzmanlık belgesi")],
                [m("ogretim_elemani")], baslik="akademik")
        self.assertEqual(["ales", "akademik_derece", "ogretim_elemani"], [w[0]["alan"] for w in r["yollar"]])
        r = one([m("ales", "SAYISAL", en_az=70)], [m("belge", "Eczacılıkta uzmanlık belgesi")], baslik="akademik")
        self.assertEqual(["ales", "belge"], [w[0]["alan"] for w in r["yollar"]])
        r = one([m("akademik_derece", "DOKTORA")], [m("belge", "Usta öğretici belgesi")], baslik="akademik")
        self.assertEqual(2, len(r["yollar"]))

    def test_documents_and_places_get_the_phones_ids(self):
        self.assertEqual([["ogg"]], one([m("belge", "Özel Güvenlik Görevlisi Kimlik Kartı")], baslik="belge")["yollar"][0][0]["kimlik"])
        kinds = lambda name: one([m("belge", name)], baslik="belge")["yollar"][0][0]["kimlik"][0]
        self.assertEqual(["ogg_silahli"], kinds("Silahlı özel güvenlik görevlisi kimlik kartı"))
        self.assertEqual(["ogg_silahli"], kinds("Özel güvenlik görevlisi kimlik kartı (silahlı)"))
        self.assertEqual(["ogg"], kinds("Silahlı veya silahsız özel güvenlik görevlisi kimlik kartı"))
        self.assertEqual(["ustalik"], kinds("Ustalık belgesi"))
        self.assertEqual(["ustalik?"], kinds("Elektrik tesisatçılığı ustalık belgesi"))
        self.assertEqual({"alan": "ikamet", "ek": "isyeri"}, one([m("ikamet", ek="isyeri")], baslik="ikamet")["yollar"][0][0])
        self.assertEqual("2025,2026", one([m("kpss", "P3", ek="2025 veya 2026")], baslik="kpss")["yollar"][0][0]["ek"])
        self.assertEqual(["Adana"], one([m("ikamet", "ADANA")], baslik="ikamet")["yollar"][0][0]["degerler"])
        self.assertEqual("kontrol", one([m("ikamet", "Atlantis")], baslik="ikamet")["sinif"])

    def test_kind_of_work_of_the_first_reading(self):
        work = lambda **k: out(s(1, [m("deneyim", "şoförlük", **k)], baslik="deneyim"), p=post(experience={"min_days": 720, "jobs": ["sofor"], "sgk_codes": ["8331"]}))[0][0]["yollar"][0][0]
        self.assertEqual((["sofor"], ["8331"]), (work(en_az=720)["isler"], work(en_az=720)["kodlar"]))
        self.assertEqual(["guvenlik"], work(en_az=720, isler=["guvenlik"])["isler"])
        self.assertNotIn("isler", work(en_az=360))

    def test_the_reading_itself_is_not_changed_and_the_live_apps_keys_stay(self):
        rec = {"result": {"positions": [post(code="1")]}}
        before = json.dumps(rec, ensure_ascii=False)
        clean, _ = kural.check(raw(s(1, [m("emekli_degil")]), s(2, [m("ogrenim", "LISANS"), m("bolum", ek="okuma")], baslik="ogrenim")), 1)
        done, _ = kural.compiled(rec, clean, D, TABLE)
        self.assertEqual(before, json.dumps(rec, ensure_ascii=False))
        p = done["result"]["positions"][0]
        self.assertEqual(rec["result"]["positions"][0], {k: v for k, v in p.items() if k != "kural"})


class Guard(unittest.TestCase):
    """İki okuma ayrılıyorsa ya da ikincisi bir şartı atladıysa kadro kuralsız kalır ve ayrılık yazılır."""
    LISE = s(1, [m("ogrenim", "LISANS")], baslik="ogrenim")

    def apart(self, *sartlar, **k):
        rec = {"result": {"positions": [post(**k)]}}
        clean, _ = kural.check(raw(self.LISE, *sartlar), 1)
        done, warn = kural.compiled(rec, clean, D, TABLE)
        self.assertEqual(bool(warn), "kural" not in done["result"]["positions"][0])
        return " ".join(warn)

    def test_a_condition_only_the_first_reader_saw(self):
        self.assertEqual("", self.apart())
        for k, word in (({"kpss_types": ["P3"]}, "KPSS"), ({"age_years": 35}, "yaş"), ({"gender": "ERKEK"}, "cinsiyet"), ({"license_classes": ["B"]}, "ehliyet"), ({"experience": {"min_days": 360}}, "deneyim")):
            self.assertIn(word, self.apart(**k))
        self.assertEqual("", self.apart(s(2, sinif="kontrol", baslik="deneyim"), experience={"min_days": 360}))

    def test_a_score_that_only_ranks_is_no_condition(self):
        """Sözleşmeli bilişim personeli: "KPSS P3 puanı olmayanın puanı 70 sayılır". İlk okuma P3 yazar, kural yazmaz; ikisi de doğrudur."""
        for free in ("KPSSP3 puanı olmayan veya belge ibraz etmeyen adayın puanı 70 sayılır.", "2026 yılı KPSS P3 puanına sahip olmak (puanı olmayanın KPSS puanı 70 sayılır).",
                     "KPSS puanı bulunmayan adayların puanı 70 (yetmiş) olarak kabul edilir."):
            self.assertEqual("", self.apart(kpss_types=["P3"], other_conditions=[free]), free)
        self.assertEqual("", " ".join(kural.compiled({"result": {"positions": [post(kpss_types=["P3"])]}}, dict(kural.check(raw(self.LISE), 1)[0], notlar="KPSS belgesi vermeyenin puanı 70, yabancı dil belgesi vermeyenin puanı 0 sayılıyor; bu yüzden şart yazılmadı."), D, TABLE)[1]))
        for asked in ("KPSS P3 puanı en az 70 olmayanların başvurusu kabul edilmez.", "KPSS P3 puan türünden en az 70 puan almış olmak.", "Yabancı dil puanı olmayanın puanı 0 sayılır."):
            self.assertIn("KPSS", self.apart(kpss_types=["P3"], other_conditions=[asked]), asked)
        rec = {"result": {"positions": [post(kpss_types=["P3"])], "general_conditions": ["KPSS P3 puanı olmayanın puanı 70 sayılır."]}}
        clean, _ = kural.check(raw(self.LISE), 1)
        done, _ = kural.compiled(rec, clean, D, TABLE)
        told = [done["result"]["kurallar"]["sartlar"][i] for i in done["result"]["positions"][0]["kural"]]
        self.assertEqual([("kpss", "bilgi")], [(r["baslik"], r["sinif"]) for r in told if r["baslik"] == "kpss"])

    def test_a_program_named_beside_a_degree_of_an_academic_post(self):
        """Boğaziçi, 2026-12-25: "en az tezli yüksek lisans" ya da Tıp, Diş Hekimliği … mezunu; düzeyi yazılmayan bölüm lisanstır."""
        rec = {"result": {"positions": []}, "akademik": {"rows": [{"rank": "OGRETIM_GOREVLISI"}]}}
        clean, _ = kural.check(raw(s(1, [m("akademik_derece", "TEZLI_YUKSEK_LISANS")], [m("bolum", "Tıp Fakültesi", "Veteriner Fakültesi")], baslik="ogrenim")), 1)
        done, warn = kural.compiled(rec, clean, D, TABLE)
        self.assertEqual([], warn)
        self.assertEqual(["LISANS"], done["akademik"]["kurallar"]["sartlar"][0]["yollar"][1][0]["degerler"])

    def academic(self, *sartlar, **row):
        rec = {"result": {"positions": []}, "akademik": {"rows": [dict({"rank": "DR_OGR_UYESI"}, **row)]}}
        done, _ = kural.compiled(rec, kural.check(raw(*sartlar), 1)[0], D, TABLE)
        return [s.get("yollar") for s in done["akademik"]["kurallar"]["sartlar"]]

    def test_the_branch_of_a_medical_specialist(self):
        """Ağrı, Kırklareli, Gaziantep … 2026-12-25: "Radyoloji alanında tıpta uzmanlık". Yalnız derece kalırsa doktoralı veteriner de geçer."""
        branch = {"alan": "akademik_alan", "degerler": ["Radyoloji"], "ek": "DOKTORA"}
        for extra in ([], [m("belge", "Radyoloji yan dal uzmanlık belgesi")]):
            ways = self.academic(s(1, [m("akademik_derece", "TIPTA_UZMANLIK"), *extra], baslik="akademik"), fields=["Radyoloji"])
            self.assertEqual([[[{"alan": "akademik_derece", "degerler": ["TIPTA_UZMANLIK"]}, branch]]], ways)
        # Doktora yolunun alanı kendi yazdığıdır; ALES'ten muaf uzmanın dalı sorulmaz.
        ways = self.academic(s(1, [m("akademik_derece", "TIPTA_UZMANLIK")], [m("akademik_derece", "DOKTORA"), m("akademik_alan", "Farmakoloji", ek="DOKTORA")], baslik="akademik"), fields=["Tıbbi Farmakoloji", "Farmakoloji"])[0]
        self.assertEqual([["Tıbbi Farmakoloji", "Farmakoloji"], ["Farmakoloji"]], [y[1]["degerler"] for y in ways])
        ales = s(1, [m("ales", "SAYISAL", en_az=70)], [m("akademik_derece", "TIPTA_UZMANLIK")], baslik="akademik")
        self.assertEqual([{"alan": "akademik_derece", "degerler": ["TIPTA_UZMANLIK"]}], self.academic(ales, fields=["Radyoloji"])[0][1])

    def test_which_branch_a_post_asks(self):
        """Ankara 64b2ce67, 2026-12-25: iki alanlı satırda alanlardan birini yazan herkes uzmanlığı da var sayılıyordu."""
        two = ["Çocuk Romatolojisi", "Çocuk Sağlığı ve Hastalıkları"]
        for want, fields, *texts in (
                (["Çocuk Romatolojisi"], two, "Çocuk Romatolojisi yan dal uzmanı olmak.", "Çocuk Sağlığı ve Hastalıkları alanında doçent unvanına sahip olmak."),
                (["Anesteziyoloji ve Reanimasyon"], ["Anesteziyoloji ve Reanimasyon", "Yoğun Bakım"], "Anesteziyoloji ve Reanimasyon uzmanı olmak.", "Yoğun Bakım alanında doçent olmak."),
                (["Tıbbi Onkoloji"], ["İç Hastalıkları", "Tıbbi Onkoloji"], "İç Hastalıkları uzmanı olup Tıbbi Onkoloji yan dal uzmanı olmak."),
                (["Nefroloji", "Geriatri"], ["İç Hastalıkları", "Nefroloji", "Geriatri"], "İç Hastalıkları uzmanı olup Nefroloji ya da Geriatri yan dal uzmanı olmak."),
                (["Tıbbi Farmakoloji"], ["Tıbbi Farmakoloji", "Farmakoloji"], "Uzmanlıkla başvuranların uzmanlığı Tıbbi Farmakoloji alanında olmalıdır."),
                ([], two, "Tıpta uzmanlık derecesine sahip olmak (kadro yan dal uzmanlığı istemektedir).")):
            self.assertEqual(want, kural.branches(list(texts), fields), texts)
        ways = self.academic(s(1, [m("akademik_derece", "TIPTA_UZMANLIK")], baslik="akademik"), s(2, sinif="kontrol", baslik="akademik", metin="Çocuk Romatolojisi yan dal uzmanı olmak."), fields=two)
        self.assertEqual(["Çocuk Romatolojisi"], ways[0][0][1]["degerler"])

    def heads(self, rank, *texts, fields=("Resim",), head="akademik"):
        rec = {"result": {"positions": []}, "akademik": {"rows": [{"rank": rank, "fields": list(fields)}]}}
        field = s(9, [m("akademik_derece", "DOKTORA"), m("akademik_alan", *fields, ek="DOKTORA")], baslik="akademik")
        done, _ = kural.compiled(rec, kural.check(raw(field, *(s(n, sinif="kontrol", baslik=head, metin=x) for n, x in enumerate(texts))), 1)[0], D, TABLE)
        rules = done["akademik"]["kurallar"]["sartlar"]
        return [(r["sinif"], r["baslik"]) for x in texts for r in rules if r["metin"] == x]

    def test_the_five_years_of_a_professor(self):
        """Kanunun şartını telefon her profesör kadrosunda kendisi sorar; ikinci kez sorulunca doçent 90 yerine 70 görüyordu (aa83f59a)."""
        law = ("2547 sayılı Kanun'un 26. maddesi gereği, doçentlik unvanını aldıktan sonra ilgili bilim alanında en az 5 yıl çalışmış olmak.",
               "İstenen en az beş yıllık çalışmanın tamamını, doçentlik unvanını aldıktan sonra ve kadroyla ilgili alanda yapmış olmak.")
        for head in ("deneyim", "akademik"):
            self.assertEqual([("bilgi", head)] * 2, self.heads("PROFESOR", *law, head=head))
        self.assertEqual("kontrol", self.heads("DOCENT", law[0], head="deneyim")[0][0])
        self.assertEqual("kontrol", self.heads("PROFESOR", "Doçentlik unvanını aldıktan sonra en az 5 yıl İngilizce ders vermiş olmak.", head="deneyim")[0][0])

    def test_where_the_degree_was_taken_is_asked(self):
        self.assertEqual([("kontrol", "ogrenim")] * 2, self.heads("DOCENT", "Tezli yüksek lisansı resim kadrosuyla ilgili bir alanda yapmış olmak.",
                                                                  "Doktorayı ilk 100'de yer alan bir üniversiteden almış olmak."))
        self.assertEqual([("kontrol", "akademik")] * 3, self.heads("DOCENT", "Türk resmi konusunda çalışmaları olmak.", "Doktorasını Türk Müziği dalında yapanların tezini dini musiki üzerine hazırlamış olması gerekir.",
                                                                  "Doktora sonrası yayın yapmış olmak."))
        # Karşılaştırılan alanlar arasında adı olmayan uzmanlık da sorulur (Zonguldak f4d66fc6); adı olan zaten karşılaştırılıyor.
        self.assertEqual([("kontrol", "ogrenim")], self.heads("DOCENT", "Klinik nörofizyoloji uzmanı olmak.", fields=["Nöroloji"]))
        self.assertEqual([("kontrol", "akademik")], self.heads("DOCENT", "Nöroloji uzmanı olmak.", fields=["Nöroloji"]))

    def test_a_branch_written_in_brackets(self):
        """"Felsefe ve Din Bilimleri (Mantık)": alanına "Mantık" yazan aday "alan adı birebir değil" görüyordu (eae62ef8)."""
        def names(*asked):
            return [y[1]["degerler"] for y in self.academic(s(1, [m("akademik_derece", "DOKTORA"), m("akademik_alan", *asked, ek="DOKTORA")], baslik="akademik"))[0]]
        self.assertEqual([["Felsefe ve Din Bilimleri (Mantık)"], ["Mantık"]], names("Felsefe ve Din Bilimleri (Mantık)"))
        for whole in (["İşletme (İngilizce)"], ["İktisat (Tezli)"], ["Hadis"], ["Temel İslam Bilimleri (Hadis)", "Hadis"], ["Kimya (%30 İngilizce)"]):
            self.assertEqual([whole], names(*whole))

    def test_other_spellings_of_a_field(self):
        """Dokuz denetçinin bulduğu, telefonun kendisiyle eş saymadığı adlar (2026-12-25)."""
        def names(*asked, **row):
            return [y[1]["degerler"] for y in self.academic(s(1, [m("akademik_derece", "DOKTORA"), m("akademik_alan", *asked, ek="DOKTORA")], baslik="akademik"), **row)[0]]
        self.assertEqual([["Pediyatrik Endokrinoloji"], ["Çocuk Endokrinolojisi"], ["Pediatrik Endokrinoloji"]], names("Pediyatrik Endokrinoloji"))
        self.assertEqual([["Çocuk Nefroloji"], ["Çocuk Nefrolojisi"], ["Pediatrik Nefroloji"]], names("Çocuk Nefroloji"))
        self.assertEqual([["Petrol ve Doğalgaz Mühendisliği"], ["Petrol ve Doğal Gaz Mühendisliği"]], names("Petrol ve Doğalgaz Mühendisliği"))
        self.assertEqual([["Sayısal Yöntemler"], ["Sayısal Yöntemler", "Sayısal Yöntemler Anabilim Dalı"]], names("Sayısal Yöntemler"))
        self.assertEqual([["Eğitim Programları ve Öğretim"], ["Eğitim Programları ve Öğretim", "Eğitim Programları ve Öğretim Anabilim Dalı"]], names("Eğitim Programları ve Öğretim"))
        self.assertEqual([["Yakınçağ Tarihi"], ["Yakın Çağ Tarihi"]], names("Yakınçağ Tarihi"))
        self.assertEqual([["Orta Çağ Tarihi", "Dilbilimi"], ["Orta Çağ Tarihi", "Dilbilimi", "Ortaçağ Tarihi", "Dil Bilimi", "Dilbilim"]], names("Orta Çağ Tarihi", "Dilbilimi"))
        # Geniş alan, listede olsa da kendi yolunda durur; tek adın ikizi listeyi iki ad yapsa da tek ad ayrı yol kalır.
        self.assertEqual([["Tıp Tarihi ve Etik", "Sağlık"], ["Sağlık"]], names("Tıp Tarihi ve Etik", "Sağlık"))
        self.assertEqual([["Makro İktisat", "Makroiktisat"], ["Makro İktisat"]], names("Makro İktisat", fields=["Makroiktisat"]))
        # Telefon tek adı tireden böler: "Matematik-Bilgisayar" tek ad olarak yazılırsa Matematik mezunu da "Tam Uygun" çıkardı.
        self.assertEqual([], kural.spellings(["Matematik-Bilgisayar", "Matematik ve Bilgisayar"], True))
        for plain in (["Kardiyoloji"], ["Çocuk Cerrahisi"], ["Tarih"], ["Kamu Hukuku", "Özel Hukuk"], ["Coğrafya Öğretmenliği"]):
            self.assertEqual([plain], names(*plain))

    def test_the_same_field_asked_twice_in_one_way(self):
        """"… alanında yüksek lisans ve doktora yapmış olmak" tek yolda yazılınca iki ölçü birlikte öteki yazıma geçer; öğrenim ölçülü yol da."""
        twice = [m("akademik_alan", "Yakınçağ Tarihi", ek="YUKSEK_LISANS"), m("akademik_alan", "Yakınçağ Tarihi", ek="DOKTORA")]
        spelt = lambda way: [x["degerler"][0] for x in way if x["alan"] == "akademik_alan"]
        self.assertEqual([["Yakınçağ Tarihi"] * 2, ["Yakın Çağ Tarihi"] * 2], [spelt(w) for w in self.academic(s(1, twice, baslik="akademik"))[0]])
        ways = self.academic(s(1, [m("bolum", "Tarih"), *twice], baslik="akademik"))[0]
        self.assertEqual([["Yakınçağ Tarihi"] * 2, ["Yakın Çağ Tarihi"] * 2], [spelt(w) for w in ways])
        self.assertEqual([["Tarih"]] * 2, [w[0]["bolum"] for w in ways])

    def test_the_faculty_as_the_school_asked(self):
        """eae62ef8: "İlahiyat Fakültesi mezunu" isteyen satırda İlahiyat mezunu bire bir eşleşmiyordu; memur kadrosunda liste aynı kalır."""
        ways = lambda *b: [w[0]["bolum"] for w in self.academic(s(1, [m("bolum", *b)], baslik="ogrenim"))[0]]
        self.assertEqual([["Hemşirelik Fakültesi"], ["Hemşirelik Fakültesi", "Hemşirelik"]], ways("Hemşirelik Fakültesi"))
        for asked in (["Fizik", "Mühendislik"], ["Mühendislik Fakültesi"]):
            self.assertIn("Maden Mühendisliği", ways(*asked)[0])

    def test_the_forms_a_field_is_typed_in(self):
        """db0ba078/41: iki adlı listede "Tıbbi Mikrobiyoloji Anabilim Dalı" yazan uzman 60 alıyordu; tek ad ve memur kadrosu aynı kalır."""
        def lists(*sartlar, academic=True):
            rec = {"result": {"positions": []}, "akademik": {"rows": [{"rank": "DR_OGR_UYESI"}]}} if academic else {"result": {"positions": [post()]}}
            with mock.patch.object(kural, "differences", lambda *_: []):
                done = kural.typed_names(kural.compiled(rec, kural.check(raw(*sartlar), 1)[0], D, TABLE)[0])
            return [x.get("bolum") or x["degerler"] for s_ in done["akademik" if academic else "result"]["kurallar"]["sartlar"] for w in s_["yollar"] for x in w if x["alan"] in ("akademik_alan", "egitim")]
        two = lists(s(1, [m("akademik_alan", "Tıbbi Mikrobiyoloji", "Moleküler Tıp Anabilim Dalı", ek="DOKTORA")], baslik="akademik"))[0]
        self.assertEqual(["Tıbbi Mikrobiyoloji", "Moleküler Tıp Anabilim Dalı"], two[:2])
        self.assertEqual([[f"Tıbbi Mikrobiyoloji {x}" for x in kural.FORMS]], [x.split("/") for x in two[2:]])
        self.assertIn("Fizik Bölümü", lists(s(1, [m("bolum", "Fizik", "Kimya")], baslik="ogrenim"))[0][2].split("/"))
        self.assertEqual({"Dil Bilimi ABD", "Dilbilim ABD"}, {x for y in kural.typed("Dil Bilimi / Dilbilim") for x in y.split("/") if "ABD" in x})
        self.assertEqual("Hadis Anabilim Dalı", kural.typed("Hadis (Temel İslam/Kur'an)")[0].split("/")[0])
        self.assertEqual([2, True], [len(kural.typed("Uluslararası Ticaret ve Lojistik Yönetimi")), all(len(x) <= 300 for x in kural.typed("Uluslararası Ticaret ve Lojistik Yönetimi"))])
        self.assertEqual([["Tarih"]], lists(s(1, [m("akademik_alan", "Tarih", ek="DOKTORA")], baslik="akademik")))
        self.assertEqual([["Fizik", "Kimya"]], lists(s(1, [m("bolum", "Fizik", "Kimya")], baslik="ogrenim"), academic=False))

    def test_every_engineer_where_the_field_is_engineering(self):
        """Boğaziçi 93d1b720: "Fizik, Kimya … veya Mühendislik alanlarından birinde"; hiçbir mühendisin alanı eşleşmiyordu."""
        def names(*asked):
            return self.academic(s(1, [m("akademik_derece", "TEZLI_YUKSEK_LISANS"), m("akademik_alan", *asked, ek="YUKSEK_LISANS")], baslik="akademik"))[0][0][1]["degerler"]
        some = names("Fizik", "Mühendislik")
        for one in ("Fizik", "Mühendislik", "Makine Mühendisliği", "Elektrik-elektronik Mühendisliği", "Malzeme Bilimi ve Nano Mühendislik"):
            self.assertIn(one, some)
        self.assertFalse([n for n in some if "Öğretmenliği" in n or " / " in n])
        self.assertEqual(["Fizik", "Makine Mühendisliği"], names("Fizik", "Makine Mühendisliği"))

    def test_the_veterinary_school(self):
        """Profilinde "Veterinerlik" yazan hekim, ÖSYM'nin "Veteriner" adıyla eşleşmiyordu."""
        ways = self.academic(s(1, [m("bolum", "Veteriner Fakültesi")], baslik="ogrenim"))[0]
        self.assertEqual([["Veteriner"], kural.VETERINER], [y[0]["bolum"] for y in ways])
        ways = self.academic(s(1, [m("bolum", "Tıp", "Veteriner")], baslik="ogrenim"))[0]
        self.assertEqual([["Tıp", *kural.VETERINER]], [y[0]["bolum"] for y in ways])
        self.assertEqual(["Veteriner"], one([m("bolum", "Veteriner Fakültesi")], baslik="ogrenim")["yollar"][0][0]["bolum"])      # memur kadrosunda liste aynı kalır

    def test_the_field_of_a_row_that_names_only_its_division(self):
        """0705ccb0: "Tıp Doktoru olmak, ilgili alanda uzmanlık"; Mikrobiyoloji kadrosunda kardiyoloji uzmanı "Tam Uygun" çıkardı."""
        doctor = s(1, [m("bolum", "Tıp")], baslik="ogrenim", metin="Tıp Doktoru olmak.")
        told = s(2, sinif="kontrol", baslik="akademik", metin="Uzmanlık eğitiminin Mikrobiyoloji alanında alınmış olması gerekir.")
        row = {"division": "MİKROBİYOLOJİ ANABİLİM DALI", "faculty": "TIP FAKÜLTESİ"}
        micro = [[{"alan": "akademik_alan", "degerler": [n]}] for n in ("Mikrobiyoloji", "Tıbbi Mikrobiyoloji")]
        self.assertIn(micro, self.academic(doctor, told, **row))
        self.assertIn([[{"alan": "akademik_alan", "degerler": ["Tıbbi Biyokimya"]}]], self.academic(doctor, **{**row, "division": "TIBBİ BİYOKİMYA ANABİLİM DALI"}))
        # Birimin adı geçse de başka bir şey isteyen cümle sorulmaya devam eder; birim ayrı şart olur.
        team = s(2, sinif="kontrol", baslik="deneyim", metin="Mikrobiyoloji laboratuvarında en az iki yıl çalışmış olmak gerekir.")
        self.assertEqual([[], micro], [w or [] for w in self.academic(doctor, team, **row) if not w or w[0][0]["alan"] == "akademik_alan"])
        for written in ("Mikrobiyoloji A.B.D.", "MİKROBİYOLOJİ ANABİLİM DALI BAŞKANLIĞI"):
            self.assertIn(micro, self.academic(doctor, **{**row, "division": written}))
        # Meslek yüksekokulunun programı, "Klinik Bilimler Bölümü" ve "-" bir doktora alanı değildir.
        for unit in ({"division": "ECZANE HİZMETLERİ PROGRAMI"}, {"division": "", "department": "KLİNİK BİLİMLER BÖLÜMÜ"}, {"division": "-"}):
            self.assertEqual(1, len(self.academic(doctor, **{**row, **unit})))
        # Satır alanını yazıyorsa, bir şart alanı karşılaştırıyorsa ya da hiçbir şart bölüm istemiyorsa telefon zaten kendisi bakar.
        field = s(3, [m("akademik_derece", "DOKTORA"), m("akademik_alan", "Mikrobiyoloji", ek="DOKTORA")], baslik="akademik")
        for sartlar, more in (([doctor], {"fields": ["Mikrobiyoloji"]}), ([doctor, field], {}), ([s(1, [m("akademik_derece", "DOKTORA")], baslik="akademik")], {}), ([doctor], {"rank": "OGRETIM_GOREVLISI"})):
            self.assertEqual(len(sartlar), len(self.academic(*sartlar, **{**row, **more})))

    def test_a_language_paper_with_no_score(self):
        """42e53ce4: "yabancı dil sınavı sonuç belgesi istenir; puan yazmaz" evrak listesinin sözüdür, on iki kadroda herkesten 20 düşürüyordu."""
        paper = "Doktor öğretim üyesi başvurusunda yabancı dil sınavı sonuç belgesi istenir; ilanda dil, sınav adı veya en düşük puan yazmaz."
        self.assertEqual([("bilgi", "dil")], self.heads("DR_OGR_UYESI", paper, head="dil"))
        for asked in ("Yabancı dil sınavından Senatonun belirlediği puanı almış olmak; ilanda puan yazmıyor.", "Yabancı dil şartını Yönergeye göre sağlamak.",
                      "Yabancı dil sınavından en az 55 puan alındığını gösteren sonuç belgesi istenir; hangi sınavdan alınacağı ve puan türü ilanda yazmıyor.",
                      "Yabancı dil sınavı sonuç belgesi istenir; puan sınırı belirtilmemiş, ders İngilizce verilecektir."):
            self.assertEqual("kontrol", self.heads("DR_OGR_UYESI", asked, head="dil")[0][0])

    def test_a_training_the_row_asks_for(self):
        """42e53ce4: "tiroid ultrasonografisi konusunda eğitim almış olmak" çalışma konusu değil, eğitimi olmayana da "Tam Uygun" deniyordu."""
        self.assertEqual([("kontrol", "belge")], self.heads("DR_OGR_UYESI", "Tiroid ultrasonografisi konusunda eğitim almış olmak."))
        self.assertEqual([("kontrol", "akademik")], self.heads("DR_OGR_UYESI", "Eğitim yönetimi alanında çalışmaları bulunmak."))

    def test_a_sentence_for_one_route_only(self):
        """db0ba078: "Doktorayla başvuranların doktorası sağlık bilimlerinde olmalı" tıpta uzmanlıkla başvurana sorulmaz."""
        self.assertEqual([("kontrol", "akademik")], self.heads("DR_OGR_UYESI", "Doktorayla başvuranların doktorasını sağlık bilimleri alanında yapmış olması gerekir."))
        self.assertEqual([("kontrol", "ogrenim")], self.heads("DR_OGR_UYESI", "Doktorasını sağlık bilimleri alanında yapmış olması gerekir."))

    def test_the_law_of_a_foreign_language_post(self):
        """Yönetmelik md. 6/4: bilim alanı yabancı dil olan öğretim ve araştırma görevlisi kadrosunda en az 85. İlanın genel 50'si o kadronun değildir."""
        def asks(low, **row):
            rec = {"institution": row.pop("institution", "KAFKAS ÜNİVERSİTESİ"), "result": {"positions": []}, "akademik": {"rows": [{"rank": "OGRETIM_GOREVLISI", "foreign_language_post": True, **row}]}}
            done, _ = kural.compiled(rec, kural.check(raw(s(1, [m("dil", en_az=low)], baslik="dil"), s(2, [m("emekli_degil")])), 1)[0], D, TABLE)
            return len(done["akademik"]["rows"][0]["kural"]) == 2
        self.assertEqual([False, True, True, True, True], [asks(50), asks(85), asks(50, foreign_language_post=False), asks(55, rank="DR_OGR_UYESI"), asks(50, institution="MİLLİ SAVUNMA ÜNİVERSİTESİ")])

    def test_a_field_written_two_ways(self):
        ways = self.academic(s(1, [m("akademik_derece", "DOKTORA"), m("akademik_alan", "Makro İktisat", ek="DOKTORA")], baslik="akademik"), fields=["Makroiktisat", "İktisat"])
        self.assertEqual(["Makro İktisat", "Makroiktisat"], ways[0][0][1]["degerler"])
        self.assertEqual("seramik", kural.field_key("Seramik Bölümü"))
        self.assertEqual("temelislambilimlerihadis", kural.field_key("Temel İslam Bilimleri Bölümü (Hadis)"))

    def test_a_condition_another_one_already_answers(self):
        """Bursa Teknik ve Hacı Bayram, 2026-12-25: "pasif kaydı da bulunmamak", "ön lisans mezunu olmamak" ayrıca sorulmaz."""
        student = s(1, [m("ogrenci_degil")], baslik="ogrencilik", metin="Örgün eğitimde öğrenci olmamak.")
        idle = s(2, sinif="kontrol", baslik="ogrencilik", metin="Pasif öğrenci kaydı da bulunmamak.")
        rules, _ = out(student, idle)
        self.assertEqual([("karsilastir", "Örgün eğitimde öğrenci olmamak. Pasif öğrenci kaydı da bulunmamak.")], [(r["sinif"], r["metin"]) for r in rules])
        self.assertEqual(["kontrol"], [r["sinif"] for r in out(idle)[0]])      # öğrencilik şartı yoksa sorulur
        lise = s(3, [m("ogrenim", "ORTAOGRETIM", ek="ust_olmaz")], baslik="ogrenim", metin="Lise mezunu olmak.")
        higher = s(4, sinif="kontrol", baslik="ogrenim", metin="Yükseköğretimin örgün programlarından (ön lisans, lisans) mezun olmamak.")
        rules, _ = out(lise, higher)
        self.assertEqual([("karsilastir", True)], [(r["sinif"], r["metin"].endswith("mezun olmamak.")) for r in rules])
        open_lise = s(3, [m("ogrenim", "ORTAOGRETIM")], baslik="ogrenim", metin="En az lise mezunu olmak.")
        self.assertEqual({"karsilastir", "kontrol"}, {r["sinif"] for r in out(open_lise, higher)[0]})
        # P94 kadrosu ilan söylemese de üst mezuna kapalıdır (closed).
        rules, _ = out(s(3, [m("ogrenim", "ORTAOGRETIM")], baslik="ogrenim", metin="Lise mezunu olmak."), higher, p=post(education=["ORTAOGRETIM"], departments=[], any_department=True, kpss_types=["P94"]))
        self.assertEqual(["karsilastir"], [r["sinif"] for r in rules])

    def test_the_related_program_of_an_academic_post_is_told_not_asked(self):
        told = s(1, sinif="kontrol", baslik="ogrenim", metin="Lisans mezuniyetinin, başvurulan kadroyla ilgili bir bölümden olması gerekir.")
        rec = {"result": {"positions": []}, "akademik": {"rows": [{"rank": "OGRETIM_GOREVLISI"}]}}
        done, _ = kural.compiled(rec, kural.check(raw(told), 1)[0], D, TABLE)
        self.assertEqual(["akademik"], [r["baslik"] for r in done["akademik"]["kurallar"]["sartlar"]])
        self.assertEqual(["ogrenim"], [r["baslik"] for r in out(told)[0]])

    def test_what_the_phone_cannot_compare_is_one_question(self):
        """Adalet, Orman, TÜBİTAK bilişim kadroları, 2026-12-25: beceri cümleleri üç başlıkta 35 puan düşürüyor, uygun aday "Az Uygun" görüyordu."""
        skill = [s(1, sinif="kontrol", baslik="ozel", metin="Linux bilmek."), s(2, sinif="kontrol", baslik="belge", metin="İki programlama dili bildiğini belgelemek."),
                 s(3, sinif="kontrol", baslik="deneyim", metin="Mikroservis konusunda tecrübe.")]
        rules, _ = out(*skill)
        self.assertEqual({"ozel"}, {r["baslik"] for r in rules})
        self.assertEqual([[[{"alan": "belge"}]]], [r["yollar"] for r in rules if "yollar" in r])      # telefon "belge şartı yok" demez
        # Karşılaştırılan başlık varsa orada durur: 20 yerine 10 düşer.
        years = s(4, [m("deneyim", "Bilişim", en_az=1080, isler=["bilisim"])], baslik="deneyim")
        rules, _ = out(years, *skill)
        self.assertEqual(["deneyim"] * 4, [r["baslik"] for r in rules])
        self.assertEqual(["karsilastir", "kontrol", "kontrol", "kontrol"], [r["sinif"] for r in rules])
        self.assertEqual([[[{"alan": "belge"}]]], [r["yollar"] for r in rules[1:] if "yollar" in r])

    def test_a_question_that_would_take_a_fitting_person_out(self):
        """Hacettepe, TÜBİTAK, Orman bilişim kadroları, 2026-12-25: belge 20, iş alanı 10 düşüyor; beceriler 5 daha düşerse 65 "Az Uygun" olur."""
        skill = [s(1, sinif="kontrol", baslik="ozel", metin="Linux bilmek."), s(2, sinif="kontrol", baslik="belge", metin="İki dil bildiğini belgelemek.")]
        years = s(3, [m("deneyim", "Yazılım geliştirme", en_az=1080, isler=["bilisim"])], baslik="deneyim", metin="Üç yıl yazılım.")
        paper = s(4, [m("belge", "CCNA sertifikası")], baslik="belge", metin="CCNA.")
        rules, _ = out(years, paper, *skill)
        self.assertEqual(["karsilastir"] * 4, [r["sinif"] for r in rules])
        self.assertEqual([["deneyim"]] * 2, [[k["alan"] for w in r["yollar"] for k in w] for r in rules[2:]])
        self.assertEqual(["ozel", "belge"], [r["baslik"] for r in rules[2:]])       # telefon "belge şartı yok" demez
        # Belge istenmiyorsa ayrı soru olarak durur; süresi sayılabilen işin yanına da konmaz: orada telefon "tamam" der.
        self.assertEqual(["karsilastir", "kontrol", "kontrol"], [r["sinif"] for r in out(years, *skill)[0]])
        plain = s(3, [m("deneyim", "Temizlik işleri", en_az=1080, isler=["temizlik"])], baslik="deneyim")
        self.assertEqual(["karsilastir", "karsilastir", "kontrol", "kontrol"], [r["sinif"] for r in out(plain, paper, *skill)[0]])

    def test_a_paper_beside_work_the_phone_does_not_know(self):
        """Kıyı Emniyeti 09dd9cc9, 2026-12-25: Uzakyol Kaptanı belgesi (20) ve deniz hizmeti (15); kaptan bile "Az Uygun" görüyordu."""
        paper = s(1, [m("belge", "Uzakyol Kaptanı yeterlilik belgesi")], baslik="belge", metin="Uzakyol Kaptanı belgesi.")
        both = s(1, [m("belge", "Proje Yönetimi sertifikası"), m("belge", "Proje Tasarımı sertifikası")], baslik="belge", metin="İki sertifika.")
        for asked in (paper, both):
            for jobs in (["diger"], ["insaat", "diger"]):
                rules, _ = out(asked, s(2, [m("deneyim", "Mimarlık", en_az=360, isler=jobs)], baslik="deneyim", metin="Bir yıl."))
                self.assertEqual([("kontrol", True), ("karsilastir", True)], [(r["sinif"], "yollar" in r) for r in rules])     # belge yine sorulur, telefon "belge şartı yok" demez
        for alone in ([paper], [paper, s(2, [m("deneyim", "Temizlik işleri", en_az=360, isler=["temizlik"])], baslik="deneyim")],
                      [s(1, [m("belge", "Özel güvenlik kimlik kartı")], baslik="belge"), s(2, [m("deneyim", "Tanker", en_az=360, isler=["diger"])], baslik="deneyim")]):
            self.assertEqual({"karsilastir"}, {r["sinif"] for r in out(*alone)[0]})

    def test_the_work_the_phone_cannot_be_sure_of(self):
        for want, text, jobs in ((True, "Yazılım geliştirme", ["bilisim"]), (False, "Bilişim", ["bilisim"]), (False, "Aşçılık işleri", ["asci"]), (True, "Kaynak veya CNC freze tezgâhı operatörü", ["uretim"]),
                                 (False, "Temizlik görevlisi", ["temizlik"]), (False, "", ["bilisim"]), (False, "Şoförlük (servis)", ["sofor"])):
            self.assertIs(want, kural.narrower(text, jobs), text)
        for want, one in ((15, {"alan": "deneyim", "en_az": 360, "isler": ["diger"]}), (10, {"alan": "deneyim", "isler": ["bilisim"]}), (0, {"alan": "deneyim", "en_az": 360, "isler": ["herhangi"]}),
                          (0, {"alan": "deneyim", "en_az": 360, "isler": ["diger"], "kodlar": ["2611.02"]}), (15, {"alan": "dil", "degerler": ["Rusça"]}), (0, {"alan": "dil", "degerler": ["İngilizce"]}),
                          (10, {"alan": "dil", "kodlar": ["yokdil_haric"]}), (20, {"alan": "belge", "kimlik": [[]]}), (10, {"alan": "belge", "kimlik": [["ustalik?"], []]}), (0, {"alan": "belge", "kimlik": [["src5"], []]}),
                          (0, {"alan": "yas", "en_cok": 30})):
            self.assertEqual(want, kural.standing(one), one)

    def test_a_field_written_in_two_ways(self):
        same = kural.Compiler.same_names
        def got(names, *fields, asked=()):
            return same(list(names), {"alanlar": list(fields), "adlar": {kural.field_key(x) for x in (*names, *asked)}})[len(names):]
        self.assertEqual(["Petrol ve Doğal Gaz Mühendisliği"], got(["Petrol ve Doğalgaz Mühendisliği"], "Petrol ve Doğal Gaz Mühendisliği"))
        self.assertEqual(["Çevre Teknolojileri"], got(["Çevre Teknolojisi"], "Çevre Teknolojileri", "Kimya"))
        self.assertEqual(["Seramik Bölümü"], got(["Seramik", "Seramik ve Cam"], "Seramik Bölümü", "Seramik ve cam"))
        # Telefonun aynı gördüğü yazım tek adı listeye çevirmez.
        self.assertEqual([], got(["Biyoloji"], "Biyoloji Anabilim Dalı") + got(["Ortaçağ Tarihi"], "Ortaçağ tarihi") + got(["Uçak-Havacılık-Uzay Mühendisliği"], "Uçak–Havacılık-Uzay Mühendisliği"))
        # Başka alan eklenmez; benzer ama satırda ayrıca sorulan ad da.
        self.assertEqual([], got(["Özel Hukuk"], "Kamu Hukuku") + got(["Makro İktisat"], "Mikro İktisat") + got(["Tarih Öğretmenliği"], "Tarih Öğretimi", asked=["Tarih Öğretimi"]))

    def test_a_program_another_condition_brings(self):
        """Balıkesir 295a575d, 2026-12-25: uzmanlık istenen satırda okuyucu "Tıp Fakültesi mezunu"nu da yazmış."""
        doctor = s(1, [m("akademik_derece", "TIPTA_UZMANLIK")], baslik="akademik", metin="Tıpta uzmanlık derecesine sahip olmak.")
        school = s(2, [m("bolum", "Tıp")], baslik="ogrenim", metin="Tıp Fakültesi mezunu olmak (kadro için aranan tıpta uzmanlık bunu gerektirir).")
        rec = {"result": {"positions": []}, "akademik": {"rows": [{"rank": "DR_OGR_UYESI", "fields": ["Göğüs Cerrahisi"]}]}}
        for text, want in ((school["metin"], 1), ("Tıp Fakültesi mezunu olmak.", 2)):
            done, _ = kural.compiled(rec, kural.check(raw(doctor, dict(school, metin=text)), 1)[0], D, TABLE)
            self.assertEqual(want, len(done["akademik"]["rows"][0]["kural"]))

    def test_the_law_of_a_vocational_school(self):
        """Kafkas 6f00a396, 2026-12-25: MYO satırı lisans ve dört yıl tecrübe istiyor, okuyucu yanına yönetmeliğin "tezli yüksek lisans"ını yazmış."""
        law = s(1, [m("akademik_derece", "TEZLI_YUKSEK_LISANS", "DOKTORA")], baslik="akademik")
        program = s(2, [m("bolum", "Kamu Yönetimi")], baslik="ogrenim")
        def kinds(**row):
            rec = {"result": {"positions": []}, "akademik": {"rows": [dict({"rank": "OGRETIM_GOREVLISI"}, **row)]}}
            done, _ = kural.compiled(rec, kural.check(raw(law, program), 1)[0], D, TABLE)
            return [done["akademik"]["kurallar"]["sartlar"][i]["yollar"][0][0]["alan"] for i in done["akademik"]["rows"][0]["kural"]]
        self.assertEqual(["egitim"], kinds(vocational=True, degree="LISANS"))
        self.assertEqual(["akademik_derece", "egitim"], kinds(vocational=True, degree="TEZLI_YUKSEK_LISANS"))
        self.assertEqual(["akademik_derece", "egitim"], kinds(degree="LISANS"))

    def test_a_table_of_weights_the_rules_leave_out(self):
        table = ["Boy (cm): ağırlık (kg): " + "; ".join(f"{h}: 52-{h - 95}" for h in range(165, 175)) + "."]
        self.assertIn("tablosu", self.apart(s(2, [m("boy", en_az=165)], baslik="boy_kilo"), other_conditions=table))
        self.assertEqual("", self.apart(s(2, [m("kilo_tablosu", *[f"{h}:52-{h - 95}" for h in range(165, 175)])], baslik="boy_kilo"), other_conditions=table))

    def test_values_that_differ(self):
        p3 = s(2, [m("kpss", "P3", en_az=70)], baslik="kpss")
        self.assertEqual("", self.apart(p3, kpss_types=["P3"], min_score=70))
        self.assertIn("taban", self.apart(p3, kpss_types=["P3"], min_score=60))
        self.assertIn("türü", self.apart(p3, kpss_types=["P93"], min_score=70))
        self.assertIn("ilk okumada yok", self.apart(p3))
        man = s(2, [m("cinsiyet", "ERKEK")], baslik="cinsiyet")
        self.assertEqual("", self.apart(man, gender="ERKEK"))
        self.assertIn("cinsiyet", self.apart(man, gender="KADIN"))
        self.assertIn("cinsiyet", self.apart(man))

    def test_the_same_condition_with_another_number(self):
        """2026-12-22 bağımsız inceleme: ilk okuma 40 yaş, kural 35 derken fark yazılmıyordu."""
        age = s(2, [m("yas", en_cok=35, ek="doldurmamis", gun="ilk_gun")], baslik="yas")
        self.assertEqual("", self.apart(age, age_years=35))
        self.assertIn("yaş: 40", self.apart(age, age_years=40))
        # İlk okuma sayıyı bir eksik yazdı ama cümlesi aynı sayı: fark değil (TCDD İŞKUR ilanı, 2026-12-23).
        self.assertNotIn("yaş:", self.apart(age, age_years=34, age_rule="İlan tarihi itibarıyla 35 (otuz beş) yaşından gün almamış olmak"))
        self.assertIn("yaş: 40", self.apart(age, age_years=40, age_rule="31.12.2026 itibarıyla 40 yaşını doldurmamış olmak"))
        lic = s(2, [m("ehliyet", "B")], baslik="ehliyet")
        self.assertEqual("", self.apart(lic, license_classes=["B"]))
        self.assertEqual("", self.apart(lic, license_classes=["B", "C"]))
        self.assertIn("ehliyet", self.apart(lic, license_classes=["D"]))
        work = s(2, [m("deneyim", "Aşçılık", en_az=360)], baslik="deneyim")
        self.assertEqual("", self.apart(work, experience={"min_days": 360}))
        self.assertIn("deneyim günü", self.apart(work, experience={"min_days": 1080}))

    def test_the_list_the_rules_were_written_for(self):
        rec = {"result": {"positions": [post(), post(title="ŞOFÖR")]}}
        turned = {"result": {"positions": rec["result"]["positions"][::-1]}}
        self.assertEqual(kural.fingerprint(rec), kural.fingerprint(json.loads(json.dumps(rec))))
        self.assertNotEqual(kural.fingerprint(rec), kural.fingerprint(turned))


class SecondReading(unittest.TestCase):
    """Cümleyi güncellenmemiş telefonların kalıbına getiren kurallar (kalip.py 11-13) ancak bu okuma da aynı şeyi söylüyorsa çalışır."""

    def seen(self, *sartlar, **k):
        return kural.Witness(kural.check(raw(*sartlar, **k), 1)[0], [{"kural": [0]}] * 2)

    def service(self, *states, metin="Erkek adayların askerliğini yapmış, muaf ya da tecilli olması gerekir.", i=1, **k):
        return s(i, [m("askerlik", *(states or ("YAPTI", "MUAF", "TECILLI")))], baslik="askerlik", metin=metin, **k)

    def test_the_usual_service_condition(self):
        self.assertTrue(self.seen(self.service()).usual_service(True))
        for bad in (self.service("YAPTI", "MUAF"), self.service("YAPTI"), self.service(sinif="kontrol"),
                    s(1, [m("askerlik", "YAPTI")], [m("askerlik", "YAPMADI", "TECILLI")], baslik="askerlik"),
                    *(self.service(metin=t) for t in ("En az altı ay tecilli olmak.", "En az 2 yıllık tecili bulunmak.", "31.12.2027 tarihine kadar tecilli olmak.",
                                                      "Askerliğini yapmış, muaf ya da süreli tecilli olmak.")),
                    s(1, sinif="bilgi", baslik="askerlik", metin="Askerliğini yapmış ya da muaf olmak.")):
            self.assertFalse(self.seen(bad).usual_service(True), bad)
            self.assertFalse(self.seen(dict(bad, id=2), self.service()).usual_service(True), bad)      # başka bir kadronun şartı da olsa

    def test_a_service_condition_only_the_first_reading_saw(self):
        silent = self.seen(s(1, [m("emekli_degil")]))
        self.assertEqual((True, False), (silent.usual_service(False), silent.usual_service(True)))

    def test_a_post_closed_to_higher_graduates(self):
        p = post(education=["ORTAOGRETIM"], departments=[], any_department=True, kpss_types=["P94"], other_conditions=[])
        lise = lambda *levels, metin="Lise mezunu olmak.", i=1: s(i, [m("ogrenim", *(levels or ("ORTAOGRETIM",)))], baslik="ogrenim", metin=metin)
        self.assertTrue(self.seen(lise()).closed(0, p))
        for bad in (lise(metin="En az lise mezunu olmak."), lise(metin="Üst öğrenimi bitirenler de başvurabilir."), lise("ORTAOGRETIM", "ONLISANS"), s(1, [m("emekli_degil")])):
            self.assertFalse(self.seen(bad).closed(0, p), bad)
        self.assertFalse(self.seen(lise()).closed(0, dict(p, kpss_types=["P93"])))
        two = self.seen(lise(), lise(metin="En az lise mezunu olmak.", i=2), rows=[{"no": 0, "sartlar": [1]}, {"no": 1, "sartlar": [2]}])
        self.assertEqual([True, False, False], [two.closed(i, p) for i in range(3)])
        two.rows.pop(0)      # ilk okumayla ayrılan, kuralsız kalan kadro
        self.assertFalse(two.closed(0, p))

    def test_the_last_day_of_birth(self):
        self.assertEqual({"1999-12-31"}, self.seen(s(1, [m("dogum", "1999-12-31", ek="ve_once")], baslik="yas")).born(0))
        self.assertEqual(set(), self.seen(s(1, [m("dogum", "1999-12-31", ek="ve_sonra")], baslik="yas")).born(0))

    def test_who_is_a_witness(self):
        rec = {"id": "a1", "result": {"positions": [post()], "general_conditions": []}}
        a = {"imza": kural.fingerprint(rec), "yanit": raw(s(1, [m("ogrenim", "LISANS"), m("bolum", ek="okuma")], baslik="ogrenim"), self.service(i=2))}
        bound = kural.compiled(rec, kural.check(a["yanit"], 1)[0], D, TABLE)[0]
        with mock.patch.object(kural, "KURAL", True):
            self.assertEqual({0: [1, 2]}, kural.witness(bound, a).rows)
            self.assertIsNone(kural.witness(rec, a))                                  # yanıt okumaya bağlanmamış
            self.assertIsNone(kural.witness(bound, dict(a, imza="başka")))            # başka bir kadro listesi için yazılmış
            self.assertIsNone(kural.witness(bound, {"imza": a["imza"]}))              # yanıt yarım kalmış
            self.assertIsNone(kural.witness(dict(rec, korunsun=True)))                # elle yazılmış, sözleri okunmamış
            self.assertIsInstance(kural.witness(dict(rec, id=min(kural.ELLE), korunsun=True)), kural.ByHand)
        with mock.patch.object(kural, "KURAL", False):
            self.assertIsNone(kural.witness(bound, a))


class StillValid(unittest.TestCase):
    def test_equivalent_faculties(self):
        for want, s in (("fakülteler", "Hukuk, iktisat fakültelerinden veya bunlara denkliği Yükseköğretim Kurulunca kabul edilen dört yıllık fakültelerden birini bitirmiş olmak."),
                        ("fakülteler", "İktisat fakültesinden veya YÖK'ün bunlara denk kabul ettiği dört yıllık fakültelerden mezun olmak."), ("bölümler", "Muhasebe ya da denkliği kabul edilen bölümlerden mezun olmak."),
                        ("", "Yurt içindeki ya da denkliği kabul edilen yurt dışındaki fakültelerden mezun olmak."), ("", "Yabancı okuldan alınan ve denkliği kabul edilen bölüm mezunu olmak."),
                        ("fakülteler", "Hukuk fakültesinden ya da bunlara denkliği yetkili makamlarca kabul edilen dört yıllık fakültelerden birini bitirmiş olmak."),
                        ("", "Hukuk fakültesinden ya da bunlara denkliği yetkili makamlarca kabul edilen öğretim kurumlarından mezun olmak."),
                        ("bölümler", "Maliye bölümünden ya da bu bölümlere eş değerliği Yükseköğretim Kurulu (YÖK) tarafından kabul edilmiş bölümlerden mezun olmak."),
                        ("", "Tablodaki programlardan mezun olmak; eş değer programlar kabul edilmez."), ("", "Tablodaki bölümlerden mezun olmak; eş değer sayılan bölümler dikkate alınmaz."),
                        ("", "İktisat fakültesi mezunu olmak.")):
            self.assertEqual(want, kural.equivalents({"metin": s, "kaynak": ""}).split(" ")[-1], s)

    def test_a_valid_document_lowers_nobody(self):
        for s in ("Özel Güvenlik Görevlisi Kimlik Kartının geçerlilik süresi son başvuru tarihi olan 11/01/2027 itibarıyla dolmamış olmalıdır.",
                  "D sınıfı sürücü belgesinin geçerlilik süresi dolmamış olmak.", "Psikoteknik belgesi geçerli olmak, yani 5 yılı dolmamış olmak.",
                  "Hijyen Belgesi üniversite veya Milli Eğitim Bakanlığı onaylı olmak.", "Hijyen Eğitimi Belgesinin e-Devlet üzerinden sorgulanabilir olması gerekir.",
                  "KPSS puanı son başvuru tarihi olan 11.01.2027 itibarıyla geçerli olmalıdır.", "Gemici veya Yağcı gemiadamı yeterlilik belgesinin geçerliliği devam ediyor olmalıdır."):
            self.assertTrue(kural.still_valid(s), s)
        for s in ("YDS/e-YDS puanının 2024, 2025 veya 2026 yılında yapılan sınavdan alınmış olması gerekir; 2023 ve öncesinin puanları kabul edilmez.",
                  "Dil şartını sınav belgesiyle karşılayanların belgesi, ilk başvuru tarihi olan 02.12.2026 itibarıyla 5 yıldan eski olmamalıdır.",
                  "İstenen mesleki deneyim süresinin tamamı mezuniyet tarihinden sonra kazanılmış olmalıdır; mezuniyetten önceki çalışmalar sayılmaz.",
                  "Gemiadamı yeterliliğiyle ilgili güncel ve uluslararası kuralların gerektirdiği bütün sertifikalara (STCW vb.) ve belgelere sahip olmak.",
                  "YDS veya e-YDS puanı, son başvuru tarihi olan 11.01.2027 itibarıyla son 5 yıl içinde alınmış olmalı; denk sınav belgesi kullanılıyorsa geçerlilik süresi dolmamış olmalıdır.",
                  "Lisans mezuniyet notunun 4 üzerinden en az 2,5 olması gerekir.", "Vücudunda görünecek şekilde dövmesi bulunmamak."):
            self.assertFalse(kural.still_valid(s), s)


    def test_a_condition_practically_everybody_meets(self):
        for s in ("Askerî okullardan ve Türk Silahlı Kuvvetlerinden her ne sebeple olursa olsun ilişiği kesilmemiş olmak.",
                  "Sözleşmeli erbaş/er veya bunların adayı iken sözleşmesi kendi kusuru nedeniyle idarece feshedilmemiş olmak gerekir.",
                  "Diğer okullardan disiplinsizlik nedeniyle çıkarılmamış olmak gerekir.", "Kapalı mekân, dar alan ve yükseklik gibi fobisi olmamak.",
                  "Hazine ve Maliye Müfettiş Yardımcılığı giriş sınavına daha önce hiç katılmamış veya en fazla iki kez katılmış olmak.",
                  "TCDD Müfettiş Yardımcılığı giriş sınavına ilk veya ikinci defa giriyor olmak; bu sınava daha önce iki kez girmiş olanlar başvuramaz.",
                  "Din İşleri Yüksek Kurulu uzman yardımcılığı yarışma sınavlarında iki defa başarısız olmamış olmak.",
                  "Başvuru için istenen belge ve sertifikalara, ilanın Resmî Gazete'de yayımlandığı tarihten önce sahip olmak.",
                  "Lisansüstü programda azami öğrenim süresini doldurmamış olmak."):
            self.assertTrue(kural.formality(s), s)
        for s in ("Başvuruda kullanılacak KPSS puanıyla (B) grubuna ait bir kadroya daha önce yerleştirilmemiş olmak.", "Vücudunda görünecek şekilde dövmesi bulunmamak.",
                  "6 ay veya daha fazla Devlet Hizmeti Yükümlülüğü bulunmamak.", "Yabancı dil puanı son beş yıl içinde yapılan bir sınavdan alınmış olmak.",
                  "En az iki kazı sezonunda, her sezonda en az 60 gün restoratör olarak çalışmış olmak.", "Deneyimin tamamı mezuniyetten önce değil sonra kazanılmış olmalıdır.",
                  "Belgelerin ilan tarihinden önce alınmış en az 3 yıllık deneyimi göstermesi gerekir.", "Doktora sonrasında 2 yıl yurtdışı tecrübesine sahip olmak.",
                  "Sınavlara hazırlık kurslarında en az iki yıl ders vermiş olmak.", "Yabancı dille ders verebiliyor olmak."):
            self.assertFalse(kural.formality(s), s)


class Language(unittest.TestCase):
    def test_on_since_the_owner_said(self):
        self.assertIs(kural.KURAL, True)

    def test_every_measure_is_explained_and_known_to_the_phone(self):
        for a in kural.ALAN:
            self.assertRegex(kural.SYSTEM, rf"\b{a}\b")
        phone = (Path(__file__).resolve().parents[3] / "kmp/core/src/commonMain/kotlin/app/kadro/analysis/MacRules.kt")
        if phone.exists():      # yalnız geliştirme klasöründe
            text = phone.read_text(encoding="utf-8")
            fields = text[text.index("val FIELDS"):text.index("val HEADINGS")]
            for a in set(kural.ALAN) - kural.EGITIM | {"egitim"}:
                self.assertIn(f'"{a}"', fields)
            for name, mine in (("HEADINGS", kural.HEADINGS), ("FIELD_KEYS", kural.FIELD_KEYS)):
                block = text[text.index(f"val {name} = mapOf("):]
                self.assertEqual(dict(re.findall(r'"(\w+)" to CondKey\.(\w+)', block[:block.index("\n    )")])), mine)
            work = (phone.parent.parent / "data/Work.kt").read_text(encoding="utf-8")
            jobs = re.findall(r'Job\((?:"(\w+)"|OTHER), "([^"]+)", "([^"]+)"\)', work)
            self.assertEqual({j or "diger": f"{label} {where}" for j, label, where in jobs}, kural.JOBS)
            history = (phone.parent / "WorkHistory.kt").read_text(encoding="utf-8")
            block = history[history.index("val filler = listOf("):]
            self.assertEqual(re.findall(r'"([^"]+)"', block[:block.index("\n    )")]), list(kural.JOB_FILLER))


if __name__ == "__main__":
    unittest.main()
