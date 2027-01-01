"""kural.py testleri: python -I yapay_zeka/test_kural.py. Ağa çıkmaz, okuyucuya istek atmaz."""
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakulte  # noqa: E402
import kalip  # noqa: E402
import kural  # noqa: E402
import lisans  # noqa: E402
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
        self.assertEqual([["ORTAOGRETIM"], ["ONLISANS"], ["ONLISANS"]], [w[0]["degerler"] for w in r["yollar"]])      # sonuncusu yakın ad: Adalet Meslek Yüksekokulu
        self.assertEqual("kontrol", one([m("ogrenim", "LISANS"), m("lise_turu", "MESLEK")], baslik="ogrenim")["sinif"])

    def test_a_lise_field_asked_alone_asks_everybody_for_that_lise(self):
        """1c716a33 (2026-12-28): "en az lise" ile "EML (…) mezunu olmak" ayrı şartlar; Anadolu liseli işletme mezunu "Tam Uygun" çıkıyordu."""
        every = ["ORTAOGRETIM", "ONLISANS", "LISANS", "YUKSEK_LISANS", "DOKTORA"]
        least, eml = s(1, [m("ogrenim", *every)], baslik="ogrenim"), [m("lise_turu", "MESLEK"), m("lise_alani", "Elektrik-Elektronik Teknolojisi")]
        rules, _ = out(least, s(2, eml, baslik="ogrenim"), p=post(education=["ORTAOGRETIM"], departments=[], any_department=True))
        self.assertEqual([[{"alan": "egitim", "degerler": ["ORTAOGRETIM"], "bolum": ["Elektrik-Elektronik Teknolojisi"], "lise": "MESLEK"}]], rules[0]["yollar"])
        # "… ya da ustalık belgesi": belge yolu üst mezuna da açık kalır.
        rules, _ = out(least, s(2, eml, [m("belge", "Elektrik ustalık belgesi")], baslik="ogrenim"), p=post(education=["ORTAOGRETIM"], departments=[], any_department=True))
        ways = [r for r in rules if any(x["alan"] == "belge" for w in r["yollar"] for x in w)][0]["yollar"]
        self.assertEqual([["ORTAOGRETIM"]], [w[0]["degerler"] for w in ways if w[0]["alan"] == "egitim" and w[0].get("lise")])
        # Düzeyi aynı yolda yazan şart olduğu gibi kalır: "lisenin X alanı ya da ön lisans".
        r = one([m("ogrenim", "ORTAOGRETIM", "ONLISANS"), *eml], baslik="ogrenim")
        self.assertIn({"alan": "egitim", "degerler": ["ONLISANS"], "her": True}, [w[0] for w in r["yollar"]])
        # Üst öğrenimin bölümü ayrı cümledeyse lise alanı yalnız liselinindir.
        rules, _ = out(s(1, [m("ogrenim", "ORTAOGRETIM", "ONLISANS")], baslik="ogrenim"), s(2, eml, [m("ogrenim", "ONLISANS"), m("bolum", "Adalet")], baslik="ogrenim"),
                       p=post(education=["ORTAOGRETIM", "ONLISANS"], departments=["Adalet"]))
        self.assertIn(["ONLISANS"], [w[0]["degerler"] for w in rules[0]["yollar"]])

    def test_names_of_one_paper(self):
        doc = kural.Compiler.documents
        self.assertEqual(["dogalgaz"], doc(["kalorifer"], "Doğalgaz Yakıtlı Kalorifer Ateşçisi sertifikası"))
        self.assertEqual(["kalorifer"], doc(["kalorifer"], "Katı, sıvı ve doğalgaz yakıtlı kalorifer ateşçisi belgesi"))
        self.assertEqual(["ismakinesi"], doc([], "İş Makineleri Operatörlük sertifikası"))
        self.assertEqual(["ismakinesi?"], doc(["ismakinesi"], "Kazıcı Yükleyici İş Makinesi Operatörlük Belgesi"))
        self.assertEqual(["ismakinesi", "myk?"], doc(["ismakinesi", "myk"], "İş Makinesi Operatörü MYK Mesleki Yeterlilik Belgesi"))
        self.assertEqual(["myk"], doc(["myk"], "MYK Mesleki Yeterlilik Belgesi"))
        for name in ("Yağcı gemiadamı yeterlilik belgesi", "Gemici gemiadamı yeterlilik belgesi", "Uzakyol Kaptanı yeterlilik belgesi", "Uzakyol Birinci Zabiti yeterlilik belgesi",
                     "Uzakyol İkinci Mühendisi/Makinisti yeterlilik belgesi", "Güverte Lostromosu gemiadamı yeterlilik belgesi",
                     "Usta Gemici", "Yağcı", "Makine Lostromosu", "Uzakyol 2. Mühendis", "Uzakyol Başmakinisti"):
            self.assertEqual(["gemiadami?"], doc([], name), name)      # telefon "belgenizin alanını kontrol edin" der
        self.assertEqual(["gemiadami"], doc([], "Gemiadamı yeterlilik belgesi"))
        self.assertEqual(["myk"], doc(["myk"], "Mesleki Yeterlilik Kurumunun verdiği Mesleki Yeterlilik Belgesi"))
        for name in ("Tren Makinisti yeterlilik belgesi", "Gemi Adamı Sağlık Raporu", "Kaptan şoför belgesi", "Makine Yağcılığı belgesi", "MYK Mesleki Yeterlilik Belgesi"):
            self.assertEqual([], doc([], name), name)

    def test_programs_shut_out(self):
        r = one([m("ogrenim", "LISANS"), m("bolum", "Hukuk", ek="haric")], baslik="ogrenim")
        self.assertEqual({"alan": "egitim", "degerler": ["LISANS"], "her": True, "haric": ["Hukuk"]}, r["yollar"][0][0])

    def test_a_way_that_cannot_hold_is_not_dropped_in_silence(self):
        self.assertEqual("kontrol", one([m("ogrenim", "LISANS")], [m("ogrenim", "LISANS"), m("ogrenim", "ONLISANS")], baslik="ogrenim")["sinif"])
        # Düzeyi ayrı iki cümlenin birbirini tutmayan birleşimleri olağandır; her yol bir birleşimde kaldığı sürece kural kurulur.
        rules, _ = out(s(1, [m("ogrenim", "LISANS")], [m("ogrenim", "ONLISANS")]), s(2, [m("ogrenim", "LISANS"), m("bolum", "Hukuk")], [m("ogrenim", "ONLISANS"), m("bolum", "Adalet")]))
        self.assertEqual([["Hukuk"], ["Adalet"]], [w[0]["bolum"] for w in rules[0]["yollar"][:2]])

    def test_engineering_as_a_whole_takes_every_engineering_programme(self):
        """İpekyolu Kalkınma Ajansı eafff0ab: listede "Mühendislik Bölümleri" yazınca adı "Mühendisliği" ile bitmeyen mühendislik bölümü dışarıda kalıyordu."""
        listed = lambda *v: one([m("ogrenim", "LISANS"), m("bolum", *v)], baslik="ogrenim")["yollar"][0][0]["bolum"]
        for whole in ("Mühendislik Bölümleri", "Mühendislik Fakültesi"):          # Emniyet 457ed8f1: Biyomühendislik mezunu eleniyordu
            got = listed(whole, "İşletme")
            self.assertEqual([whole, "İşletme"], got[:2])
            self.assertLessEqual({"Biyomühendislik", "Genetik ve Biyomühendislik", "Malzeme Bilimi ve Nano Mühendislik", "Mühendislik Bilimleri", "Mühendislik Programları"}, set(got))
            self.assertFalse([n for n in got[2:] if n.endswith("Mühendisliği") or "Öğretmenliği" in n])
        self.assertEqual(["Makine Mühendisliği", "İşletme"], listed("Makine Mühendisliği", "İşletme"))

    def test_religious_studies_are_the_faculties_of_the_regulation(self):
        """Diyanet 41e2076e, 209ca2b0: "dört yıllık dini yükseköğrenim" sorusu yönetmelikteki fakültelerle karşılaştırılır; ilahiyat mezunu "Kısmen" kalmaz."""
        level = s("a", [m("ogrenim", "LISANS")], baslik="ogrenim", metin="En az dört yıllık yükseköğrenim (lisans) mezunu olmak.")
        ask = lambda metin: out(level, s("b", sinif="kontrol", baslik="ogrenim", metin=metin))[0]
        r = ask("Mezun olunan en az dört yıllık programın dini yükseköğrenim programı olması gerekir.")
        self.assertEqual([("karsilastir", kural.DINI_BOLUM)], [(x["sinif"], x["yollar"][0][0]["bolum"]) for x in r])
        # Yönetmeliğin adını saymadığı din programları ayrı yoldadır (kontrol edin); fakülte adı yazılmaz, telefon bütün listeyi "kontrol"e çevirirdi.
        self.assertEqual(kural.DINI_YAKIN, r[0]["yollar"][1][0]["bolum"])
        self.assertFalse([n for n in kural.DINI_BOLUM if "Fakülte" in n])
        self.assertEqual({"karsilastir", "kontrol"}, {x["sinif"] for x in ask("Mezun olunan programın denizcilikle ilgili olması gerekir.")})

    def ways_of(self, *names, **k):
        r = one([m("ogrenim", "LISANS"), m("bolum", *names)], baslik="ogrenim")
        return [[x["bolum"] for x in w] for w in r["yollar"]]

    def test_a_name_close_to_the_one_asked_is_checked_not_refused(self):
        """2026-12-25: "Harita Mühendisliği" yazan kadro Geomatik mezununu eliyordu. Yakın adın yolu o mezunlara açılır, sonucu "kontrol edin"dir."""
        first, second = self.ways_of("Harita Mühendisliği")
        self.assertEqual([["Harita Mühendisliği"]], first)
        self.assertIn("Geomatik Mühendisliği", second[0])
        self.assertNotIn("Harita Mühendisliği", second[0])
        self.assertEqual(1, len(second[1]))
        for n in ("Harita Mühendisliği", "Geomatik Mühendisliği"):
            self.assertIn(n, second[1][0])
        self.assertNotRegex(second[1][0], r"[,;/()\-]")         # telefon tek satırı noktalamadan böler
        # İki ad da ilanda yazıyorsa ayrı yola gerek yoktur.
        self.assertEqual(1, len(self.ways_of("Kamu Yönetimi", "Siyaset Bilimi ve Kamu Yönetimi", "Fizik")))
        self.assertEqual(["Siyaset Bilimi ve Kamu Yönetimi"], self.ways_of("Kamu Yönetimi", "Fizik")[1][0][:1])
        self.assertEqual(1, len(self.ways_of("Çevre Mühendisliği", "Fizik")))

    def test_a_renamed_programme_is_checked_not_refused(self):
        """2026-12-25: YÖK'ün adını değiştirdiği program. ÖSYM iki adı aynı nitelik kodunda sayar; ilan yenisini yazınca eski adın mezunu eleniyordu."""
        for level, asked, mine in (("LISANS", "İç Mimarlık", "İç Mimarlık ve Çevre Tasarımı"), ("LISANS", "İktisat", "Ekonomi"), ("LISANS", "Fizyoterapi ve Rehabilitasyon", "Fizik Tedavi ve Rehabilitasyon"),
                                   ("LISANS", "Sağlık Yönetimi", "Sağlık Kurumları Yöneticiliği"), ("ONLISANS", "Büro Yönetimi ve Yönetici Asistanlığı", "Büro Yönetimi ve Sekreterlik"),
                                   ("ONLISANS", "İlk ve Acil Yardım", "Paramedik"), ("ONLISANS", "Yerel Yönetimler", "Mahalli İdareler"), ("ONLISANS", "Tıbbi Görüntüleme Teknikleri", "Radyoloji")):
            for a, b in ((asked, mine), (mine, asked)):
                r = one([m("ogrenim", level), m("bolum", a, "Fizik")], baslik="ogrenim")
                first, second = r["yollar"][0], r["yollar"][1]
                self.assertNotIn(b, first[0]["bolum"])
                self.assertIn(b, second[0]["bolum"])
                self.assertEqual(([level], 1), (second[1]["degerler"], len(second[1]["bolum"])))
        # Ad düzeyinde kalır: lisans adı önlisans mezununa yol açmaz.
        self.assertNotIn("Paramedik", str(one([m("ogrenim", "LISANS"), m("bolum", "İlk ve Acil Yardım", "Fizik")], baslik="ogrenim")))
        words = {lv: {kural.phone_name(p) for n in D.vocab.names[lv] for p in n.split(" / ")} for lv in kural.YAKIN}
        self.assertEqual([], [n for lv, groups in kural.YAKIN.items() for g in groups for n in g for p in n.split(" / ") if kural.phone_name(p) not in words[lv]])

    def test_a_single_name_with_a_comma_is_not_torn(self):
        """2026-12-25: telefon tek yazılan adı virgülden ve tireden böler; "Radyo, Televizyon ve Sinema" mezunu kendi kadrosunda eleniyordu."""
        for level, name, *line in (("LISANS", "Radyo, Televizyon ve Sinema", "Radyo Televizyon ve Sinema"), ("LISANS", "Maliye-Muhasebe", "Maliye Muhasebe"),
                                   ("ONLISANS", "Doğalgaz, Isıtma ve Sıhhi Tesisat", "Doğalgaz Isıtma ve Sıhhi Tesisat"),
                                   # Yedi sözcükten uzun tek satırı telefon şart saymaz, ilgisiz bölüme de "kontrol edin" derdi.
                                   ("LISANS", "Petrol-gaz Boru Hatlarının ve Depolarının Projelendirilmesi, İnşaası ve İşletilmesi")):
            ways = one([m("ogrenim", level), m("bolum", name)], baslik="ogrenim")["yollar"]
            self.assertEqual([[[name, name + " Programı"]], *([[x]] for x in line)], [[x["bolum"] for x in w] for w in ways if len(w) == 1])
        # Birkaç bölümü tek adda sayan yazım, ayraçlı ad ve telefonun tanıdığı ad olduğu gibi kalır; liste zaten bütün adları karşılaştırır.
        for names in (["İktisat, İşletme, Maliye"], ["Harita Mühendisliği (Geomatik Mühendisliği)"], ["Elektrik-Elektronik Mühendisliği"], ["Radyo, Televizyon ve Sinema", "Fizik"]):
            self.assertEqual([names], self.ways_of(*names)[0])
        r = one([m("ogrenim", "ORTAOGRETIM"), m("lise_alani", "Elektrik-Elektronik Teknolojisi")], baslik="ogrenim")
        self.assertEqual([["Elektrik-Elektronik Teknolojisi"]], [x["bolum"] for w in r["yollar"] for x in w])

    def test_the_single_line_is_one_name(self):
        """39c7a74d.8, 2026-12-25: telefon tek satırı "Fakülte", "Programları", "Kurumları" gibi sözlerde böler; ardındaki ad yalnız kalıp bire
        bir sayılıyor, o bölümün mezunu "kontrol edin" yerine "Uygun" görüyordu."""
        self.assertEqual("Adalet Meslek Yerel Yönetimler", kural.lone(["Adalet Meslek Yüksekokulu", "Yerel Yönetimler", "Yerel ve Yönetimler"]).replace(" ve ", " "))
        self.assertEqual("Mühendislik Endüstri ve Sistem Mühendisliği", kural.lone(["Mühendislik Programları", "Endüstri ve Sistem Mühendisliği"]))
        self.assertEqual("Adalet Meslek benzeri", kural.lone(["Adalet Meslek Yüksekokulu"]))       # tek ad kalsaydı o adın mezunu bire bir tutardı
        for lv in kural.YAKIN:
            for g in kural.YAKIN[lv]:
                line = kural.lone(g).split()
                self.assertGreaterEqual(len(line), 2, g)
                self.assertFalse([w for w in line if kural.CERCEVE.fullmatch(kural.phone_name(w))], g)

    def test_a_program_the_phone_lists_under_two_names(self):
        """Telefonun "A / B" kaydı tek programdır: ilan A'yı yazınca B'nin sözcükleriyle yazılmış bölümün mezunu elenmez, ona sorulur."""
        vocab = tuple(sorted(D.vocab.names["LISANS"]))
        for asked, mine in (("Deniz İşletmeciliği ve Yöneticiliği", "Denizcilik İşletmeleri Yönetimi"), ("Muhasebe ve Finansal Yönetim", "Muhasebe ve Finans Yönetimi"),
                            ("Malzeme Bilimi ve Nanoteknoloji Mühendisliği", "Malzeme Bilimi ve Nano Mühendislik")):
            [(names, line)] = kural.near([asked, "Fizik"], [], "LISANS", vocab)
            self.assertIn(mine, names)
            self.assertIn(kural.phone_name(mine), kural.phone_name(line))

    def test_close_names_do_not_change_from_run_to_run(self):
        """Telefonun listesi bir kümedir; yakın adların sırası çalıştırmadan çalıştırmaya değişince okuma boşuna yenileniyor, telefon onu yeniden
        indiriyordu (56609572, 2026-12-25)."""
        names, got = D.vocab.names["LISANS"], []
        for back in (False, True):
            with mock.patch.dict(D.vocab.names, {"LISANS": sorted(names, reverse=back)}):
                got.append(self.ways_of("Peyzaj Mimarlığı ve Kentsel Tasarım", "Bankacılık ve Finansman", "Cam ve Seramik Tasarımı"))
        self.assertGreater(len(got[0]), 1)
        self.assertEqual(got[0], got[1])

    def test_the_department_is_asked_once(self):
        """28c551aa.7: puan türü bölüme bağlı kadroda aynı bölüm adı sorusu hem öğrenimde hem KPSS'de puan düşürüyordu."""
        school = [m("ogrenim", "LISANS"), m("bolum", "Kamu Yönetimi", "Hukuk")]
        rules, _ = out(s(1, school, baslik="ogrenim"), s(2, [m("kpss", "P3", en_az=70), *school], baslik="kpss"))
        kpss, edu = sorted(rules, key=lambda r: r["baslik"] != "kpss")
        self.assertEqual([1, 2], [sum(x["alan"] == "egitim" for x in w) for w in edu["yollar"]])
        self.assertEqual([1, 1], [sum(x["alan"] == "egitim" for x in w) for w in kpss["yollar"]])
        self.assertIn("Siyaset Bilimi ve Kamu Yönetimi", str(kpss["yollar"][1]))
        # Öğrenim şartı bölüm saymıyorsa soruyu KPSS satırı sorar.
        rules, _ = out(s(1, [m("ogrenim", "LISANS")], baslik="ogrenim"), s(2, [m("kpss", "P3", en_az=70), *school], baslik="kpss"))
        self.assertEqual([1, 2], [sum(x["alan"] == "egitim" for x in w) for r in rules if r["baslik"] == "kpss" for w in r["yollar"]])

    def test_an_agriculture_faculty_makes_agricultural_engineers(self):
        ways = self.ways_of("Ziraat Mühendisliği")
        self.assertIn("Zootekni", ways[1][0])
        self.assertEqual(1, len(self.ways_of("Zootekni")))                              # tersi doğru değil
        self.assertNotIn("Zootekni", str(self.ways_of("Ziraat Mühendisliği", "Bahçe Bitkileri")))   # ilan bölümleri kendisi saymış

    def test_the_same_words_in_another_order_are_checked_not_refused(self):
        """2026-12-25: telefon bir listede yalnız bire bir aynı adı alır. Sırası ya da eki başka yazılmış ad 110 çiftte "Uygun Değil"di."""
        for asked, mine in (("Halkla İlişkiler ve Reklamcılık", "Reklamcılık ve Halkla İlişkiler"), ("Fotoğraf ve Grafik Sanatlar", "Fotoğraf ve Grafik Sanatları"),
                            ("Uluslararası İşletmecilik", "Uluslararası İşletme"), ("Radyo, Tv ve Sinema", "Radyo, Sinema ve Televizyon / Radyo, Televizyon ve Sinema / Radyo-televizyon, Sinema")):
            for a, b in ((asked, mine), (mine, asked)):
                ways = self.ways_of(a, "Fizik")
                self.assertEqual(2, len(ways), a)
                self.assertNotIn(b, ways[0][0])          # "Tam Uygun" değil
                self.assertIn(b, ways[1][0])
                for name in b.split(" / "):
                    self.assertIn(kural.phone_name(name), kural.phone_name(ways[1][1][0]))
                self.assertNotIn("Fizik", ways[1][0])
        self.assertEqual(1, len(self.ways_of("Fizik", "Kimya")))
        # Önlisans adları önlisans yoluna girer; üst mezuna kapalı kadro bu yolda da kapalıdır.
        r = one([m("ogrenim", "ONLISANS", ek="ust_olmaz"), m("bolum", "Turizm ve Seyahat İşletmeciliği", "Muhasebe")], baslik="ogrenim")
        self.assertEqual([("ONLISANS", "ust_olmaz")] * 3, [(x["degerler"][0], x.get("ek")) for w in r["yollar"] for x in w])
        self.assertIn("Seyahat ve Turizm İşletmeciliği", r["yollar"][1][0]["bolum"])

    def test_a_close_name_the_post_shuts_out_stays_out(self):
        r = one([m("ogrenim", "LISANS"), m("bolum", "Kamu Yönetimi", "Fizik"), m("bolum", "Siyaset Bilimi ve Kamu Yönetimi", ek="haric")], baslik="ogrenim")
        self.assertEqual(1, len(r["yollar"]))

    def test_close_names_never_cost_the_rule(self):
        """Yol sayısı sınırı aşılıyorsa yakın adlar bırakılır, kural kalır."""
        ways = [[m("ogrenim", "LISANS"), m("bolum", "Harita Mühendisliği"), m("belge", f"Belge {n}")] for n in range(kural.MAX_WAYS)]
        self.assertEqual(("karsilastir", kural.MAX_WAYS), (lambda r: (r["sinif"], len(r["yollar"])))(one(*ways, baslik="belge")))

    def test_a_translator_keeps_the_language(self):
        """2026-12-25: "İngilizce Mütercim ve Tercümanlık" kadrosunda Almanca mütercim "Tam Uygun" görüyordu; telefon ayraç içini okumaz."""
        ways = self.ways_of("İngilizce Mütercim ve Tercümanlık", "Mütercim-tercümanlık (ingilizce)")
        self.assertEqual("İngilizce Mütercim ve Tercümanlık", ways[0][0][0])
        self.assertFalse([n for n in ways[0][0] if "(" in n])
        self.assertEqual(["Mütercim-tercümanlık (ingilizce)", "Mütercim Tercümanlık", "Çeviribilim", "Çeviribilimi"], ways[1][0])
        # İki dilli ad ikizler sözlüğünden gelmediyse (ilk okumanın listesi) yakın addır: aranan dil içinde yazıyor.
        both = "İngilizce, Fransızca Mütercim ve Tercümanlık"
        read = lambda *v: kural.Compiler.translators(list(v), {*v})[1][0][0]
        self.assertIn(both, read("İngilizce Mütercim ve Tercümanlık", "Mütercim-tercümanlık (ingilizce)"))
        self.assertNotIn(both, read("Almanca Mütercim ve Tercümanlık", "Mütercim-tercümanlık (ALMANCA)"))
        self.assertEqual(["Almanca Mütercim ve Tercümanlık"], self.ways_of("Mütercim-tercümanlık (ALMANCA)")[0][0])
        self.assertNotIn("İngilizce, Fransızca Mütercim ve Tercümanlık", str(self.ways_of("Mütercim-tercümanlık (ALMANCA)")))
        # Çeviribilim yalnız İngilizce, Almanca ve Fransızcada bir lisans programının adıdır: Arapça mütercim kadrosunda yakın ad sayılmaz.
        self.assertIn("Çeviribilim", str(self.ways_of("Almanca Mütercim ve Tercümanlık")))
        self.assertNotIn("Çeviribilim", str(self.ways_of("Arapça Mütercim ve Tercümanlık")))
        many = self.ways_of("Mütercim-tercümanlık (ingilizce-fransızca)", "Fizik")
        self.assertEqual((1, ["Mütercim-tercümanlık (ingilizce-fransızca)", "Fizik"]), (len(many), many[0][0][:2]))
        # Yanında başka bölüm de sayılınca o bölümün yakın adı atlanmaz (26a56a30 zabıta: "Turizm İşletmeciliği ve Otelcilik").
        self.assertIn("Turizm İşletmeciliği ve Otelcilik", str(self.ways_of("Mütercim-tercümanlık (ingilizce)", "Turizm ve Otel İşletmeciliği")[2]))

    def test_the_years_of_a_score_that_must_be_valid(self):
        """2026-12-25: "KPSS puanı son başvuru günü geçerli olmalı" cümlesinde 2025 puanı da 2022 puanı da aynı "kontrol edin"i görüyordu."""
        score = s(1, [m("kpss", "P3", en_az=70)], baslik="kpss", metin="KPSS P3 puan türünden en az 70 puan almış olmak.")
        valid = s(2, sinif="kontrol", baslik="kpss", metin="KPSS puanının son başvuru tarihi itibarıyla geçerlilik süresi dolmamış olmalıdır.")
        def years(rng, *sartlar):
            rec = {"read_at": "2026-12-25T00:00:00Z", "range": rng, "result": {"positions": [post(kpss_types=["P3"], min_score=70)]}}
            with mock.patch.object(kural, "differences", lambda *_: []):
                done, _ = kural.compiled(rec, kural.check(raw(*sartlar), 1)[0], D, TABLE)
            return [(r["sinif"], [x.get("ek") for w in r.get("yollar") or [] for x in w]) for r in done["result"]["kurallar"]["sartlar"]]
        self.assertEqual([("karsilastir", ["2025,2026"]), ("bilgi", [])], years("22 Aralık - 31 Aralık", score, valid))
        self.assertEqual([("karsilastir", ["2025,2026"]), ("bilgi", [])], years("28 Aralık - 11 Ocak", score, valid))
        self.assertEqual([("karsilastir", [None])], years("22 Aralık - 31 Aralık", score))                # geçerlilikten söz etmiyor
        self.assertEqual(("karsilastir", [None]), years("", score, valid)[0])                              # son gün bilinmiyor
        said = s(1, [m("kpss", "P3", en_az=70, ek="2026")], baslik="kpss", metin="2026 KPSS P3 en az 70.")
        self.assertEqual(("karsilastir", ["2026"]), years("22 Aralık - 31 Aralık", said, valid)[0])        # yılı ilan yazmış
        self.assertEqual("", kural.valid_years(kural.dt.date(2027, 9, 10)))
        self.assertEqual("2025,2026", kural.valid_years(kural.dt.date(2027, 7, 31)))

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

    def test_technical_maintenance_is_not_the_care_of_people(self):
        # Telefonun "bakim" başlığı hasta, yaşlı ve çocuk bakımıdır (2026-12-25, 39c7a74d: hasta bakıcının yılları veri merkezi işine sayılıyordu).
        jobs = lambda text, *isler: one([m("deneyim", text, en_az=1080, isler=list(isler))], baslik="deneyim")["yollar"][0][0]["isler"]
        self.assertEqual(["elektrik"], jobs("Kesintisiz güç kaynaklarının bakım ve onarımı", "elektrik", "bakim"))
        self.assertEqual(["diger"], jobs("Asansör bakım ve onarımı", "bakim"))
        for care in ("Hasta bakımı", "Yaşlı ve engelli bakım personeli", "Evde bakım hizmetleri", "Çocuk bakıcılığı"):
            self.assertEqual(["saglik", "bakim"], jobs(care, "saglik", "bakim"), care)

    def test_a_post_that_asks_no_school_says_so_to_the_phone(self):
        # Telkari Ustası (a6777a43): söz yazılmazsa telefon ilkokul mezununa "bu kadro ilköğretim mezuniyeti istiyor" diyordu.
        every = [m("ogrenim", "ILKOGRETIM", "ORTAOGRETIM", "ONLISANS", "LISANS", "YUKSEK_LISANS", "DOKTORA"), m("bolum", ek="her")]
        def okul(metin):
            rec = {"result": {"positions": [post(education=[], departments=[], okul="ORTAOKUL")]}}
            with mock.patch.object(kural, "differences", lambda *_: []):
                return kural.compiled(rec, kural.check(raw(s(1, every, baslik="ogrenim", metin=metin)), 1)[0], D, TABLE)[0]["result"]["positions"][0].get("okul")
        self.assertEqual("YOK", okul("Bu kadro için ilanda öğrenim şartı yazmıyor."))
        self.assertEqual("ILKOGRETIM", okul("Piyade Branşı için en az ilköğretim okulu veya yurt dışındaki dengi okul mezunu olmak gerekir."))
        self.assertEqual("ILKOKUL", okul("En az ilkokul mezunu olmak."))
        self.assertIsNone(okul("En az lise mezunu olmak."))
        self.assertEqual("ILKOGRETIM", okul("En az ilköğretim mezunu olmak."))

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

    def setUp(self):
        # Öğretim üyesi kadrosunun son adımı Faculty sınıfında denenir; buradaki akademik testler ondan önceki adımlara bakar.
        before = mock.patch.object(kural.Compiler, "faculty", staticmethod(lambda rules, post: rules))
        before.start()
        self.addCleanup(before.stop)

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

    def test_the_military_university_follows_its_own_regulation(self):
        """Milli Savunma Üniversitesi, efc05ca3, 2026-12-25: "Urdu Dili ve Edebiyatı lisans mezunu olmak" isteyen öğretim görevlisi
        kadrosunda telefon YÖK'ün tezli yüksek lisans şartını ekleyip lisans mezununu eliyordu."""
        def rules(rank, institution, *sartlar, **row):
            rec = {"institution": institution, "result": {"positions": []}, "akademik": {"rows": [{"rank": rank, "fields": ["Urdu Dili ve Edebiyatı"], **row}]}}
            return kural.compiled(rec, kural.check(raw(*sartlar), 1)[0], D, TABLE)[0]["akademik"]["kurallar"]["sartlar"]
        MSU, level = "MİLLİ SAVUNMA ÜNİVERSİTESİ", s(1, [m("ogrenim", "LISANS"), m("bolum", "Urdu Dili ve Edebiyatı")], baslik="ogrenim")
        asked = lambda r: [[x["degerler"] for x in w if x["alan"] in ("akademik_derece", "akademik_ogrenci")] for w in r[0]["yollar"]]
        self.assertTrue(all(["LISANS", "TEZSIZ_YUKSEK_LISANS"] in w for w in asked(rules("OGRETIM_GOREVLISI", MSU, level, degree="LISANS"))))
        self.assertFalse(any(asked(rules("OGRETIM_GOREVLISI", "ANKARA ÜNİVERSİTESİ", level, degree="LISANS"))))
        master = s(1, [m("akademik_derece", "TEZLI_YUKSEK_LISANS"), m("akademik_alan", "Urdu Dili ve Edebiyatı", ek="YUKSEK_LISANS")], baslik="akademik")
        ways = rules("ARASTIRMA_GOREVLISI", MSU, master)[0]["yollar"]
        self.assertEqual([False] * (len(ways) - 1) + [True], [any(x["alan"] == "akademik_ogrenci" for x in w) for w in ways])

    def test_two_names_of_one_medical_branch(self):
        """2026-12-25: ilan "Fiziksel Tıp ve Rehabilitasyon", uzmanın profili "Fizik Tedavi ve Rehabilitasyon": kendi kadrosunda "alan uymuyor"du."""
        self.assertIn("Fizik Tedavi ve Rehabilitasyon", kural.also("Fiziksel Tıp ve Rehabilitasyon"))
        self.assertIn("Psikiyatri", kural.also("Ruh Sağlığı ve Hastalıkları Anabilim Dalı"))
        self.assertIn("Kulak Burun Boğaz Hastalıkları", kural.also("Kulak Burun, Boğaz Hastalıkları"))
        self.assertEqual([], kural.also("Tarih"))
        ways = self.academic(s(1, [m("akademik_derece", "TIPTA_UZMANLIK"), m("akademik_alan", "Göz Hastalıkları", ek="DOKTORA")], baslik="akademik"), fields=["Göz Hastalıkları", "Tıp"])
        self.assertTrue(any("Oftalmoloji" in x["degerler"] for w in ways[0] for x in w if x["alan"] == "akademik_alan"))
        # Adın parçası değişmişse o ad başka bir alandır.
        for n in ("Göz", "Hastalıkları", "Çocuk Cerrahi", "Klinik Mikrobiyoloji"):
            self.assertEqual([], kural.also(n), n)
        for a, b in (("Tıbbi Onkoloji", "Medikal Onkoloji"), ("Klasik Türk Edebiyatı", "Eski Türk Edebiyatı"), ("PSİKOLOJİK DANIŞMA VE REHBERLİK ANABİLİM DALI", "Rehberlik ve Psikolojik Danışmanlık"),
                     ("Veterinerlik Cerrahisi", "Veteriner Cerrahi"), ("Veteriner İç Hastalıkları", "Veterinerlik İç Hastalıkları"), ("Ağız, Diş ve Çene Cerrahisi", "Ağız Diş ve Çene Cerrahisi")):
            self.assertIn(b, kural.also(a))
        self.assertEqual([], kural.also("Veteriner Hekimliği"))

    def test_the_branch_of_a_medical_specialist(self):
        """Ağrı, Kırklareli, Gaziantep … 2026-12-25: "Radyoloji alanında tıpta uzmanlık". Yalnız derece kalırsa doktoralı veteriner de geçer."""
        branch = {"alan": "akademik_alan", "degerler": ["Kardiyoloji"], "ek": "DOKTORA"}
        for extra in ([], [m("belge", "Kardiyoloji yan dal uzmanlık belgesi")]):
            ways = self.academic(s(1, [m("akademik_derece", "TIPTA_UZMANLIK"), *extra], baslik="akademik"), fields=["Kardiyoloji"])
            self.assertEqual([[[{"alan": "akademik_derece", "degerler": ["TIPTA_UZMANLIK"]}, branch]]], ways)
        # Doktora yolunun alanı kendi yazdığıdır; ALES'ten muaf uzmanın dalı sorulmaz.
        ways = self.academic(s(1, [m("akademik_derece", "TIPTA_UZMANLIK")], [m("akademik_derece", "DOKTORA"), m("akademik_alan", "Farmakoloji", ek="DOKTORA")], baslik="akademik"), fields=["Tıbbi Farmakoloji", "Farmakoloji"])[0]
        self.assertEqual([["Tıbbi Farmakoloji", "Farmakoloji"], ["Farmakoloji"]], [y[1]["degerler"] for y in ways])
        ales = s(1, [m("ales", "SAYISAL", en_az=70)], [m("akademik_derece", "TIPTA_UZMANLIK")], baslik="akademik")
        self.assertEqual([{"alan": "akademik_derece", "degerler": ["TIPTA_UZMANLIK"]}], self.academic(ales, fields=["Radyoloji"])[0][1])

    def test_physical_medicine_is_not_physiotherapy(self):
        """64b2ce67.a82, db0ba078.a26: uzmanlığın günlük adı "Fizik Tedavi ve Rehabilitasyon" fizyoterapistin de lisans bölümüdür; bu ad yalnız
        profilinde Tıp yazana yeter."""
        ways = self.academic(s(1, [m("akademik_derece", "DOCENTLIK"), m("akademik_alan", "Fiziksel Tıp ve Rehabilitasyon", ek="DOCENTLIK")], baslik="akademik"))[0]
        self.assertEqual([["Fiziksel Tıp ve Rehabilitasyon"]], [x["degerler"] for x in ways[0][1:]])
        self.assertEqual([["Fizik Tedavi ve Rehabilitasyon", "Fizik Tedavi ve Rehabilitasyon Anabilim Dalı"], ["Tıp", "Tıp Doktorluğu"]], [x["degerler"] for x in ways[1][1:]])
        self.assertEqual([["Fizik Tıp ve Rehabilitasyon", "Fizik Tıp ve Rehabilitasyon Anabilim Dalı"]], [x["degerler"] for x in ways[2][1:]])     # hekimin adı, kimseyle karışmaz
        self.assertEqual(3, len(ways))
        # f0271708.a16: ilan günlük adı kendisi yazıp uzmanlık belgesi istiyor; telefon doktorayı uzmanlıktan ayıramaz. Fizyoterapistin doktora kadrosu açık kalır.
        for degree, gate in (("TIPTA_UZMANLIK", [["Tıp", "Tıp Doktorluğu"]]), ("DOKTORA", [])):
            ways = self.academic(s(1, [m("akademik_derece", degree), m("akademik_alan", "Fizik Tedavi ve Rehabilitasyon", ek="DOKTORA")], baslik="akademik"))[0]
            self.assertEqual([["Fizik Tedavi ve Rehabilitasyon"]] + gate, [x["degerler"] for x in ways[0][1:]])
            self.assertTrue(all({"Fiziksel Tıp ve Rehabilitasyon", "Fizik Tıp ve Rehabilitasyon"} & {*w[1]["degerler"]} and len(w) == 2 for w in ways[1:]), ways)
        # Lisans bölümü olarak uzmanlığın adı yazılmaz, fizyoterapistin kendi kadrosu olduğu gibi kalır.
        self.assertNotIn("Fizik Tedavi", str(self.academic(s(1, [m("bolum", "Fiziksel Tıp ve Rehabilitasyon")], baslik="ogrenim"))[0]))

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
        """Telefon ayraç içini atar: "İç Hastalıkları (Hematoloji)" kadrosunda dalı olmayan iç hastalıkları doçenti "Tam Uygun"du (64b2ce67,
        2026-12-25). Dal adın kendi sözü olur, dıştaki alan "kontrol edin" görür; dalı yazan aday kendi yolundan tutar (eae62ef8)."""
        def names(*asked):
            return [y[1]["degerler"] for y in self.academic(s(1, [m("akademik_derece", "DOKTORA"), m("akademik_alan", *asked, ek="DOKTORA")], baslik="akademik"))[0]]
        self.assertEqual([["Felsefe ve Din Bilimleri Mantık"], ["Mantık"]], names("Felsefe ve Din Bilimleri (Mantık)"))
        self.assertEqual([["İç Hastalıkları Hematoloji"], ["Hematoloji"]], names("İç Hastalıkları (Hematoloji)"))        # "Dahiliye" de "İç Hastalıkları" da yetmez
        self.assertEqual([["Temel İslam Bilimleri Hadis", "Hadis"], ["Temel İslam Bilimleri Hadis"]], names("Temel İslam Bilimleri Bölümü (Hadis)", "Hadis"))
        for whole in (["İşletme (İngilizce)"], ["İktisat (Tezli)"], ["Hadis"], ["Tezhip (SÜSLEME)"], ["Kimya (%30 İngilizce)"]):
            self.assertEqual([whole], names(*whole))

    def test_other_spellings_of_a_field(self):
        """Dokuz denetçinin bulduğu, telefonun kendisiyle eş saymadığı adlar (2026-12-25)."""
        def names(*asked, **row):
            return [y[1]["degerler"] for y in self.academic(s(1, [m("akademik_derece", "DOKTORA"), m("akademik_alan", *asked, ek="DOKTORA")], baslik="akademik"), **row)[0]]
        self.assertEqual([["Pediyatrik Endokrinoloji"], ["Çocuk Endokrinolojisi"], ["Çocuk Endokrinoloji"], ["Pediatrik Endokrinoloji"]], names("Pediyatrik Endokrinoloji"))
        self.assertEqual([["Çocuk Nefroloji"], ["Çocuk Nefrolojisi"], ["Pediatrik Nefroloji"]], names("Çocuk Nefroloji"))
        self.assertEqual([["Petrol ve Doğalgaz Mühendisliği"], ["Petrol ve Doğal Gaz Mühendisliği"]], kural.spellings(["Petrol ve Doğalgaz Mühendisliği"]))
        self.assertEqual([["Sayısal Yöntemler"], ["Sayısal Yöntemler", "Sayısal Yöntemler Anabilim Dalı"]], names("Sayısal Yöntemler"))
        self.assertEqual([["Eğitim Programları ve Öğretim"], ["Eğitim Programları ve Öğretim", "Eğitim Programları ve Öğretim Anabilim Dalı"]], names("Eğitim Programları ve Öğretim"))
        self.assertEqual([["Yakınçağ Tarihi"], ["Yakın Çağ Tarihi"]], kural.spellings(["Yakınçağ Tarihi"]))
        self.assertEqual([["Orta Çağ Tarihi", "Dilbilimi"], ["Orta Çağ Tarihi", "Dilbilimi", "Ortaçağ Tarihi", "Dil Bilimi", "Dilbilim"]], kural.spellings(["Orta Çağ Tarihi", "Dilbilimi"]))
        # Geniş alan, listede olsa da kendi yolunda durur; tek adın ikizi listeyi iki ad yapsa da tek ad ayrı yol kalır.
        self.assertEqual([["Tıp Tarihi ve Etik", "Sağlık"], ["Sağlık"]], names("Tıp Tarihi ve Etik", "Sağlık"))
        self.assertEqual([["Makro İktisat", "Makroiktisat"], ["Makro İktisat"]], names("Makro İktisat", fields=["Makroiktisat"], rank="OGRETIM_GOREVLISI"))
        # Telefon tek adı tireden böler: "Matematik-Bilgisayar" tek ad olarak yazılırsa Matematik mezunu da "Tam Uygun" çıkardı.
        two = ["Matematik-Bilgisayar", "Matematik ve Bilgisayar"]
        self.assertEqual([two], kural.spellings(two, True))
        for plain in (["Kardiyoloji"], ["Genel Cerrahi"], ["Tarih"], ["Kamu Hukuku", "Özel Hukuk"], ["Coğrafya Öğretmenliği"]):
            self.assertEqual([plain], kural.spellings(plain))

    def test_the_same_field_asked_twice_in_one_way(self):
        """"… alanında yüksek lisans ve doktora yapmış olmak" tek yolda yazılınca iki ölçü birlikte öteki yazıma geçer; öğrenim ölçülü yol da."""
        twice = [m("akademik_alan", "Makro İktisat", ek="YUKSEK_LISANS"), m("akademik_alan", "Makro İktisat", ek="DOKTORA")]
        spelt = lambda way: [x["degerler"][0] for x in way if x["alan"] == "akademik_alan"]
        self.assertEqual([["Makro İktisat"] * 2, ["Makroiktisat"] * 2], [spelt(w) for w in self.academic(s(1, twice, baslik="akademik"))[0]])
        ways = self.academic(s(1, [m("bolum", "İktisat"), *twice], baslik="akademik"))[0]
        self.assertEqual([["Makro İktisat"] * 2, ["Makroiktisat"] * 2], [spelt(w) for w in ways])
        self.assertEqual([["İktisat"]] * 2, [w[0]["bolum"] for w in ways])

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
        self.assertEqual([["Kardiyoloji"]], lists(s(1, [m("akademik_alan", "Kardiyoloji", ek="DOKTORA")], baslik="akademik")))
        self.assertEqual([["Fizik", "Kimya"]], lists(s(1, [m("bolum", "Fizik", "Kimya")], baslik="ogrenim"), academic=False))

    def test_a_long_list_writes_each_name_once(self):
        """640062c2, 543dee8e (2027-01-01): "Mühendislik" isteyen satırın 161 adı dokuzar biçimiyle 50 bin harf tutuyordu."""
        many = [f"Kimya{chr(97 + k)}" for k in range(kural.UZUN - 1)]
        rec = lambda names: {"akademik": {"rows": [{}], "kurallar": {"sartlar": [{"yollar": [[{"alan": "akademik_alan", "degerler": list(names)}]]}]}}}
        done = lambda names: kural.typed_names(rec(names))["akademik"]["kurallar"]["sartlar"][0]["yollar"][0][0]["degerler"]
        self.assertEqual(len(kural.FORMS) + 1, sum(len(x.split("/")) for x in done(many)) // len(many))
        # Telefon "X Anabilim Dalı" maddesini hem öyle hem "X" diye okur; içinde çerçeve sözcüğü olan adın kendisi de kalır.
        self.assertEqual([f"{x} Anabilim Dalı" for x in many] + ["Dil Bilimi Anabilim Dalı/Dilbilim Anabilim Dalı", "Okul Öncesi Öğretmenliği", "Okul Öncesi Öğretmenliği Anabilim Dalı", "Tıp Fakültesi"],
                         done(many + ["Dil Bilimi / Dilbilim", "Okul Öncesi Öğretmenliği", "Tıp Fakültesi"]))
        self.assertEqual(done(many + ["Hadis (Temel İslam)"])[-1], "Hadis Anabilim Dalı")
        # Şartın iki yolunda aynı ölçü: birinci yolda uzatılan liste ikinci yolda uzun sayılmaz.
        one = {"alan": "akademik_alan", "degerler": many[:13]}
        kural.typed_names({"akademik": {"rows": [{}], "kurallar": {"sartlar": [{"yollar": [[one], [one]]}]}}})
        self.assertEqual(many[:13], one["degerler"][:13])

    def test_every_engineer_where_the_field_is_engineering(self):
        """Boğaziçi 93d1b720: "Fizik, Kimya … veya Mühendislik alanlarından birinde"; hiçbir mühendisin alanı eşleşmiyordu."""
        def names(*asked):
            return self.academic(s(1, [m("akademik_derece", "TEZLI_YUKSEK_LISANS"), m("akademik_alan", *asked, ek="YUKSEK_LISANS")], baslik="akademik"))[0][0][1]["degerler"]
        some = names("Fizik", "Mühendislik")
        for one in ("Fizik", "Mühendislik", "Makine Mühendisliği", "Elektrik-elektronik Mühendisliği", "Malzeme Bilimi ve Nano Mühendislik"):
            self.assertIn(one, some)
        self.assertFalse([n for n in some if "Öğretmenliği" in n or " / " in n])
        self.assertEqual(["Katıhal Fiziği", "Nükleer Fizik"], names("Katıhal Fiziği", "Nükleer Fizik"))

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
        paper = s(4, [m("belge", "Proje Yönetimi sertifikası")], baslik="belge", metin="Proje yönetimi.")
        rules, _ = out(years, paper, *skill)
        self.assertEqual(["karsilastir"] * 4, [r["sinif"] for r in rules])
        self.assertEqual([["deneyim"]] * 2, [[k["alan"] for w in r["yollar"] for k in w] for r in rules[2:]])
        self.assertEqual(["ozel", "belge"], [r["baslik"] for r in rules[2:]])       # telefon "belge şartı yok" demez
        # Belge istenmiyorsa ayrı soru olarak durur; süresi sayılabilen işin yanına da konmaz: orada telefon "tamam" der.
        self.assertEqual(["karsilastir", "kontrol", "kontrol"], [r["sinif"] for r in out(years, *skill)[0]])
        plain = s(3, [m("deneyim", "Temizlik işleri", en_az=1080, isler=["temizlik"])], baslik="deneyim")
        self.assertEqual(["karsilastir", "karsilastir", "kontrol", "kontrol"], [r["sinif"] for r in out(plain, paper, *skill)[0]])

    def test_a_paper_beside_work_the_phone_does_not_know(self):
        """Listede olmayan belge (20) ve başlığı "Diğer" olan iş (15): her şartı sağlayan aday bile "Az Uygun" görüyordu (2026-12-25, 09dd9cc9)."""
        paper = s(1, [m("belge", "Proje Yönetimi sertifikası")], baslik="belge", metin="Proje Yönetimi sertifikası.")
        both = s(1, [m("belge", "Proje Yönetimi sertifikası"), m("belge", "Proje Tasarımı sertifikası")], baslik="belge", metin="İki sertifika.")
        for asked in (paper, both):
            for jobs in (["diger"], ["insaat", "diger"]):
                rules, _ = out(asked, s(2, [m("deneyim", "Mimarlık", en_az=360, isler=jobs)], baslik="deneyim", metin="Bir yıl."))
                self.assertEqual([("kontrol", True), ("karsilastir", True)], [(r["sinif"], "yollar" in r) for r in rules])     # belge yine sorulur, telefon "belge şartı yok" demez
        for alone in ([paper], [paper, s(2, [m("deneyim", "Temizlik işleri", en_az=360, isler=["temizlik"])], baslik="deneyim")],
                      [s(1, [m("belge", "Özel güvenlik kimlik kartı")], baslik="belge"), s(2, [m("deneyim", "Tanker", en_az=360, isler=["diger"])], baslik="deneyim")]):
            self.assertEqual({"karsilastir"}, {r["sinif"] for r in out(*alone)[0]})
        # Uzakyol Kaptanı belgesi (10) deniz hizmetinin (15) yanında karşılaştırılır: gemiadamı belgesi olmayan elenir, kaptan "Kısmen Uygun" görür.
        sea = [s(1, [m("belge", "Uzakyol Kaptanı yeterlilik belgesi")], baslik="belge"), s(2, [m("deneyim", "deniz hizmeti", en_az=1080, isler=["diger"])], baslik="deneyim")]
        self.assertEqual({"karsilastir"}, {r["sinif"] for r in out(*sea)[0]})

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

    def test_a_type_the_level_already_says(self):
        """TCDD Taşımacılık 849a2ff7, 2026-12-31: ilk okuma "KPSS sonuç belgesi" yazmış, türünü yazmamış; kadro kuralsız kalıyor, telefon "KPSS genellikle
        aranmaz" diyordu. Ön lisansta P93, lisede P94 düzeyden bellidir."""
        p93 = s(2, [m("kpss", "P93", ek="2026")], baslik="kpss")
        two = s(1, [m("ogrenim", "ONLISANS")], baslik="ogrenim")
        def apart(*texts, rule=p93, level=two, general=(), **k):
            rec = {"result": {"positions": [post(**dict({"education": ["ONLISANS"], "other_conditions": list(texts)}, **k))], "general_conditions": list(general)}}
            done, warn = kural.compiled(rec, kural.check(raw(level, rule), 1)[0], D, TABLE)
            self.assertEqual(bool(warn), "kural" not in done["result"]["positions"][0])
            return " ".join(warn)
        paper = "Belge: KPSS sonuç belgesi (30.10.2026 açıklama tarihli)"
        self.assertEqual("", apart(paper))
        self.assertEqual("", apart(general=["İlanlara il düzeyinde KPSS puanıyla başvuru kabul edilir"]))
        self.assertIn("ilk okumada yok", apart("Belge: diploma"))
        for no in ("KPSS şartı aranmamaktadır.", "KPSS puanı istenmemektedir.", "KPSS şartı yoktur.", "KPSS puanı olmayan adaylar da başvurabilir."):
            self.assertIn("ilk okumada yok", apart(no), no)
        # Tür kadronun düzeyinin değilse ya da düzeyin tek türü değilse (lisans) ayrılıktır.
        self.assertIn("ilk okumada yok", apart(paper, education=["ORTAOGRETIM"], level=self.LISE))
        self.assertIn("ilk okumada yok", apart(paper, education=["LISANS"], level=s(1, [m("ogrenim", "LISANS")], baslik="ogrenim"), rule=s(2, [m("kpss", "P3")], baslik="kpss")))

    def test_a_sex_the_title_says(self):
        """Trabzon Üniversitesi 6f8e77eb, 2026-12-31: "CANLI MODEL (KADIN)"; ilk okuma cinsiyeti unvanda bırakmış."""
        woman, man = (s(2, [m("cinsiyet", x)], baslik="cinsiyet") for x in ("KADIN", "ERKEK"))
        self.assertEqual("", self.apart(woman, title="CANLI MODEL (KADIN)"))
        self.assertEqual("", self.apart(man, title="Destek Personeli (Temizlik/Erkek)"))
        for title in ("CANLI MODEL (ERKEK)", "HEMŞİRE (KADIN/ERKEK)", "UZMAN (KADIN DOĞUM)", "KADIN SAĞLIĞI EBESİ", "EBE"):
            self.assertIn("cinsiyet", self.apart(woman, title=title), title)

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


class Faculty(unittest.TestCase):
    """Öğretim üyesi kadrosunun derecesi ve alanı (Compiler.faculty), 2026-12-26: Konya Teknik a155121d ve Hacı Bayram 5b55f376."""
    DOKTOR = {"alan": "egitim", "degerler": ["DOKTORA"], "her": True}
    HELD = [[DOKTOR, {"alan": "akademik_derece", "degerler": ["LISANS", "TEZSIZ_YUKSEK_LISANS"]}]]

    def rules(self, rank, *sartlar, **row):
        rec = {"institution": "KONYA TEKNİK ÜNİVERSİTESİ", "result": {"positions": []}, "akademik": {"rows": [{"rank": rank, "fields": ["Fizik"], **row}]}}
        done, _ = kural.compiled(rec, kural.check(raw(*sartlar), 1)[0], D, TABLE)
        ak = done["akademik"]
        return [ak["kurallar"]["sartlar"][i] for i in ak["rows"][0]["kural"]]

    @staticmethod
    def named(got):
        return [x["degerler"] for r in got for w in r.get("yollar") or [] for x in w if x["alan"] == "akademik_alan"]

    @staticmethod
    def field(degree, *names, metin="Fizik alanında doktora yapmış olmak."):
        return s(1, [m("akademik_derece", degree), m("akademik_alan", *(names or ("Fizik",)), ek="DOKTORA")], baslik="akademik", metin=metin)

    def test_the_field_the_reading_names_is_left_to_the_phone(self):
        """Lisansı Fizik, doktorası Elektronik olan aday "Fizik alanında doktora" isteyen kadroda "Tam Uygun" çıkıyordu: telefon kuraldaki alanı
        lisans bölümüyle birlikte arar, kendi alan satırında ise yalnız akademik alanlara bakar."""
        for rank, degree in (("DR_OGR_UYESI", "DOKTORA"), ("DOCENT", "DOCENTLIK"), ("PROFESOR", "DOCENTLIK")):
            got = self.rules(rank, self.field(degree))
            self.assertEqual({"baslik": "akademik", "metin": "Fizik alanında doktora yapmış olmak.", "sinif": "kontrol"}, got[0])
            self.assertEqual([{"baslik": "akademik", "metin": kural.KANUN_DERECE[rank], "sinif": "karsilastir", "yollar": self.HELD}], got[1:])

    def test_a_field_the_phone_cannot_find_itself_stays_in_the_rule(self):
        """Adı başka yazılmış alan, başka lisans bölümü isteyen satır ve birden çok alan sorusu: telefonun kendi satırı onlara yetmez."""
        self.assertTrue(self.named(self.rules("DOCENT", self.field("DOCENTLIK", "Katıhal Fiziği"))))
        self.assertTrue(self.named(self.rules("DOCENT", self.field("DOCENTLIK"), s(2, [m("bolum", "Kimya")], baslik="ogrenim"))))
        two = s(2, [m("akademik_derece", "DOKTORA"), m("akademik_alan", "Kimya", ek="DOKTORA")], baslik="akademik")
        self.assertTrue(self.named(self.rules("DOCENT", self.field("DOCENTLIK"), two)))

    def test_the_degree_of_the_law_is_not_asked_twice(self):
        """Akademik derecesini yazmamış, genel profilinde "Doktora" yazan aday profesör ve doçent kadrosunda "Uygun Değil", yüksek lisans
        mezunu ise "Kısmen" görüyordu. Kanunun derecesini telefon kendi satırında sorar; kural yalnız doktoranın altını eler."""
        got = self.rules("DOCENT", self.field("DOCENTLIK", "Katıhal Fiziği"))
        self.assertEqual([["akademik_alan", "egitim"]], [[x["alan"] for x in w] for w in got[0]["yollar"]])
        self.assertEqual(self.DOKTOR, got[0]["yollar"][0][1])
        self.assertEqual(1, len(got))       # doktorayı zaten soran kuralın yanına bir daha yazılmaz
        only = self.rules("PROFESOR", s(1, [m("akademik_derece", "DOCENTLIK")], baslik="akademik", metin="Doçent unvanı almış olmak."))
        self.assertEqual([("akademik", self.HELD)], [(r["baslik"], r["yollar"]) for r in only])
        # Kanunun istemediği unvan (doktor öğretim üyesi kadrosunda doçentlik) ilanın kendi şartıdır, kuralda kalır.
        extra = self.rules("DR_OGR_UYESI", s(1, [m("akademik_derece", "DOCENTLIK")], baslik="akademik"))
        self.assertEqual(["DOCENTLIK"], extra[0]["yollar"][0][0]["degerler"])
        self.assertEqual(self.HELD, extra[1]["yollar"])

    def test_at_least_a_graduate_is_no_question_for_a_doctor(self):
        """a155121d: ilanda olmayan "En az lisans mezunu olmak, bölüm sınırı yok" telefonda "Alan: Uygun" görünüyordu."""
        school = s(2, [m("ogrenim", "LISANS")], baslik="ogrenim", metin="En az lisans mezunu olmak.")
        self.assertEqual("bilgi", next(r for r in self.rules("DOCENT", self.field("DOCENTLIK"), school) if r["metin"] == school["metin"])["sinif"])
        asked = s(2, [m("ogrenim", "LISANS"), m("bolum", "Kimya")], baslik="ogrenim", metin="Kimya lisans mezunu olmak.")
        self.assertEqual("karsilastir", next(r for r in self.rules("DOCENT", self.field("DOCENTLIK"), asked) if r["metin"] == asked["metin"])["sinif"])

    def test_a_specialist_who_wrote_a_masters_is_asked_not_refused(self):
        """Tıpta uzmanlık doktora yerine geçer ve genel profilde seçeneği yoktur: uzman hekim "Yüksek lisans" yazmış olabilir. Lise ve ön lisans
        mezunu yine elenir (ikinci göz, 2026-12-26)."""
        degree = {"alan": "akademik_derece", "degerler": ["DOKTORA"]}
        soft = [[{"alan": "egitim", "degerler": ["LISANS"], "her": True}, degree]]
        for row in ({"faculty": "Tıp Fakültesi"}, {"faculty": "Ankara Şehir SUAM"}, {"faculty": "DİŞ HEKİMLİĞİ FAKÜLTESİ"}, {"department": "Kalp ve Damar Cerrahisi"}, {"faculty": "Devlet Konservatuvarı"}):
            self.assertEqual(soft, self.rules("DOCENT", self.field("DOCENTLIK"), **row)[1]["yollar"], row)
        for metin in ("Fizik alanında tıpta uzmanlık yapmış olmak.", "Fizik uzmanı olmak.", "Fizik alanında sanatta yeterlik yapmış olmak."):
            self.assertEqual(soft, self.rules("DR_OGR_UYESI", self.field("DOKTORA", metin=metin))[1]["yollar"], metin)
        got = self.rules("DOCENT", self.field("DOCENTLIK", "Katıhal Fiziği"), faculty="Tıp Fakültesi")
        self.assertEqual(degree, got[0]["yollar"][0][1])
        self.assertEqual(soft, got[1]["yollar"])
        for row in ({"faculty": "Mühendislik Fakültesi"}, {"faculty": "Fen Fakültesi", "department": "Fizik"}, {}):
            self.assertEqual(self.HELD, self.rules("DOCENT", self.field("DOCENTLIK", metin="Uzmanlık alanı Fizik olmak."), **row)[1]["yollar"], row)
        # Kanunun her kadroya yazılan sözü ve başka bir belge o kadroyu uzman kadrosu yapmaz (5b55f376 iktisat satırları, 90dd5562).
        for metin in ("Doktora veya sanatta yeterlik derecesine sahip olmak.", "Doktora, tıpta uzmanlık ya da sanatta yeterlik derecesine sahip olmak gerekir."):
            got = self.rules("DR_OGR_UYESI", self.field("DOKTORA"), s(2, [m("akademik_derece", "DOKTORA", "TIPTA_UZMANLIK", "SANATTA_YETERLIK")], baslik="akademik", metin=metin))
            self.assertEqual([self.HELD], [r["yollar"] for r in got if r["metin"] == metin])
        got = self.rules("DR_OGR_UYESI", self.field("DOKTORA"), s(2, sinif="kontrol", baslik="belge", metin="En az (C) sınıfı İş Güvenliği Uzmanlığı Belgesine sahip olmak."))
        self.assertIn(self.HELD, [r.get("yollar") for r in got])

    def test_the_number_of_the_post_in_the_announcement(self):
        """Telefon satırın sırasını "Kod: 1" diye gösteriyor; Konya'nın aynı kadrosu ilanda 2026-23 numaralı."""
        head = "Resmî ilandaki kadro numarası: "
        said = lambda no, **k: [r["metin"] for r in self.rules("DOCENT", self.field("DOCENTLIK"), no=no, **k) if r["metin"].startswith(head)]
        self.assertEqual([head + "2026-23"], said(" 2026-23 "))
        self.assertTrue(self.rules("DOCENT", self.field("DOCENTLIK"), no="16")[0]["metin"].startswith(head))        # ilk satır
        for no in ("1", "", None):
            self.assertEqual([], said(no))

    def test_other_staff_keeps_its_rules(self):
        """Öğretim ve araştırma görevlisi: dereceyi ilan kendisi koyar, hiçbir şart değişmez. Alan bir lisans programının da adıysa (Fizik)
        telefonun kendi satırında karşılaştırılır: genel profildeki Fizik lisansı yüksek lisansın alanı yerine geçmez."""
        for rank in ("OGRETIM_GOREVLISI", "ARASTIRMA_GOREVLISI"):
            for name, asked in (("Katıhal Fiziği", ["akademik_derece", "akademik_alan"]), ("Fizik", ["akademik_derece"])):
                got = self.rules(rank, s(1, [m("akademik_derece", "TEZLI_YUKSEK_LISANS"), m("akademik_alan", name, ek="YUKSEK_LISANS")], baslik="akademik"))
                self.assertEqual([asked], [[x["alan"] for x in w] for r in got for w in r["yollar"]], name)

    def test_the_five_years_written_as_experience(self):
        """5b55f376 ve aa83f59a: "alanında en az beş yıl çalışmış olmak" kanunun şartıdır, telefon her profesör kadrosunda kendisi sorar. İki kez
        sorulunca her şartı sağlayan aday %75'te kalıyordu."""
        def years(rank, metin, sinif="karsilastir"):
            ways = [[m("deneyim", "Çalışma", en_az=1800, isler=["egitim"])]] if sinif == "karsilastir" else []
            return next(r["sinif"] for r in self.rules(rank, self.field("DOCENTLIK"), s(2, *ways, sinif=sinif, baslik="deneyim", metin=metin)) if r["metin"] == metin)
        for metin in ("Alanında en az beş yıl çalışmış olmak.", "Başvurulan kadroyla ilgili bilim alanında en az 5 yıl çalışmış olmak."):
            self.assertEqual("bilgi", years("PROFESOR", metin))
            self.assertEqual("karsilastir", years("DOCENT", metin))
        self.assertEqual("bilgi", years("PROFESOR", "Beş yıllık çalışmanın doçent ünvanı alındıktan sonra ve doçentlik alanında geçmiş olması gerekir.", "kontrol"))
        for metin in ("Alanında en az 5 yıl ders verme tecrübesi olmak.", "Alanında en az beş yıl ders vermiş ve çalışmış olmak.", "Yurt dışında en az 2 yıl çalışmış olmak."):
            self.assertEqual("karsilastir", years("PROFESOR", metin))


class OneDiploma(unittest.TestCase):
    """Lisansla lisansüstünü aynı alanda isteyen satırda tek diploma iki şartı birden tutuyordu (Compiler.one_diploma, lisans.py), 2026-12-26."""
    ELEKTRIK = ["Elektrik-Elektronik Mühendisliği"]

    def row(self, *sartlar, rank="DR_OGR_UYESI", fields=("Makine Mühendisliği",), **k):
        rec = {"institution": "SELÇUK ÜNİVERSİTESİ", "result": {"positions": []}, "akademik": {"rows": [{"rank": rank, "fields": list(fields), **k}]}}
        ak = kural.compiled(rec, kural.check(raw(*sartlar), 1)[0], D, TABLE)[0]["akademik"]
        return ak["rows"][0], [ak["kurallar"]["sartlar"][i] for i in ak["rows"][0]["kural"]]

    @staticmethod
    def study(*names, i=1):
        return s(i, [m("bolum", *names), m("ogrenim", "LISANS")], baslik="ogrenim", metin="Lisansını … alanında yapmış olmak.")

    @staticmethod
    def doctor(*names, i=2, degree="DOKTORA"):
        return s(i, [m("akademik_derece", degree), m("akademik_alan", *names, ek="DOKTORA")], baslik="akademik", metin="Doktorasını … alanında yapmış olmak.")

    @staticmethod
    def asked(rules):
        """(kuralda aranan akademik alanlar, lisans bölümleri, "haric" adları, istenen diplomalar)"""
        ms = [x for r in rules for w in r.get("yollar") or [] for x in w]
        return ([x["degerler"] for x in ms if x["alan"] == "akademik_alan"], [x["bolum"] for x in ms if x.get("bolum")],
                {n for x in ms for n in x.get("haric") or []}, [n for x in ms if x["alan"] == "belge" for n in x["degerler"]])

    def test_the_field_goes_to_the_phone_and_other_programs_are_asked(self):
        row, rules = self.row(self.study("Makine Mühendisliği"), self.doctor("Makine Mühendisliği"))
        field, study, others, papers = self.asked(rules)
        self.assertEqual(([], []), (field, study))
        self.assertEqual(["Makine Mühendisliği lisans diploması"], papers)      # ikinci yol: kimse elenmez, diploması sorulur
        self.assertTrue({"Fizik", "İnşaat Mühendisliği", "Mimarlık"} <= others)
        self.assertFalse(others & {"Makine Mühendisliği", "İşletme", "İlahiyat"})      # mühendisin açıköğretimden ikinci diploması sayılmaz
        self.assertEqual(["Makine Mühendisliği / Makina Mühendisliği / Makine Müh."], row["fields"])
        self.assertEqual(["Makine Mühendisliği"], row["fields_ilan"])
        asking = [r for r in rules if any(x.get("haric") for w in r.get("yollar") or [] for x in w)]
        self.assertEqual(["akademik"], [r["baslik"] for r in asking])       # "ogrenim" olsaydı "Yalnız alanım" süzgeci herkese gösterirdi

    def test_a_part_of_the_asked_name_is_not_a_stranger(self):
        others = self.asked(self.row(self.study(*self.ELEKTRIK), self.doctor(*self.ELEKTRIK), fields=self.ELEKTRIK)[1])[2]
        self.assertFalse(others & {"Elektrik Mühendisliği", "Elektronik Mühendisliği", "Elektrik-elektronik Mühendisliği"})
        self.assertIn("Bilgisayar Mühendisliği", others)

    def test_the_fields_of_the_degrees_differ(self):
        """0705ccb0.a25: "Lisans ve doktora Elektrik-Elektronik, yüksek lisans Elektronik-Bilgisayar": alanlar kuralda kalır, lisansa bakılır."""
        master = self.doctor("Elektronik-Bilgisayar Mühendisliği", i=3, degree="TEZLI_YUKSEK_LISANS")
        row, rules = self.row(self.study(*self.ELEKTRIK), self.doctor(*self.ELEKTRIK), master, fields=[*self.ELEKTRIK, "Elektronik-Bilgisayar Mühendisliği"])
        field, study, others, _ = self.asked(rules)
        self.assertEqual(2, len([f for f in field if f[0] in (*self.ELEKTRIK, "Elektronik-Bilgisayar Mühendisliği")]))
        self.assertTrue(study and "Fizik" in others)
        self.assertNotIn("fields_ilan", row)

    def test_a_program_only_the_doctorate_may_have(self):
        """0705ccb0.a19: "Mimarlık lisans; Mimarlık ya da İnşaat Mühendisliği doktora". İnşaat lisansı yetmez, bölüm kuralda kalır."""
        field, study, others, _ = self.asked(self.row(self.study("Mimarlık"), self.doctor("Mimarlık", "İnşaat Mühendisliği"), fields=["Mimarlık", "İnşaat Mühendisliği"])[1])
        self.assertEqual({("Mimarlık",)}, {tuple(b) for b in study})
        self.assertTrue(field)
        self.assertNotIn("Mimarlık", others)

    def test_two_ways_of_one_condition_are_one_list(self):
        two = s(2, *[[m("akademik_derece", "DOKTORA"), m("akademik_alan", n, ek="DOKTORA")] for n in ("Makine Mühendisliği", "Mekatronik Mühendisliği")], baslik="akademik")
        row, rules = self.row(self.study("Makine Mühendisliği", "Mekatronik Mühendisliği"), two, fields=["Makine Mühendisliği", "Mekatronik Mühendisliği"])
        self.assertEqual([], self.asked(rules)[0])
        self.assertEqual([1, True], [len(row["fields"]), "Mekatronik Mühendisliği" in row["fields"][0].split(" / ")])

    def test_the_other_way_of_the_regulation_names_no_diploma(self):
        """d09bf731: "tezli yüksek lisans ya da Tıp, Diş Hekimliği, Eczacılık mezunu olmak" yolu yüzünden Kimya mezunundan tıp diploması isteniyordu."""
        law = s(3, [m("akademik_derece", "TEZLI_YUKSEK_LISANS")], [m("bolum", "Tıp", "Diş Hekimliği", "Eczacılık")], baslik="akademik")
        papers = self.asked(self.row(self.study("Kimya"), self.doctor("Kimya", degree="TEZLI_YUKSEK_LISANS"), law, rank="OGRETIM_GOREVLISI", fields=["Kimya"])[1])[3]
        self.assertEqual({"Kimya lisans diploması"}, set(papers))

    def test_the_other_way_of_the_regulation_does_not_shut_the_field_line(self):
        """d09bf731.a6: o yol durdukça telefonun kendi alan satırı kapalı kalıyor, yüksek lisansı bambaşka olan aday "Tam Uygun" görüyordu."""
        law = s(3, [m("akademik_derece", "TEZLI_YUKSEK_LISANS")], [m("bolum", "Tıp", "Diş Hekimliği", "Eczacılık", "Veteriner")], baslik="akademik")
        two = lambda n: self.row(self.study(n), self.doctor(n, degree="TEZLI_YUKSEK_LISANS"), law, rank="OGRETIM_GOREVLISI", fields=[n])
        row, rules = two("Çevre Mühendisliği")
        self.assertEqual(([], []), self.asked(rules)[:2])       # alan ne kuralda, ne yönetmeliğin yolunda
        self.assertTrue(row["fields"][0].startswith("Çevre Mühendisliği") and "Fizik" in self.asked(rules)[2])
        for n in ("Eczacılık", "Veteriner"):        # kendi alanı bunlardan biriyse yol açık kalır
            self.assertGreater(len(next(r for r in two(n)[1] if r["metin"] == "Şart.")["yollar"]), 1, n)
        only = self.asked(self.row(law, rank="OGRETIM_GOREVLISI", fields=[])[1])
        self.assertTrue(only[1])        # satır alan istemiyorsa yol hekime açıktır

    def test_a_row_that_asks_only_the_first_degree(self):
        """9cb537ef.a16: "Siyaset Bilimi ve Kamu Yönetimi lisans mezunu olup tezli yüksek lisans yapmış olmak". Lisansı İktisat, yüksek lisansı Kamu
        Yönetimi olan da tutuyordu. Hekimin, eczacının adı yalnız lisans diplomasından gelir; fakültenin bölümleri bilinmez."""
        master = s(3, [m("akademik_derece", "TEZLI_YUKSEK_LISANS")], baslik="akademik")
        law = s(4, [m("akademik_derece", "TEZLI_YUKSEK_LISANS")], [m("bolum", "Tıp", "Diş Hekimliği", "Eczacılık")], baslik="akademik")
        asked = lambda *n: self.asked(self.row(self.study(*n), master, law, rank="OGRETIM_GOREVLISI", fields=n)[1])
        field, study, others, papers = asked("Siyaset Bilimi ve Kamu Yönetimi")
        self.assertEqual(([], ["Siyaset Bilimi ve Kamu Yönetimi lisans diploması"]), (field, papers))
        self.assertIn(["Siyaset Bilimi ve Kamu Yönetimi"], [b[:1] for b in study])      # bölüm yine karşılaştırılır
        self.assertTrue("İktisat" in others and "Siyaset Bilimi ve Kamu Yönetimi" not in others)
        for n in (["Eczacılık"], ["Veteriner"], ["İletişim Fakültesi"], ["Mühendislik"]):
            self.assertEqual((set(), []), asked(*n)[2:], n)
        self.assertEqual(set(), self.asked(self.row(master, law, rank="OGRETIM_GOREVLISI", fields=[])[1])[2])       # yalnız yönetmeliğin yolu varsa dokunulmaz

    def test_what_cannot_be_left_to_the_phone(self):
        """Geniş alan, fizyoterapistle karışan ad ve telefonun böldüğü ad kuralda kalır."""
        for name in ("Mühendislik", "Fizik Tedavi ve Rehabilitasyon"):
            row, rules = self.row(self.study(name), self.doctor(name), fields=[name], rank="ARASTIRMA_GOREVLISI")
            self.assertTrue(self.asked(rules)[0], name)
            self.assertFalse(self.asked(rules)[2], name)
        bote = "Bilgisayar ve Öğretim Teknolojileri Öğretmenliği"
        for rank in ("DR_OGR_UYESI", "ARASTIRMA_GOREVLISI"):
            row, rules = self.row(self.study(bote), self.doctor(bote), fields=[bote], rank=rank)
            self.assertTrue(self.asked(rules)[0] and "Fizik" in self.asked(rules)[2])
            self.assertEqual([bote], row["fields"])
            self.assertTrue(self.asked(self.row(self.doctor(bote), fields=[bote], rank=rank)[1])[0])
        self.assertEqual([False, False, False, True, True, True], [kural.read_whole(n) for n in (bote, "Eğitim Programları ve Öğretim", "Sayısal Yöntemler", "Okul Öncesi Öğretmenliği",
                                                                                              "Hadis Anabilim Dalı", "Yöneylem Araştırması")])

    def test_the_writings_of_a_field(self):
        self.assertEqual(["Çocuk Nefrolojisi", "Çocuk Nefroloji", "Pediatrik Nefroloji"], kural.writings("Çocuk Nefrolojisi"))
        self.assertEqual(["Temel İslam Bilimleri Hadis", "Hadis"], kural.writings("Temel İslam Bilimleri (Hadis)"))     # dıştaki ad tek başına yetmez
        self.assertEqual(["Kardiyoloji"], kural.writings("Kardiyoloji"))
        self.assertTrue(kural.same_field(["Göz Hastalıkları"]) & kural.same_field(["Oftalmoloji Anabilim Dalı"]))
        self.assertFalse(kural.same_field(["Çocuk Cerrahisi"]) & kural.same_field(["Genel Cerrahi"]))
        # Doçentliğin birden çok adı: alanını öteki adla yazan hekim de, alanını yazmamış olan da telefonun satırında doğru sonucu görür.
        row, rules = self.row(self.doctor("Göz Hastalıkları", degree="DOCENTLIK"), rank="DOCENT", fields=["Göz Hastalıkları"])
        self.assertEqual([[], True], [self.asked(rules)[0], "Oftalmoloji" in row["fields"][0].split(" / ")])

    def test_a_row_that_names_no_field_shows_its_unit(self):
        """0705ccb0.a33: alanı yazılmamış kadroda telefon birimin adına bakar, öteki yazılışını tanımazdı."""
        held = s(1, [m("akademik_derece", "DOKTORA")], baslik="akademik")
        row, _ = self.row(held, fields=[], faculty="TIP FAKÜLTESİ", department="CERRAHİ TIP BİLİMLERİ BÖLÜMÜ", division="GÖZ HASTALIKLARI ANABİLİM DALI")
        self.assertIn("Oftalmoloji", row["fields"][0].split(" / "))
        self.assertEqual([], row["fields_ilan"])
        self.assertEqual([], self.row(held, fields=[], faculty="TIP FAKÜLTESİ", department="DAHİLİ TIP BİLİMLERİ BÖLÜMÜ", division="KARDİYOLOJİ ANABİLİM DALI")[0]["fields"])

    def test_the_names_are_the_phones(self):
        known = {p for n in D.vocab.names["LISANS"] for p in (n, *n.split(" / "))}
        every = lisans.names(*(getattr(lisans, k) for k in ("FEN", "MUHENDIS", "TARIM", "TASARIM", "SAGLIK", "TEKNIK_OGRETMEN", "SOSYAL", "DIL", "OGRETMEN", "ACIK")))
        self.assertEqual([], [n for n in every if n not in known])
        self.assertNotIn("İşletme", lisans.others(["Makine Mühendisliği"]))
        self.assertIn("İşletme", lisans.others(["Tarih"]))
        self.assertIn("Fizik", lisans.others(["Endüstri Mühendisliği", "Yöneylem Araştırması"]))
        self.assertEqual([None, True], [lisans.SAYISAL.search(kalip.lower("Gastronomi ve Mutfak")), bool(lisans.SAYISAL.search("astronomi"))])


class FourFaculties(unittest.TestCase):
    """"Siyasal Bilgiler, İktisat, İşletme, İktisadi ve İdari Bilimler fakültelerinden mezun olmak" (Hazine, İçişleri, Vakıflar …), 2026-12-26."""
    FOUR = ["Siyasal Bilgiler Fakültesi", "İktisat Fakültesi", "İşletme Fakültesi", "İktisadî ve İdarî Bilimler Fakültesi"]

    def ways(self, *names, **k):
        return one([m("ogrenim", "LISANS"), m("bolum", *names, **k)], baslik="ogrenim")["yollar"]

    def test_the_programs_of_these_faculties_are_named(self):
        """Telefon yerini bilmediği bölümü reddetmez: Piyano mezunu da "Kısmen Uygun" görüyordu."""
        first, second, third = self.ways("Hukuk", *self.FOUR)
        self.assertEqual(["Hukuk", *self.FOUR], first[0]["bolum"])
        self.assertEqual(["Hukuk", *fakulte.KESIN], first[1]["bolum"])
        self.assertEqual([fakulte.AYRI], [x["bolum"] for x in second])
        self.assertEqual([fakulte.DEGISEN, ["İşletme Fakültesi"]], [x["bolum"] for x in third])
        self.assertEqual({("LISANS",)}, {tuple(x["degerler"]) for w in (first, second, third) for x in w})
        self.assertEqual(3, len(self.ways("Siyasal Bilgiler Fakültesi", "İktisadi ve İdari Bilimler Fakültesi")))

    def test_too_few_of_them_leave_the_condition_as_it_is(self):
        for names in (["İktisat Fakültesi", "İşletme Fakültesi"], ["İktisadi ve İdari Bilimler Fakültesi"], ["İktisat", "İşletme"]):
            ways = self.ways(*names)
            self.assertEqual([names], [x["bolum"] for x in ways[0]], names)
            self.assertFalse([w for w in ways if any(set(fakulte.AYRI) <= set(x["bolum"]) or set(fakulte.DEGISEN) <= set(x["bolum"]) for x in w)], names)

    def test_the_same_faculty_by_its_other_name(self):
        """aa6def83: "İşletme ve Yönetim Bilimleri", "Yönetim Bilimleri", "Ekonomi ve İdari Bilimler" fakültesi dördünün başka adıdır."""
        self.assertEqual(self.ways(*self.FOUR)[0][1:], self.ways(*self.FOUR, "Yönetim Bilimleri Fakültesi")[0][1:])
        self.assertEqual([fakulte.AYRI], [x["bolum"] for x in self.ways(*self.FOUR, "Yönetim Bilimleri Fakültesi")[1]])

    def test_any_other_faculty_beside_them(self):
        """Nükleer Düzenleme Kurumu 0f4714c5: "… ile İnsan ve Toplum Bilimleri". O fakültede okunan bölüm bilinmez: dördünün bölümü kesin
        uygun, fakültesi üniversitesine göre değişen bölüm kontrol, ötekilere eskisi gibi bakılır; kimse bu yüzden elenmez."""
        for other in ("Sosyal ve Beşerî Bilimler Fakültesi", "Bankacılık Yüksekokulu"):
            sure, rest, changing = self.ways("Hukuk", *self.FOUR, other)
            self.assertEqual([["Hukuk", *fakulte.KESIN, *fakulte.AYRI]], [x["bolum"] for x in sure])
            self.assertEqual([["Hukuk", *self.FOUR, other]], [x["bolum"] for x in rest])
            self.assertEqual(fakulte.DEGISEN, rest[0]["haric"])
            self.assertEqual([fakulte.DEGISEN, ["İşletme Fakültesi"]], [x["bolum"] for x in changing])

    def test_the_lists(self):
        """Adlar telefonun bölüm listesindeki yazımla; hiçbiri iki listede değil."""
        known = json.loads((Path(kural.__file__).parent / "sozluk" / "telefon-sozlugu.json").read_text(encoding="utf-8"))["bolumler"]["LISANS"]
        every = fakulte.KESIN + fakulte.AYRI + fakulte.DEGISEN
        self.assertEqual(len(every), len(set(every)))
        self.assertEqual([], [n for n in every if n not in known])


class ExtraDocuments(unittest.TestCase):
    """Uygulama güncellenmeden eklenen belgeler (sozluk-ek.json)."""
    LIST = [{"id": "klinik_psikolog", "ad": "Klinik Psikolog Tescil Belgesi", "anahtar": ["klinik psikolog olarak tescil"]}, {"id": "cisco", "ad": "Cisco Ağ Sertifikası (CCNA / CCNP)", "anahtar": ["CCNA", "CCNP"]},
            {"id": "enerji_yoneticisi", "ad": "Enerji Yöneticisi Sertifikası", "anahtar": ["enerji yöneticisi"]}]

    def test_a_document_of_the_extra_list_is_compared(self):
        """0f14ecee: "Klinik Psikolog tescil belgesi" profilde seçilebiliyordu, ama kural onu tanımadığı için belgesi olan da "Kısmen" görüyordu."""
        ids = lambda *names: [kural.extra_ids(n, list(names), self.LIST) for n in names]
        self.assertEqual([["klinik_psikolog"]], ids("Sağlık Bakanlığı Klinik Psikolog tescil belgesi"))
        self.assertEqual([["klinik_psikolog"]], ids("Klinik Psikolog olarak tescil edildiğini gösteren belge"))
        self.assertEqual([["enerji_yoneticisi"], []], ids("Enerji yöneticisi eğitimi belgesi", "Proje yönetimi eğitimi belgesi"))
        self.assertEqual([[]], ids("Psikolog kimlik belgesi"))

    def test_a_document_with_several_kinds_is_asked(self):
        """"Cisco Ağ Sertifikası" CCNA da olabilir: CCNP isteyen kadroda kesin uygun denmez, ikisini de sayan kadroda denir."""
        ids = lambda *names: [kural.extra_ids(n, list(names), self.LIST) for n in names]
        self.assertEqual([["cisco?"]], ids("CCNP Security sertifikası"))
        self.assertEqual([["cisco"], ["cisco"]], ids("CCNA sertifikası", "CCNP sertifikası"))

    def test_the_short_name_finds_a_document_typed_by_hand(self):
        """Belgesini "Klinik Psikolog Belgesi" diye elle yazan aday ilanın uzun adıyla eşleşmiyordu."""
        short = lambda ids, names=(): kural.short_names(ids, list(names), self.LIST + [{"id": "pilot", "ad": "Pilot Lisansı (CPL / PPL)"}])
        self.assertEqual([("Klinik Psikolog", "klinik_psikolog")], short([["klinik_psikolog"]], ["Sağlık Bakanlığı Klinik Psikolog tescil belgesi"]))
        self.assertEqual([("Enerji Yöneticisi", "enerji_yoneticisi")], short([[], ["enerji_yoneticisi"]]))
        self.assertEqual([], short([["pilot"], ["cisco?"], []]))
        self.assertEqual([], short([["enerji_yoneticisi"]], ["enerji yöneticisi"]))

    def test_the_list_that_is_live(self):
        """Depodaki liste okunuyor, her belgenin adı kendisini buluyor; dosya yoksa ya da bozuksa iş durmaz."""
        live = kural.extra_certs()
        self.assertTrue(live)
        for b in live:
            self.assertIn(b["id"], [x.rstrip("?") for x in kural.extra_ids(b["ad"], [b["ad"]], live)])
        self.assertEqual([], kural.extra_certs(Path("/yok/sozluk-ek.json")))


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
