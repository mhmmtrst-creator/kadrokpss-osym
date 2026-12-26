"""ikiz.py testleri: python -I yapay_zeka/test_ikiz.py. Ağa çıkmaz; dosyalar geçici klasördedir."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akademik  # noqa: E402
import duzeltme  # noqa: E402
import ikiz  # noqa: E402
import kural  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402
import sinama  # noqa: E402
import sozluk  # noqa: E402

D, _ = sozluk.load()
TABLE = sozluk.twins()
UYE, ELEMAN = "a" * 20, "b" * 20
RANKS = ["DR_OGR_UYESI", "ARASTIRMA_GOREVLISI", "PROFESOR", "PROFESOR"]      # araştırma görevlisi satırı ortada: sıralar kayar


def row(rank, dep, **k):
    return {"no": "", "rank": rank, "rank_text": rank, "faculty": "Mühendislik Fakültesi", "department": dep, "division": "", "count": 1, "conditions": f"{dep} doktorası olmak.", "fields": [dep],
            "degree": "DOKTORA", "study": [], "ales_types": [], "ales_min": 0, "language_min": 0, "foreign_language_post": False, "age_limit": 0, "age_rule": "", **k}


def rec(lid, title, rng, ranks=RANKS, institution="ESKİŞEHİR TEKNİK ÜNİVERSİTESİ"):
    rows = [row(r, d) for r, d in zip(ranks, ("Fizik", "Kimya", "Matematik", "Biyoloji", "Makine Mühendisliği"))]
    said = int(title.split()[0]) if title[0].isdigit() else 0
    warn = [f"açıklanan toplam {said}, satırların toplamı {len(rows)}"] if said and said != len(rows) else []
    return {"schema": 2, "id": lid, "institution": institution, "title": title, "range": rng, "read_at": "2026-12-22T00:00:00Z", "result": {"positions": [], "academic": True},
            "akademik": {"declared_total": said, "apply_start": "2026-12-22", "apply_end": "2027-01-06", "rows": rows, "uyarilar": warn + ["2. satırda tür yok"]}, "akademik_yalniz": True}


def members(**k):
    return rec(UYE, "3 ÖĞRETİM ÜYESİ ALACAK", "22 Aralık - 5 Ocak", **k)


def staff(**k):
    return rec(ELEMAN, "1 ÖĞRETİM ELEMANI ALACAK", "22 Aralık - 6 Ocak", **k)


def s(i, text, *ms):
    return {"id": i, "baslik": "ogrenim" if ms else "ozel", "metin": text, "kaynak": text, "sinif": "karsilastir" if ms else "bilgi", "yollar": [{"hepsi": list(ms)}] if ms else []}


def m(alan, *v):
    return {"alan": alan, "degerler": list(v), "en_az": None, "en_cok": None, "gun": "", "ek": "", "isler": [], "kodlar": []}


def answer(n=4):
    own = [s(i + 2, f"{d} lisans mezunu olmak.", m("ogrenim", "LISANS"), m("bolum", d)) for i, d in enumerate(("Fizik", "Kimya", "Matematik", "Biyoloji", "Makine Mühendisliği")[:n])]
    return {"sartlar": [s(1, "Başvuru şahsen yapılır."), *own], "kadrolar": [{"no": i, "sartlar": [1, i + 2]} for i in range(n)], "eksik_kadro": [], "notlar": ""}


class Match(unittest.TestCase):
    def test_two_listings_of_one_document(self):
        self.assertEqual({UYE: ([ELEMAN], [0, 2, 3]), ELEMAN: ([UYE], [1])}, ikiz.pairs({UYE: members(), ELEMAN: staff()}))

    def test_nothing_is_split_when_in_doubt(self):
        other = members(institution="SİİRT ÜNİVERSİTESİ")
        longer = members(ranks=[*RANKS, "PROFESOR"])
        moved = members()
        moved["akademik"]["rows"][0]["division"] = "Göz Hastalıkları Ana Bilim Dalı"
        moved2 = staff()
        moved2["akademik"]["rows"][0]["division"] = "Kalp Damar Cerrahisi Ana Bilim Dalı"
        cases = {"tek ilan": {UYE: members()}, "kurum": {UYE: other, ELEMAN: staff()}, "satır sayısı": {UYE: longer, ELEMAN: staff()}, "başka satır": {UYE: moved, ELEMAN: moved2},
                 "başlıkta sayı yok": {UYE: {**members(), "title": "ÖĞRETİM ÜYESİ ALIMI"}, ELEMAN: staff()},
                 "düzeltme ilanı": {UYE: {**members(), "title": "3 ÖĞRETİM ÜYESİ DÜZELTME İLANI"}, ELEMAN: staff()},
                 "sayılar satırları bölmüyor": {UYE: {**members(), "title": "2 ÖĞRETİM ÜYESİ ALACAK"}, ELEMAN: staff()},
                 "bütün satırlar kendisinin": {UYE: {**members(), "title": "4 ÖĞRETİM ELEMANI ALACAK"}, ELEMAN: staff()},
                 "iki ilan aynı satırları istiyor": {UYE: {**members(), "title": "1 ÖĞRETİM ELEMANI ALACAK"}, ELEMAN: staff()}}
        for k, recs in cases.items():
            self.assertEqual({}, ikiz.pairs(recs), k)

    def test_a_number_two_groups_could_give(self):
        """Sayı tek başına yetmez: 1 kişilik iki unvandan "1 ÖĞRETİM ELEMANI" hangisi, ikizinin başlığındaki söz söyler; o da söylemiyorsa ayrılmaz."""
        vague = {**members(), "title": "3 ÖĞRETİM ELEMANI ALACAK"}
        self.assertEqual([{"DR_OGR_UYESI", "PROFESOR"}], [{RANKS[i] for i in ikiz.pairs({UYE: members(), ELEMAN: staff()})[UYE][1]}])
        self.assertEqual({}, ikiz.pairs({UYE: vague, ELEMAN: staff()}))
        self.assertEqual([1], ikiz.pairs({UYE: vague, ELEMAN: {**staff(), "title": "1 ARAŞTIRMA GÖREVLİSİ ALACAK"}})[ELEMAN][1])

    def test_three_listings_of_one_document(self):
        c = "c" * 20
        recs = {UYE: members(ranks=["PROFESOR", "OGRETIM_GOREVLISI", "PROFESOR", "ARASTIRMA_GOREVLISI", "PROFESOR"]), ELEMAN: staff(ranks=["PROFESOR", "OGRETIM_GOREVLISI", "PROFESOR", "ARASTIRMA_GOREVLISI", "PROFESOR"])}
        recs[c] = {**recs[ELEMAN], "id": c, "title": "1 ARAŞTIRMA GÖREVLİSİ ALACAK"}
        self.assertEqual({UYE: ([ELEMAN, c], [0, 2, 4]), ELEMAN: ([UYE, c], [1]), c: ([UYE, ELEMAN], [3])}, ikiz.pairs(recs))

    def test_the_split_and_back(self):
        for r, keep in ((members(), [0, 2, 3]), (staff(), [1])):
            new, y = ikiz.split(r, answer(), ["x"], keep)
            self.assertEqual([r["akademik"]["rows"][i] for i in keep], new["akademik"]["rows"])
            self.assertEqual(["2. satırda tür yok"], new["akademik"]["uyarilar"])
            self.assertEqual([k for k in range(len(keep))], [k["no"] for k in y["kadrolar"]])
            for k, i in zip(y["kadrolar"], keep):       # her satır kendi şartını taşır
                self.assertEqual([1, i + 2], k["sartlar"])
            self.assertEqual({1, *(i + 2 for i in keep)}, {x["id"] for x in y["sartlar"]})
            ikiz.undone(new)
            self.assertEqual(r, new)

    def test_the_last_day_of_its_own_listing(self):
        """Eskişehir Teknik: ortak belgenin takvimi 6 Ocak yazıyor, öğretim üyesi ilanının süresi portalda 5 Ocak'ta bitiyor."""
        self.assertEqual("2027-01-05", ikiz.split(members(), None, ["x"], [0])[0]["akademik"]["apply_end"])
        self.assertEqual("2027-01-06", ikiz.split(staff(), None, ["x"], [1])[0]["akademik"]["apply_end"])
        self.assertEqual("2027-01-06", ikiz.split({**members(), "range": "22 Aralık - 9 Ocak"}, None, ["x"], [0])[0]["akademik"]["apply_end"])     # geç olan yazılmaz

    def test_the_exam_days_are_not_the_members(self):
        """51386b7e: araştırma görevlilerinin ön değerlendirme ve sınav günleri, öğretim üyesi ilanının takviminde görünüyordu."""
        days = {"pre_eval_date": "2027-01-12", "exam_date": "2027-01-19", "result_date": "2027-01-26"}
        for r, keep, left in ((members(), [0, 2, 3], ["", "", ""]), (staff(), [1], [*days.values()]), (members(), [0, 1], [*days.values()])):
            r["akademik"].update(days)
            new = ikiz.split(r, None, ["x"], keep)[0]
            self.assertEqual(left, [new["akademik"][k] for k in days])
            ikiz.undone(new)
            self.assertEqual(r, new)

    def test_a_row_read_again_starts_whole(self):
        old = ikiz.split(members(), None, [ELEMAN], [0, 2, 3])[0]
        old["akademik_yalniz"] = False
        self.assertNotIn("ikiz", akademik.record(UYE, {}, {"rows": []}, [], "m", old, "2026-12-26T00:00:00Z"))


