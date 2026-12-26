"""duzeltme.py testleri: python -I yapay_zeka/test_duzeltme.py. Ağa çıkmaz; dosyalar geçici klasördedir."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import duzeltme  # noqa: E402
import kural  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402
import sozluk  # noqa: E402

D, _ = sozluk.load()
TABLE = sozluk.twins()
ASIL, DUZ = "a" * 20, "b" * 20


def m(alan, *v, **k):
    return {"alan": alan, "degerler": list(v), "en_az": None, "en_cok": None, "gun": "", "ek": "", "isler": [], "kodlar": [], **k}


def s(i, baslik, metin, kaynak, *hepsi):
    return {"id": i, "baslik": baslik, "metin": metin, "kaynak": kaynak, "sinif": "karsilastir" if hepsi else "bilgi", "yollar": [{"hepsi": list(hepsi)}] if hepsi else []}


def row(no, conditions, fields, degree="LISANS", **k):
    return {"no": no, "rank": "OGRETIM_GOREVLISI", "faculty": "Meslek Yüksekokulu", "division": "Güvenlik", "conditions": conditions, "fields": fields, "degree": degree, "study": [],
            "ales_types": ["SOZEL"], "ales_min": 70, "language_min": 0, "foreign_language_post": False, "age_limit": 0, "age_rule": "", **k}


def rec(lid, title, rng, *rows, institution="KAFKAS ÜNİVERSİTESİ"):
    return {"schema": 2, "id": lid, "institution": institution, "title": title, "range": rng, "read_at": "2026-12-22T00:00:00Z", "result": {"positions": []}, "akademik": {"rows": list(rows)}}


def original(**k):
    return rec(ASIL, "3 ÖĞRETİM GÖREVLİSİ", "16 Aralık - 28 Aralık", row("16", "Tarih lisans mezunu olmak.", ["Tarih"]),
               row("17", "Kamu Yönetimi lisans mezunu olup İşletme alanında tezli yüksek lisans yapmış olmak.", ["Kamu Yönetimi", "İşletme"], "TEZLI_YUKSEK_LISANS"), **k)


def correction(**k):
    return rec(DUZ, "DÜZELTME İLANI", "22 Aralık - 28 Aralık", row("17", "Kamu Yönetimi veya Afet Yönetimi lisans mezunu olmak.", ["Kamu Yönetimi", "Afet Yönetimi"], ales_types=[], ales_min=0), **k)


def answers():
    ales = s(1, "akademik", "ALES'ten en az 70 almış olmak.", "ALES puanı en az 70", m("ales", "SOZEL", en_az=70))
    a = {"sartlar": [ales, s(2, "ogrenim", "Tarih lisans mezunu olmak.", "Tarih lisans mezunu olmak.", m("ogrenim", "LISANS"), m("bolum", "Tarih")),
                     s(3, "ogrenim", "Kamu Yönetimi lisans mezunu olmak.", "Kamu Yönetimi lisans mezunu olup", m("ogrenim", "LISANS"), m("bolum", "Kamu Yönetimi")),
                     s(4, "akademik", "İşletme alanında tezli yüksek lisans yapmış olmak.", "İşletme alanında tezli yüksek lisans yapmış olmak.", m("akademik_derece", "TEZLI_YUKSEK_LISANS"))],
         "kadrolar": [{"no": 0, "sartlar": [1, 2]}, {"no": 1, "sartlar": [1, 3, 4]}], "eksik_kadro": [], "notlar": ""}
    b = {"sartlar": [s(1, "ozel", "Başvuru şahsen yapılır.", "Başvurular şahsen yapılacaktır."),
                     s(2, "ogrenim", "Kamu Yönetimi veya Afet Yönetimi lisans mezunu olmak.", "Kamu Yönetimi veya Afet Yönetimi lisans mezunu olmak.", m("ogrenim", "LISANS"), m("bolum", "Kamu Yönetimi", "Afet Yönetimi"))],
         "kadrolar": [{"no": 0, "sartlar": [1, 2]}], "eksik_kadro": [], "notlar": ""}
    return a, b


class Match(unittest.TestCase):
    def test_the_numbers_of_a_row(self):
        self.assertEqual(["2026-56", "2026-57", "2026-58"], duzeltme.numbers("2026-56 57 ve 58"))
        self.assertEqual(["17"], duzeltme.numbers("17"))
        self.assertEqual([], duzeltme.numbers(None))

    def test_a_correction_finds_its_listing(self):
        self.assertEqual({ASIL: [(DUZ, {1: 0})]}, duzeltme.pairs({ASIL: original(), DUZ: correction()}))

    def test_nothing_is_joined_when_in_doubt(self):
        """Kurum, gün, satır numarası, unvan ve fakülte tutmalı; tek satırın bile karşılığı belirsizse ilanlar ayrı kalır."""
        fix = correction()
        cases = {"kurum": original(institution="SİİRT ÜNİVERSİTESİ"), "gün": {**original(), "range": "1 Kasım - 15 Kasım"}}
        for k, v in (("no", "99"), ("rank", "PROFESOR"), ("faculty", "Tıp Fakültesi"), ("division", "Göz Hastalıkları")):       # Giresun, Kırklareli: aynı numara başka dalda
            cases[k] = original()
            cases[k]["akademik"]["rows"][1][k] = v
        cases["iki satır"] = original()
        cases["iki satır"]["akademik"]["rows"].append(dict(original()["akademik"]["rows"][1]))
        for k, base in cases.items():
            self.assertEqual({}, duzeltme.pairs({ASIL: base, DUZ: fix}), k)
        self.assertEqual({}, duzeltme.pairs({ASIL: original(), "c" * 20: {**original(), "id": "c" * 20}, DUZ: fix}))      # iki ilana birden uyuyor
        self.assertEqual({}, duzeltme.pairs({ASIL: original(), DUZ: {**fix, "title": "1 ÖĞRETİM GÖREVLİSİ"}}))              # düzeltme değil

    def test_the_unit_may_be_written_in_two_ways(self):
        base = original()
        for mine in ("Güvenlik Bölümü", "Güvenlik Ana Bilim Dalı", ""):
            base["akademik"]["rows"][1]["division"] = mine
            self.assertEqual({ASIL: [(DUZ, {1: 0})]}, duzeltme.pairs({ASIL: base, DUZ: correction()}), mine)

    def test_a_sentence_read_with_a_letter_missing(self):
        text = "Mimarlık lisans mezunu olup Yapı Mühendisliği Alan tezli yüksek lisans yapmış olmak."
        self.assertTrue(duzeltme.of_row({"kaynak": "Yapı Mühendisliği Alanı tezli yüksek lisans"}, text))
        for other in ("Kimya Mühendisliği Alanı tezli yüksek lisans", "ALES'ten en az 75 puan almış olmak", ""):
            self.assertFalse(duzeltme.of_row({"kaynak": other}, text), other)

    def test_a_row_read_again_keeps_its_new_text(self):
        """akademik.record eski notu taşımaz; taşısa da başka satıra eski metin yazılmaz (bir satır eklenmiş ya da silinmiş ilan)."""
        old = {**original(), "duzeltme": {"ilan": [DUZ], "satirlar": {"1": {**original()["akademik"]["rows"][1], "conditions": "Eski."}, "9": {"no": "26"}}}}
        for no, want in (("17", "Eski."), ("18", "Yeni.")):
            new = json.loads(json.dumps(old))
            new["akademik"]["rows"][1].update(no=no, conditions="Yeni.")
            duzeltme.undone(new)
            self.assertEqual((want, False), (new["akademik"]["rows"][1]["conditions"], "duzeltme" in new))
        import akademik
        again = akademik.record(ASIL, {}, {"rows": []}, [], "m", old, "2026-12-26T00:00:00Z")
        self.assertNotIn("duzeltme", again)


class Bind(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ilan, self.kural = Path(tmp.name) / "ilan", Path(tmp.name) / "kural"
        for d in (self.ilan, self.kural):
            d.mkdir()
        for target, name, value in ((okuyucu, "RESULTS", self.ilan), (kural_is, "DIR", self.kural), (kural, "KURAL", True)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        for r, y in zip((original(), correction()), answers()):
            self.write(self.ilan, r["id"], r)
            self.write(self.kural, r["id"], {"imza": kural.fingerprint(kural_is.stripped(r)), "yanit": y})

    @staticmethod
    def write(box, lid, what):
        (box / f"{lid}.json").write_text(json.dumps(what, ensure_ascii=False), encoding="utf-8")

    def read(self, lid=ASIL):
        return json.loads((self.ilan / f"{lid}.json").read_text(encoding="utf-8"))

    def rules(self, n):
        a = self.read()["akademik"]
        return [a["kurallar"]["sartlar"][k] for k in a["rows"][n]["kural"]]

    def test_the_corrected_row_is_judged_by_its_new_conditions(self):
        """Kafkas 17, 2026-12-25: tezli yüksek lisans şartı kalktı, Afet Yönetimi eklendi; asıl ilana bakan lisans mezunu "Elendi" görüyordu."""
        changed, told = kural_is.bind(D, TABLE)
        self.assertEqual(({ASIL, DUZ}, {}), (set(changed), {k: v for k, v in told.items() if v}))
        texts = [r["metin"] for r in self.rules(1)]
        self.assertIn("Kamu Yönetimi veya Afet Yönetimi lisans mezunu olmak.", texts)
        self.assertIn("ALES'ten en az 70 almış olmak.", texts)                       # ilanın genel şartı kalır
        self.assertFalse([t for t in texts if "tezli" in t])
        self.assertTrue([t for t in texts if t.startswith("Bu kadronun şartları 22 Aralık 2026 tarihli düzeltme ilanıyla değişti")])
        self.assertFalse([r for r in self.rules(0) if "düzeltme" in r["metin"]])      # öteki satır olduğu gibi
        new = self.read()["akademik"]["rows"][1]
        self.assertEqual(("LISANS", ["Kamu Yönetimi", "Afet Yönetimi"], ["SOZEL"], 70), (new["degree"], new["fields"], new["ales_types"], new["ales_min"]))
        self.assertEqual([], kural_is.bind(D, TABLE)[0])                              # ikinci tur aynı dosya: telefon yeniden indirmez

    def test_the_row_goes_back_when_the_correction_is_gone(self):
        kural_is.bind(D, TABLE)
        for box in (self.ilan, self.kural):
            (box / f"{DUZ}.json").unlink()
        self.assertEqual([ASIL], kural_is.bind(D, TABLE)[0])
        now = self.read()
        self.assertNotIn("duzeltme", now)
        self.assertEqual(original()["akademik"]["rows"][1], {k: v for k, v in now["akademik"]["rows"][1].items() if k != "kural"})
        self.assertTrue([r for r in self.rules(1) if "tezli" in r["metin"]])

    def test_a_correction_without_its_answer_waits(self):
        (self.kural / f"{DUZ}.json").unlink()
        kural_is.bind(D, TABLE)
        self.assertNotIn("duzeltme", self.read())
        self.assertTrue([r for r in self.rules(1) if "tezli" in r["metin"]])

    def change(self, box, lid, how):
        f = box / f"{lid}.json"
        r = json.loads(f.read_text(encoding="utf-8"))
        how(r)
        self.write(box, lid, r)
        if box is self.ilan:        # yanıt o okumanındır
            self.change(self.kural, lid, lambda a: a.update(imza=kural.fingerprint(kural_is.stripped(r))))

    def test_a_phone_that_already_has_the_listing_downloads_it_again(self):
        """Telefon yalnız akademik okuması olan ilanı ai/akademik.json'daki zamana göre indirir. Orası akademik.read_at'ten yazılır: kural
        bağlanınca yalnız üstteki zaman yenileniyor, ilanı önceden indirmiş telefon kuralları hiç almıyordu (2026-12-25)."""
        import akademik
        old = "2026-12-19T00:00:00Z"
        for lid in (ASIL, DUZ):
            self.change(self.ilan, lid, lambda r: (r.update(akademik_yalniz=True), r["akademik"].update(read_at=old)))
        with mock.patch.object(okuyucu, "OUT", self.ilan.parent), mock.patch.object(akademik, "AKADEMIK", True):
            def times():
                akademik.write_index()
                return json.loads((self.ilan.parent / akademik.INDEX).read_text(encoding="utf-8"))["ilanlar"]
            self.assertEqual({ASIL: old, DUZ: old}, times())
            kural_is.bind(D, TABLE)
            now = times()
            self.assertTrue(all(v > old for v in now.values()), now)
            self.assertEqual([], kural_is.bind(D, TABLE)[0])
            # Kuralları bu düzeltmeden önce bağlanmış okuma: içeriği aynı, zamanı bir kez yenilenir.
            r = self.read()
            r["akademik"]["read_at"] = old
            self.write(self.ilan, ASIL, r)
            self.assertEqual([[ASIL], []], [kural_is.bind(D, TABLE)[0] for _ in range(2)])
            self.assertGreater(times()[ASIL], old)

    def test_a_score_the_correction_changes_replaces_the_old_one(self):
        """ODTÜ 878c8c3c denemesi: ALES türü düzeltmede eşit ağırlık oldu, kural eski türü sormaya devam etti; yanlış kişi "Uygun" gördü. ALES
        satırın metninde değil sütunundadır."""
        self.change(self.ilan, DUZ, lambda r: r["akademik"]["rows"][0].update(ales_types=["ESIT_AGIRLIK"], ales_min=75))
        kural_is.bind(D, TABLE)
        self.assertNotIn("duzeltme", self.read())                      # yeni türün şartı yanıtta yok: eski tür sorulmaz, ilan kendi haliyle kalır
        self.change(self.kural, DUZ, lambda a: (a["yanit"]["sartlar"].append(s(3, "akademik", "ALES'ten en az 75 almış olmak.", "ALES EA 75", m("ales", "ESIT_AGIRLIK", en_az=75))), a["yanit"]["kadrolar"][0]["sartlar"].append(3)))
        kural_is.bind(D, TABLE)
        ales = lambda n: [(x["degerler"], x["en_az"]) for r in self.rules(n) for w in r.get("yollar") or [] for x in w if x["alan"] == "ales"]
        self.assertEqual(([(["SOZEL"], 70)], [(["ESIT_AGIRLIK"], 75)]), (ales(0), ales(1)))
        self.assertEqual((["ESIT_AGIRLIK"], 75), tuple(self.read()["akademik"]["rows"][1][k] for k in ("ales_types", "ales_min")))

    def test_a_new_condition_whose_sentence_is_not_found_is_kept(self):
        """Düzeltmenin yanıtındaki kaynak cümle satırda bulunamıyorsa şart sessizce düşmez."""
        far = s(3, "deneyim", "Alanında deneyimli olmak.", "Bir yıl çalıştığını belgelemek", m("deneyim", en_az=360))
        self.change(self.kural, DUZ, lambda a: (a["yanit"]["sartlar"].append(far), a["yanit"]["kadrolar"][0]["sartlar"].append(3)))
        kural_is.bind(D, TABLE)
        self.assertIn("Alanında deneyimli olmak.", [r["metin"] for r in self.rules(1)])

    def test_a_row_the_correction_repeats_is_left_alone(self):
        """Üniversite bütün tabloyu yeniden yayımlayınca değişmeyen kadroda "şartları düzeltme ilanıyla değişti" yazmaz."""
        def same(r):
            r["akademik"]["rows"][0].update({k: v for k, v in original()["akademik"]["rows"][1].items() if k in duzeltme.GECEN})
        self.change(self.ilan, DUZ, same)
        _, told = kural_is.bind(D, TABLE)
        self.assertNotIn("duzeltme", self.read())
        self.assertNotIn("bağlanmadı", str(told))
        self.assertFalse([r for r in self.rules(1) if "düzeltme" in r["metin"]])

    def test_a_correction_that_cannot_be_joined_does_not_take_the_rules_away(self):
        """Düzeltmenin yanıtında satır eksikse asıl ilanın 24 satırı birden kuralsız kalıyordu (9cb537ef denemesi)."""
        good = json.loads((self.kural / f"{DUZ}.json").read_text(encoding="utf-8"))
        for how in (lambda y: y.update(kadrolar=[]), lambda y: y["kadrolar"][0].update(sartlar=[1]), lambda y: y["sartlar"][1].update(baslik="ozel", kaynak="")):
            a = json.loads(json.dumps(good))
            how(a["yanit"])
            self.write(self.kural, DUZ, a)
            _, told = kural_is.bind(D, TABLE)
            self.assertIn("bağlanmadı", told[ASIL][0])
            self.assertNotIn("duzeltme", self.read())
            self.assertTrue([r for r in self.rules(1) if "tezli" in r["metin"]])
            self.assertEqual([], kural_is.bind(D, TABLE)[0])

    def test_an_error_in_the_joining_leaves_every_listing_its_own_rules(self):
        with mock.patch.object(duzeltme, "pairs", side_effect=RuntimeError("bozuk")):
            changed, told = kural_is.bind(D, TABLE)
        self.assertEqual({ASIL, DUZ}, set(changed))
        self.assertIn("bozuk", told["duzeltme"][0])


if __name__ == "__main__":
    unittest.main()
