"""il.py testleri: python -I yapay_zeka/test_il.py. Ağa çıkmaz; belgenin metni sahtedir, dosyalar geçici klasördedir."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import il  # noqa: E402
import kural  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402
import sinama  # noqa: E402
import sozluk  # noqa: E402

LID = "0123456789abcdef0123"
D, _ = sozluk.load()
METIN = "MUCUR BELEDİYE BAŞKANLIĞINA MEMUR ALIM İLANI Kırşehir ili Mucur Belediye Başkanlığı bünyesinde ... ordu, van ve batman sözcükleri"


def reading(kurum="MUCUR BELEDİYE BAŞKANLIĞI", yer=None, **k):
    p = {"title": "MEMUR", "place": yer, "places": [], "education": ["LISANS"], "departments": ["Hukuk"], "any_department": False, "kpss_types": ["P3"], "min_score": 70, "count": 2, **k}
    return {"schema": 2, "id": LID, "institution": kurum, "title": "2 MEMUR ALACAK", "range": "", "read_at": "2026-12-20T00:00:00Z", "result": {"positions": [p], "general_conditions": []}}


def raw():
    def m(alan, *v, **k):
        return {"alan": alan, "degerler": list(v), "en_az": None, "en_cok": None, "gun": "", "ek": "", "isler": [], "kodlar": [], **k}

    def s(i, head, *ms):
        return {"id": i, "baslik": head, "metin": f"Şart {i}.", "kaynak": "", "sinif": "karsilastir", "yollar": [{"hepsi": list(ms)}]}
    return {"sartlar": [s(1, "ogrenim", m("ogrenim", "LISANS"), m("bolum", ek="okuma")), s(2, "kpss", m("kpss", "P3", en_az=70))],
            "kadrolar": [{"no": 0, "sartlar": [1, 2]}], "eksik_kadro": [], "notlar": ""}


class Iller(unittest.TestCase):
    def test_cizelge(self):
        t = il.table()
        self.assertEqual((81, 81), (len(t["ilce"]), len(t["il"])))
        self.assertTrue(all(x in t["ilce"] for v in [*t["kurum"].values(), *t["ilan"].values()] for x in v.split(", ")), "elle yazılan il, il adı değil")
        self.assertTrue(all(il.unknown(reading(k)) for k in t["kurum"]), "telefonun zaten bildiği kurum yazılmaz")

    def test_telefonun_gordugu(self):
        self.assertEqual(["Kırşehir"], il.provinces("Mucur Belediye Başkanlığı (Kırşehir)"))
        self.assertEqual(["Bolu"], il.provinces("Gerede/BOLU"))
        self.assertEqual(["İzmir"], il.provinces("DİKİLİ (İZMİR) BELEDİYE BAŞKANLIĞI"))
        self.assertEqual([], il.provinces("Mucur Belediye Başkanlığı"))
        self.assertEqual([], il.provinces("Karsıyaka, Orduevi, Muşlu"), "bütün sözcük değil")

    def test_belediyenin_adi(self):
        for kurum, ad in (("MUCUR BELEDİYE BAŞKANLIĞI", "MUCUR"), ("T.C. MUCUR BELEDİYESİ", "MUCUR"), ("PAZAR (RİZE) BELEDİYE BAŞKANLIĞI", "PAZAR"), ("MUCUR KAYMAKAMLIĞI", "MUCUR"),
                          ("ŞİRAN BELEDİYE BAŞKANLIĞI", "ŞİRAN"), ("TARIM VE ORMAN BAKANLIĞI", None), ("", None)):
            self.assertEqual(ad, il.town(kurum), kurum)

    def test_karar(self):
        self.assertEqual("Kırşehir", il.decide("MUCUR", METIN))
        self.assertEqual("Kırşehir", il.decide("MUCUR", ""), "taranmış belge: ad tek ilde")
        self.assertEqual("Rize", il.decide("PAZAR", "Rize ili Pazar Belediye Başkanlığı"), "iki ilde olan ad")
        self.assertIsNone(il.decide("PAZAR", ""), "iki ilde olan ad, metin yok")
        self.assertIsNone(il.decide("PAZAR", "Sınav Ankara'da yapılacaktır."))
        self.assertEqual("Bilecik", il.decide("DODURGA", "Bilecik ili Bozüyük ilçesi Dodurga Belediye Başkanlığı"), "belde, adı Çorum'un ilçesiyle aynı")
        self.assertEqual("Aksaray", il.decide("BOZKÖY", "Aksaray İli Bozköy Belediye Başkanlığı"), "belde")
        self.assertIsNone(il.decide("BOZKÖY", "Sınav Ankara'da yapılacaktır."), "yalnız sınavın yeri")
        self.assertIsNone(il.decide("MUCUR", "Adres: Kurtuluş Mah. Yozgat"), "metin başka bir il söylüyor")
        self.assertEqual("Kırşehir", il.decide("MUCUR", "Kırşehir ili Mucur Belediyesi. Sınav Ankara ili Çankaya ilçesinde yapılacaktır."))
        self.assertEqual("Kırşehir", il.decide("MUCUR", "Mucur Belediyesi, Kırşehir. Sınav Ankara'da yapılacaktır."))


class Yer(unittest.TestCase):
    def test_yanina_yazilir_ve_geri_alinir(self):
        for yer, olan in (("Mucur Belediye Başkanlığı", "Mucur Belediye Başkanlığı (Kırşehir)"), (None, "Mucur (Kırşehir)"), ("", "Mucur (Kırşehir)"), ("Zabıta  Amirliği", "Zabıta Amirliği (Kırşehir)")):
            rec = dict(reading(yer=yer), gorev_ili="Kırşehir")
            was = json.dumps(rec, ensure_ascii=False)
            new = il.placed(json.loads(was))
            self.assertEqual(olan, new["result"]["positions"][0]["place"])
            self.assertEqual(json.dumps(new, ensure_ascii=False), json.dumps(il.placed(json.loads(json.dumps(new))), ensure_ascii=False), "ikinci kez eklenmez")
            self.assertEqual(json.loads(was), il.undone(new))

    def test_dokunulmayanlar(self):
        for rec in (reading(yer="Mucur/KIRŞEHİR"), reading(yer="Merkez")):
            self.assertEqual(rec, il.placed(json.loads(json.dumps(rec))), "gorev_ili yok ya da il zaten yazıyor")
        rec = dict(reading(yer="Kırşehir Mucur"), gorev_ili="Kırşehir")
        self.assertEqual(rec, il.placed(json.loads(json.dumps(rec))))
        ak = dict(reading(), gorev_ili="Kırşehir")
        ak["result"]["academic"] = True
        self.assertEqual(ak, il.placed(json.loads(json.dumps(ak))))
        self.assertFalse(il.unknown(ak))
        self.assertFalse(il.unknown(reading("KONYA BÜYÜKŞEHİR BELEDİYE BAŞKANLIĞI")))

    def test_bircok_yer(self):
        rec = dict(reading(places=[{"place": "Zabıta", "count": 1}, {"place": "Ankara İrtibat", "count": 1}]), gorev_ili="Kırşehir")
        new = il.placed(json.loads(json.dumps(rec)))
        self.assertEqual(["Zabıta (Kırşehir)", "Ankara İrtibat"], [x["place"] for x in new["result"]["positions"][0]["places"]])
        self.assertIsNone(new["result"]["positions"][0]["place"])
        self.assertEqual(rec, il.undone(new))

    def test_kurallarin_imzasi_degismez(self):
        for k in ({"yer": "Belediye"}, {"yer": None}, {"places": [{"place": "Zabıta", "count": 2}]}):
            rec = dict(reading(**k), gorev_ili="Kırşehir")
            self.assertEqual(kural.fingerprint(rec), kural.fingerprint(il.placed(json.loads(json.dumps(rec)))))
            self.assertEqual(kural.fingerprint(reading(**k)), kural.fingerprint(rec))

    def test_kapali(self):
        rec = dict(reading(), gorev_ili="Kırşehir")
        with mock.patch.object(il, "IL", False):
            self.assertEqual(rec, il.placed(json.loads(json.dumps(rec))))
            self.assertEqual([], il.find([{"id": LID}]))


class Zincir(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="il-"))
        (self.t / "ilan").mkdir()
        (self.t / "kural").mkdir()
        self.p = [mock.patch.object(okuyucu, "RESULTS", self.t / "ilan"), mock.patch.object(okuyucu, "OUT", self.t), mock.patch.object(kural_is, "DIR", self.t / "kural"),
                  mock.patch.object(kural_is, "STATE", self.t / "kural" / "durum.json"), mock.patch.object(sinama, "SINAMA", False), mock.patch.object(kural, "KURAL", True)]
        [x.start() for x in self.p]
        self.asked = []

    def tearDown(self):
        [x.stop() for x in self.p]

    def put(self, rec):
        (self.t / "ilan" / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")

    def get(self):
        return json.loads((self.t / "ilan" / f"{LID}.json").read_text(encoding="utf-8"))

    def fetch(self, text):
        def f(l):
            self.asked.append(l["id"])
            if text is None:
                raise OSError("kapalı")
            return text
        return f

    def test_bir_kez_bakilir(self):
        self.put(reading())
        self.assertEqual([LID], il.find([{"id": LID}], self.fetch(METIN)))
        self.assertEqual("Kırşehir", self.get()["gorev_ili"])
        self.assertEqual([], il.find([{"id": LID}], self.fetch(METIN)))
        self.assertEqual([LID], self.asked)

    def test_bulunamayan_uydurulmaz(self):
        self.put(reading("PAZAR BELEDİYE BAŞKANLIĞI"))
        il.find([{"id": LID}], self.fetch("Sınav Ankara'da yapılacaktır."))
        self.assertEqual("", self.get()["gorev_ili"])
        self.assertEqual([], il.find([{"id": LID}], self.fetch(METIN)), "her çalıştırmada yeniden indirilmez")

    def test_belge_alinamazsa_sonra_denenir(self):
        self.put(reading())
        self.assertEqual([], il.find([{"id": LID}], self.fetch(None)))
        self.assertNotIn("gorev_ili", self.get())
        self.assertEqual([LID], il.find([{"id": LID}], self.fetch(METIN)))

    def test_site_yanit_vermeyince_beklenmez(self):
        rows = [{"id": f"{i}" * 20} for i in "123"]
        for l in rows:
            self.put(dict(reading(), id=l["id"]))
        self.assertEqual([], il.find(rows, self.fetch(None)))
        self.assertEqual(1, len(self.asked), "site kapalıysa her ilan için ayrı ayrı beklenmez")

        def bad(l):
            self.asked.append(l["id"])
            if l["id"][0] == "1":
                raise ValueError("PDF değil")
            return METIN
        self.asked = []
        self.assertEqual(["2" * 20, "3" * 20], il.find(rows, bad), "bir ilanın bozuk belgesi ötekileri durdurmaz")

    def test_elle_yazilan(self):
        self.put(reading("STRATEJİ VE BÜTÇE BAŞKANLIĞI"))
        self.assertEqual([LID], il.find([{"id": LID}], self.fetch(None)))
        self.assertEqual(("Ankara", []), (self.get()["gorev_ili"], self.asked), "belge indirilmez")
        self.assertEqual("Ankara", il.placed(self.get())["result"]["positions"][0]["place"])
        with mock.patch.dict(il.table()["ilan"], {LID: "Kastamonu, Çankırı, Sinop"}):
            self.put(reading("KUZEY ANADOLU KALKINMA AJANSI"))
            il.find([{"id": LID}], self.fetch(None))
            self.assertEqual(["Kastamonu", "Çankırı", "Sinop"], il.provinces(il.placed(self.get())["result"]["positions"][0]["place"]), "birkaç ilden birinde")
        self.put(reading("HAZİNE VE MALİYE BAKANLIĞI"))
        self.assertEqual(([], []), (il.find([{"id": LID}], self.fetch(METIN)), self.asked), "ili bilinmeyen bakanlık: belge indirilmez, yer uydurulmaz")

    def test_yayindaki_okuma(self):
        """Okuma + kurallar + il: bir kez yazılır, ikinci tur hiçbir şey değiştirmez, kurallar bağlı kalır, sözlük turu ili silmez."""
        rec = reading()
        self.put(rec)
        a = {"imza": kural.fingerprint(rec), "model": "x", "yanit": raw()}
        (self.t / "kural" / f"{LID}.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
        il.find([{"id": LID}], self.fetch(METIN))
        self.assertEqual([LID], kural_is.bind(D, sozluk.twins())[0])
        got = self.get()
        self.assertEqual("Mucur (Kırşehir)", got["result"]["positions"][0]["place"])
        self.assertTrue(got["result"]["positions"][0]["kural"])
        self.assertIsNotNone(kural.witness(got, a), "kuralların tanığı kopmadı")
        self.assertEqual([], sozluk.sweep(), "sözlük turu yeniden yazmaz")
        self.assertEqual([], kural_is.bind(D, sozluk.twins())[0])
        self.assertEqual("kuralları var", kural_is.why_not(got, LID, {"pending": [], "attempts": {}}), "ücretli okumaya yeniden gönderilmez")


if __name__ == "__main__":
    unittest.main()