class Bind(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ilan, self.kural = Path(tmp.name) / "ilan", Path(tmp.name) / "kural"
        for d in (self.ilan, self.kural):
            d.mkdir()
        for target, name, value in ((okuyucu, "RESULTS", self.ilan), (kural_is, "DIR", self.kural), (kural_is, "STATE", self.kural / "durum.json"), (kural, "KURAL", True),
                                    (sinama, "motor_dir", lambda: Path(tmp.name) / "motor-yok")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        for r in (members(), staff()):
            self.write(self.ilan, r["id"], r)
            self.write(self.kural, r["id"], {"imza": kural.fingerprint(kural_is.stripped(r)), "yanit": answer()})

    @staticmethod
    def write(box, lid, what):
        (box / f"{lid}.json").write_text(json.dumps(what, ensure_ascii=False), encoding="utf-8")

    def read(self, lid):
        return json.loads((self.ilan / f"{lid}.json").read_text(encoding="utf-8"))

    def said(self, lid):
        a = self.read(lid)["akademik"]
        return [(r["rank"], r["department"], [a["kurallar"]["sartlar"][k]["metin"] for k in r["kural"]]) for r in a["rows"]]

    def test_each_listing_shows_its_own_posts(self):
        changed, told = kural_is.bind(D, TABLE)
        self.assertEqual(({UYE, ELEMAN}, {}), (set(changed), {k: v for k, v in told.items() if v}))
        self.assertEqual(["Fizik", "Matematik", "Biyoloji"], [d for _, d, _ in self.said(UYE)])
        self.assertEqual([("ARASTIRMA_GOREVLISI", "Kimya")], [(r, d) for r, d, _ in self.said(ELEMAN)])
        for lid in (UYE, ELEMAN):
            for _, dep, texts in self.said(lid):
                self.assertIn(f"{dep} lisans mezunu olmak.", texts)
            r = self.read(lid)["akademik"]
            self.assertEqual(r["declared_total"], sum(x["count"] for x in r["rows"]))        # telefon "verisi doğrulanamadı" demez
        self.assertEqual([], kural_is.bind(D, TABLE)[0])                                     # ikinci tur aynı dosya

    def test_the_table_is_whole_again_when_the_twin_is_gone(self):
        kural_is.bind(D, TABLE)
        for box in (self.ilan, self.kural):
            (box / f"{ELEMAN}.json").unlink()
        self.assertEqual([UYE], kural_is.bind(D, TABLE)[0])
        now = self.read(UYE)
        self.assertNotIn("ikiz", now)
        self.assertEqual(members()["akademik"]["rows"], [{k: v for k, v in r.items() if k != "kural"} for r in now["akademik"]["rows"]])

    def test_no_new_paid_reading(self):
        """Bölünen okumanın kadro listesi kısalır; imza bölünmemiş listenindir, ilan yeniden okunmaya gitmez."""
        kural_is.bind(D, TABLE)
        for lid in (UYE, ELEMAN):
            self.assertIn("ikiz", self.read(lid))
            rec = {**self.read(lid), "range": ""}       # süresi bitmiş sayılmasın
            self.assertEqual("kuralları var", kural_is.why_not(rec, lid, {"pending": [], "attempts": {}}))

    def test_without_its_answer_the_rows_are_split_too(self):
        (self.kural / f"{UYE}.json").unlink()
        kural_is.bind(D, TABLE)
        r = self.read(UYE)["akademik"]
        self.assertEqual((3, False), (len(r["rows"]), "kurallar" in r))


if __name__ == "__main__":
    unittest.main()
