"""sinama.py testleri: python -I yapay_zeka/test_sinama.py. Motor sahtedir (Java çalışmaz), dosyalar geçici klasördedir."""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kural  # noqa: E402
import kural_is  # noqa: E402
import okuyucu  # noqa: E402
import sinama  # noqa: E402
import sozluk  # noqa: E402
import test_kural_is as base  # noqa: E402

TODAY = dt.date(2026, 12, 26)


class Motor:
    """Telefonun motoru yerine: kadro başına kararı verilen işlevden alır, kaç kez ve hangi kadrolarla çağrıldığını tutar."""

    def __init__(self, judge):
        self.judge, self.calls = judge, []

    def __call__(self, recs, lines, today, staff):
        self.calls.append([r["id"] for r in recs])
        return {n: self.judge(int(i[-4:]), p) for n, i, _, p in lines}


def fair(_, p):
    """Lisans, Hukuk ve 70 puan isteyen kadronun doğru değerlendirilişi."""
    why = []
    if p.get("education") != "LISANS" or "Hukuk" not in p.get("departments", []):
        why.append("EDUCATION FAIL −0 | Bölüm tutmuyor | ")
    if not any(s["score"] >= 70 and s["year"] >= 2025 for s in p.get("scores") or []):
        why.append("KPSS FAIL −0 | Puan yetmiyor | ")
    return ("BLOCKED", 0, why) if why else ("FULL", 100, [])


class Trial(unittest.TestCase):
    """Kural işinin bütünü (kural_is.step) sahte motorla."""
    write, read = base.Job.write, base.Job.read

    def setUp(self):
        base.Job.setUp(self)
        self.answer = base.raw()
        self.answer["kadrolar"].append({"no": 1, "sartlar": [1, 2]})
        rec = base.reading()
        rec["result"]["positions"].append(dict(rec["result"]["positions"][0], title="AVUKAT", other_conditions=["Seyahate engeli olmamak."]))
        self.write(rec)

    def go(self, motor, times=1):
        with mock.patch.object(sinama, "ask", motor), mock.patch.object(sinama, "motor_dir", lambda: Path(self.jar)):
            return [kural_is.step(base.Client(json.dumps(self.answer)), self.listings, {}) for _ in range(times)]

    @property
    def jar(self):
        folder = self.file.parent.parent / "motor"
        folder.mkdir(exist_ok=True)
        (folder / "core-jvm.jar").touch()
        return folder

    def ruled(self):
        return [bool(p.get("kural")) for p in self.read()["result"]["positions"]]

    def test_a_clean_listing_is_tried_once(self):
        m = Motor(fair)
        self.assertEqual([True, False, False], self.go(m, 3))
        self.assertEqual(([True, True], 1), (self.ruled(), len(m.calls)))
        self.assertEqual({}, sinama.load(kural_is.DIR)["ilanlar"][base.LID]["kuralsiz"])

    def test_a_post_nobody_fits_goes_out_without_its_rules(self):
        m = Motor(lambda i, p: ("BLOCKED", 0, ["GENDER FAIL −0 | Çelişki | "]) if i == 1 else fair(i, p))
        self.assertEqual([True], self.go(m))
        self.assertEqual([True, False], self.ruled())
        self.assertEqual(["1"], list(sinama.load(kural_is.DIR)["ilanlar"][base.LID]["kuralsiz"]))
        # Sonraki çalıştırmalar okumayı bir daha yazmaz (telefonlar indirmez), motoru da çağırmaz.
        same = self.file.read_bytes()
        self.assertEqual([False, False], self.go(m, 2))
        self.assertEqual((same, 1), (self.file.read_bytes(), len(m.calls)))
        # Kural değişince kadro yeniden denenir ve kurallarına kavuşur.
        a = json.loads((kural_is.DIR / f"{base.LID}.json").read_text(encoding="utf-8"))
        a["yanit"]["sartlar"][1]["metin"] = "KPSS P3 en az 70 puan."
        (kural_is.DIR / f"{base.LID}.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
        m = Motor(fair)
        self.assertEqual([True], self.go(m))
        self.assertEqual(([True, True], 1), (self.ruled(), len(m.calls)))

    def test_without_the_engine_nothing_changes(self):
        with mock.patch.object(sinama, "motor_dir", lambda: Path("/yok")):
            self.assertTrue(kural_is.step(base.Client(json.dumps(self.answer)), self.listings, {}))
        self.assertEqual(([True, True], False), (self.ruled(), (kural_is.DIR / sinama.FILE).exists()))

    def test_a_finding_does_not_rewrite_the_reading_for_ever(self):
        """2026-12-26, bağımsız inceleme: kuralsız bırakılan kadronun kodunu okuyucunun ve denetimin sözlük geçişi siliyor, sonraki bağlama geri
        yazıyordu: okuma her 15 dakikada iki kez yeni read_at alır, bütün telefonlar onu yeniden indirirdi; P93/P94 koruması da gidiyordu."""
        rec = base.reading()
        rec["result"]["positions"] = [dict(rec["result"]["positions"][0], title=t, education=["ONLISANS"], departments=["Adalet"], kpss_types=["P93"], other_conditions=[t]) for t in ("KATİP", "MEMUR")]
        self.write(rec)
        self.answer["sartlar"][0]["yollar"][0]["hepsi"][0]["degerler"] = ["ONLISANS"]
        self.answer["sartlar"][1]["yollar"][0]["hepsi"][0]["degerler"] = ["P93"]
        m = Motor(lambda i, p: ("BLOCKED", 0, ["GENDER FAIL −0 | Çelişki | "]) if i == 1 else ("FULL", 100, []) if p["education"] == "ONLISANS" and min(s["score"] for s in p["scores"]) >= 70 and p["scores"][0]["year"] > 2023 and p["departments"] == ["Adalet"] else ("BLOCKED", 0, []))
        seen = []
        for _ in range(3):
            sozluk.sweep()
            self.go(m)
            for _ in range(2):
                sozluk.sweep()
                seen.append(self.file.read_bytes())
        self.assertEqual((1, 1), (len(set(seen)), len(m.calls)))
        one, two = self.read()["result"]["positions"]
        self.assertEqual((True, False, True), ("kural" in one, "kural" in two, "kural_denendi" in two))
        self.assertTrue(two["kod"])
        self.assertEqual(one["kod"], two["kod"])

    def test_a_broken_engine_is_not_held_against_the_reading(self):
        """2026-12-26, bağımsız inceleme: 45 dakika cevap vermeyen motor düzelse de o ilan bir daha denenmiyordu."""
        calls = []
        self.go(lambda *_: calls.append(1), 6)
        self.assertEqual(([True, True], 12), (self.ruled(), len(calls)))        # her çalıştırmada okuma ve bilinen küçük soru
        self.assertEqual({}, sinama.load(kural_is.DIR)["olmadi"])
        m = Motor(lambda i, p: ("BLOCKED", 0, ["GENDER FAIL −0 | Çelişki | "]) if i == 1 else fair(i, p))
        self.go(m)
        self.assertEqual([True, False], self.ruled())

    def test_the_reading_that_breaks_the_engine_is_found_and_left(self):
        recs = [base.reading(id=c * 20) for c in "abc"]
        for r in recs:
            r["result"]["positions"][0]["kural"] = [0]
            r["result"]["kurallar"] = {"sartlar": [{"baslik": "ogrenim", "sinif": "karsilastir", "yollar": [[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]]}]}
            (okuyucu.RESULTS / f"{r['id']}.json").write_text("{}", encoding="utf-8")
        kural_is.DIR.mkdir(exist_ok=True)
        m, saved = Motor(fair), sinama.load(kural_is.DIR)

        def engine(rows, lines, today, staff):
            got = m(rows, lines, today, staff)
            return None if any(r["id"].startswith("b") for r in rows) else got

        def step(today):
            before = len(m.calls)
            todo = [(sinama.content(r), r) for r in recs if r["id"] not in saved["ilanlar"]]
            sinama.step(kural_is.DIR, todo, saved, base.D, today, engine)
            return len(m.calls) - before
        # Takım cevapsız, motor sağlam: üçü tek tek denenir, ikisi biter.
        self.assertEqual((6, ["a" * 20, "c" * 20]), (step(TODAY), sorted(saved["ilanlar"])))
        self.assertEqual([2, 2, 0, 0], [step(TODAY) for _ in range(4)])         # üç denemeden sonra o gün bırakılır
        self.assertEqual([sinama.content(recs[1]), 3, TODAY.isoformat()], saved["olmadi"]["b" * 20])
        self.assertIn("bbbbbbbb", sinama.trouble(sinama.load(kural_is.DIR)) if (sinama.motor_dir() / "core-jvm.jar").is_file() else "bbbbbbbb")
        self.assertEqual([2, 0], [step(TODAY + dt.timedelta(1)) for _ in range(2)])     # ertesi gün bir kez daha

    def test_known_findings_are_tried_first(self):
        """İçerik izleri topluca değişince (SURUM) bozukluğu bilinen kural sırasını beklerken yayına dönmesin."""
        recs = [base.reading(id=f"{n:02d}" + "a" * 18) for n in range(sinama.PER_RUN + 3)]
        for r in recs:
            r["result"]["positions"][0]["kural"] = [0]
            r["result"]["kurallar"] = {"sartlar": [{"baslik": "ogrenim", "sinif": "karsilastir", "yollar": [[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]]}]}
        m, last = Motor(fair), recs[-1]["id"]
        kural_is.DIR.mkdir(exist_ok=True)
        sinama.step(kural_is.DIR, [("iz", r) for r in recs], {"ilanlar": {last: {"iz": "eski", "kuralsiz": {"0": [["kimse"]]}}}, "olmadi": {}}, base.D, TODAY, m)
        self.assertEqual((sinama.PER_RUN, f"{last[:16]}0000"), (len(m.calls[0]), m.calls[0][0]))

    def test_a_damaged_record_is_read_as_untried(self):
        f = kural_is.DIR / sinama.FILE
        good = {"iz": "a", "kuralsiz": {"0": [["kimse", "x", "y"]]}}
        for text, want in (("", {}), ("null", {}), ("[1]", {}), ('{"ilanlar": 3}', {}), (json.dumps({"ilanlar": {"a": good, "b": "metin", "c": {"iz": 1, "kuralsiz": {}}, "d": {"iz": "x", "kuralsiz": {"abc": []}}}, "olmadi": {"a": 5}}), {"a": good})):
            f.write_text(text, encoding="utf-8")
            self.assertEqual({"ilanlar": want, "olmadi": {}}, sinama.load(kural_is.DIR), text[:40])

    def test_an_error_leaves_the_rules_in_place(self):
        def broken(*_):
            raise RuntimeError("bozuk")
        self.assertEqual([True, False], self.go(broken, 2))
        self.assertEqual([True, True], self.ruled())

    def test_switched_off_the_rules_come_back(self):
        m = Motor(lambda i, p: ("BLOCKED", 0, []))
        self.go(m)
        self.assertEqual([False, False], self.ruled())
        with mock.patch.object(sinama, "SINAMA", False):
            self.assertEqual([True, False], self.go(m, 2))
        self.assertEqual(([True, True], 1), (self.ruled(), len(m.calls)))

    def test_one_odd_reading_does_not_stop_the_others(self):
        ok, odd = base.reading(), base.reading(id="f" * 20)
        for r in (ok, odd):
            r["result"]["positions"][0]["kural"] = [0]
            r["result"]["kurallar"] = {"sartlar": [{"baslik": "ogrenim", "sinif": "karsilastir", "yollar": [[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]]}]}
        odd["result"]["positions"][0]["age_years"] = "otuz"
        self.assertEqual([base.LID], list(sinama.test([("a", odd), ("b", ok)], base.D, TODAY, Motor(fair))))


class Questions(unittest.TestCase):
    def ask(self, judge, **post):
        rec = base.reading()
        rec["result"]["positions"][0].update(post, kural=[0])
        rec["result"]["kurallar"] = {"sartlar": [{"baslik": "ogrenim", "sinif": "karsilastir", "yollar": [[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]]}]}
        got = sinama.test([("iz", rec)], base.D, TODAY, Motor(judge))
        return {(k, n) for fs in got[base.LID]["kuralsiz"].values() for k, n, _ in fs}

    def test_the_four_findings(self):
        self.assertEqual(set(), self.ask(fair))
        self.assertEqual({("kimse", "LISANS · Hukuk · KADIN · 25 yaş")}, self.ask(lambda *_: ("BLOCKED", 0, [])))
        # Hiçbir şarta bakılmıyor: listeyle ilgisiz bölüm Tam Uygun, puanı yetmeyen ve süresi geçen de öyle.
        kinds = self.ask(lambda *_: ("FULL", 100, []))
        self.assertEqual({"ilgisiz", "eksik"}, {k for k, _ in kinds})
        self.assertLessEqual({("eksik", "LISANS: KPSS 70 altı"), ("eksik", "LISANS: KPSS puanının süresi geçmiş"), ("eksik", "LISANS: bir alt öğrenim")}, kinds)
        # İlk okumanın listesindeki dördüncü bölüm kuralda yok: mezunu eleniyor.
        listed = ["Hukuk", "Maliye", "İktisat", "Kamu Yönetimi", "Sosyoloji"]
        self.assertEqual({("bolum", "Sosyoloji")}, self.ask(lambda i, p: fair(i, dict(p, departments=["Hukuk"] if set(p["departments"]) & set(listed[:4]) else p["departments"])), departments=listed))

    def test_a_missing_condition_the_phone_names_is_no_finding(self):
        """Yüzde aynı kalsa da telefon eksikliği söylüyorsa kural çalışıyordur."""
        def judge(i, p):
            v = fair(i, p)
            return ("PARTIAL", 100, ["LICENSE WARN −0 | Ehliyeti kontrol edin | "]) if v[0] == "FULL" and not p["hasDriving"] else v
        self.assertEqual(set(), self.ask(judge, license_classes=["B"]))
        self.assertEqual({("eksik", "LISANS: ehliyeti yok")}, self.ask(fair, license_classes=["B"]))

    def test_the_people_carry_what_the_post_asks(self):
        post = dict(base.reading()["result"]["positions"][0], gender="ERKEK", age_years=30, kural=[])
        qs = sinama.exam_questions(base.reading(), post, TODAY, base.D)
        p = qs[0].who
        self.assertEqual(("tam", "ERKEK", "YAPTI", ["Hukuk"], ["P3", "P3"]), (qs[0].kind, p["gender"], p["military"], p["departments"], [s["type"] for s in p["scores"]]))
        old = next(q for q in qs if "30 yaş sınırının üstünde" in q.name)
        self.assertEqual((0, 33), (old.base, TODAY.year - (dt.date(1970, 1, 1) + dt.timedelta(old.who["birthDay"])).year))
        self.assertEqual("KADIN", next(q for q in qs if "öteki cinsiyet" in q.name).who["gender"])

    def questions(self, rules, **post):
        rec = base.reading()
        rec["result"]["general_conditions"] = post.pop("general", [])
        rec["result"]["positions"][0].update(post, kural=list(range(len(rules))))
        rec["result"]["positions"].append({"title": "ŞOFÖR", "education": ["LISANS"]})
        rec["result"]["kurallar"] = {"sartlar": [{"baslik": b, "sinif": "karsilastir" if ways else "kontrol", "metin": text, "yollar": ways} for b, text, ways in rules]}
        return sinama.exam_questions(rec, rec["result"]["positions"][0], TODAY, base.D)

    @staticmethod
    def names(qs, kind="eksik"):
        return [q.name.split(": ")[-1] for q in qs if q.kind == kind]

    def test_the_people_can_carry_every_condition_of_the_profile(self):
        """2026-12-26, bağımsız inceleme: bu kadroların doğru kuralı, örnek kişi şartı taşıyamadığı için "kimse" diye düşüyordu."""
        ask, lisans = self.questions, ("ogrenim", "", [[{"alan": "egitim", "degerler": ["LISANS"], "her": True}]])
        for level, kind in (("ORTAOGRETIM", "P122"), ("ONLISANS", "P123"), ("LISANS", "P124")):     # DHBT
            self.assertEqual({kind}, {s["type"] for q in ask([lisans], education=[level], kpss_types=[kind])[:1] for s in q.who["scores"]})
        for way, home in (({"alan": "ikamet", "degerler": [], "ek": "isyeri"}, "İzmir"), ({"alan": "ikamet", "degerler": ["Bartın", "Karabük"]}, "Bartın")):
            qs = ask([lisans, ("ikamet", "", [[way]])], place="İZMİR", other_conditions=["Bartın ya da Karabük ilinde ikamet etmek."])
            self.assertEqual(home, qs[0].who["homeCity"])
            self.assertNotIn(next(q for q in qs if "başka ilde" in q.name).who["homeCity"], ("Bartın", "Karabük", "İzmir"))
        tall = [[{"alan": "cinsiyet", "degerler": ["ERKEK"]}, {"alan": "boy", "en_az": 180}], [{"alan": "cinsiyet", "degerler": ["KADIN"]}, {"alan": "boy", "en_az": 170}]]
        self.assertEqual({("KADIN", 172), ("ERKEK", 182)}, {(q.who["gender"], q.who["heightCm"]) for q in ask([lisans, ("boy_kilo", "", tall)]) if q.kind == "tam"})
        self.assertEqual([], ask([lisans, ("ozel", "", [[{"alan": "grup", "degerler": ["ESKI_HUKUMLU"]}]])]))        # profilde yeri yok: sorulmaz
        self.assertTrue(ask([lisans, ("ozel", "", [[{"alan": "grup", "degerler": ["ENGELLI"]}]])])[0].who["ekpss"])
        basic = ask([("ogrenim", "", [[{"alan": "egitim", "degerler": ["ILKOGRETIM"]}]])], education=[], departments=[], kpss_types=[], min_score=None)
        self.assertEqual({("ORTAOKUL", None, 0)}, {(q.who.get("basicSchool"), q.who.get("education"), len(q.who["scores"])) for q in basic})
        self.assertIn("Gazetecilik", [q.who["departments"][0] for q in ask([lisans], departments=[], any_department=True)])      # İletişim Fakültesi

    def test_only_what_the_rule_must_answer_is_asked(self):
        """Şart "kontrol" yazılmışsa, onsuz bir yol varsa ya da cümle başka kadronun ya da işe girdikten sonrasınınsa bulgu aranmaz."""
        ask, name = self.questions, self.names
        lisans, card = ("ogrenim", "", [[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]]), {"alan": "belge", "degerler": ["Bilgisayar işletmenliği sertifikası"]}
        said = "Bilgisayar işletmenliği sertifikasına sahip olmak."
        self.assertIn("belgesi yok", name(ask([lisans, ("belge", said, [[card]])], other_conditions=[said])))
        for rules in ([("belge", said, [])], [("ozel", said, [])], [("belge", said, [[card], [{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Hukuk"]}]])]):
            self.assertNotIn("belgesi yok", name(ask([lisans, *rules], other_conditions=[said])), rules)
        drive = ("ehliyet", "", [[{"alan": "ehliyet", "degerler": ["B"]}]])
        self.assertIn("ehliyeti yok", name(ask([lisans, drive], general=["En az B sınıfı sürücü belgesine sahip olmak."])))
        self.assertNotIn("ehliyeti yok", name(ask([lisans], general=["Şoför kadrosu için en az B sınıfı sürücü belgesine sahip olmak."])))
        self.assertIn("deneyimi yok", name(ask([lisans], general=["Alanında en az 3 yıl deneyime sahip olmak."])))
        self.assertNotIn("deneyimi yok", name(ask([lisans], general=["Göreve başlayanlar en az 3 yıl görev yapmak zorundadır."])))
        # Düzeye göre yaş sınırı: en genişinin üstü sorulur.
        for a, b in (({"alan": "yas", "en_cok": 27}, {"alan": "yas", "en_cok": 32}), ({"alan": "dogum", "degerler": ["1999-01-01"], "ek": "ve_sonra"}, {"alan": "dogum", "degerler": ["1994-01-01"], "ek": "ve_sonra"})):
            by = [[{"alan": "egitim", "degerler": ["LISANS"]}, a], [{"alan": "egitim", "degerler": ["YUKSEK_LISANS"]}, b]]
            self.assertIn("32 yaş sınırının üstünde", name(ask([lisans, ("yas", "", by)], age_years=27)))

    def test_departments_that_hold_only_at_another_level(self):
        ways = [[{"alan": "egitim", "degerler": ["LISANS"], "bolum": ["Maliye"]}], [{"alan": "egitim", "degerler": ["ONLISANS"], "bolum": ["Adalet"]}]]
        qs = self.questions([("ogrenim", "", ways)], education=["ONLISANS", "LISANS"], departments=["Maliye", "Adalet", "Lojistik"])
        self.assertEqual({"ONLISANS": ["Adalet", "Lojistik"], "LISANS": ["Maliye", "Lojistik"]},
                         {e: [q.name for q in qs if q.kind == "bolum" and q.who["education"] == e] for e in ("ONLISANS", "LISANS")})
        # "Her lisans bölümü; ön lisansta yalnız Adalet": lisansta ilgisiz bölüm yoktur, ön lisansta vardır.
        ways[0][0] = {"alan": "egitim", "degerler": ["LISANS"], "her": True}
        qs = self.questions([("ogrenim", "", ways)], education=["ONLISANS", "LISANS"], departments=["Adalet"])
        self.assertEqual({"ONLISANS"}, {q.who["education"] for q in qs if q.kind == "ilgisiz"})

    def test_a_school_the_profile_does_not_know_proves_nothing(self):
        """Gerçek ilan (Siber Güvenlik Başkanlığı): lise dalının adı profilde bulunamayınca herkes eleniyor, doğru kural düşüyordu."""
        no_school = lambda *_: ("BLOCKED", 0, ["EDUCATION FAIL −0 | Alan tutmuyor | "])
        odd = dict(education=["ORTAOGRETIM"], departments=["Uydurma Teknolojisi Alanı - Olmayan Dalı"], kpss_types=["P94"])
        self.assertEqual(set(), self.ask(no_school, **odd))
        self.assertEqual({"kimse"}, {k for k, _ in self.ask(lambda *_: ("BLOCKED", 0, ["GENDER FAIL −0 | Çelişki | "]), **odd)})
        self.assertEqual({"kimse"}, {k for k, _ in self.ask(no_school)})

    def test_the_engines_two_answer_files(self):
        text = "S4 | KURUM | A | B unvan | PARTIAL 80\n      KPSS WARN −20 | a | b\nS4 | KURUM | A | C unvan | BLOCKED 0\n      AGE FAIL −0 | c | d\nS5 | K | 1 | FULL 100\n"
        self.assertEqual({4: ("PARTIAL", 80, ["KPSS WARN −20 | a | b"]), 5: ("FULL", 100, [])}, sinama.parsed(text, False))
        self.assertEqual({7: ("LOW", 60, ["ACADEMIC_FIELD WARN Alan uymuyor -40"])}, sinama.parsed("0123abcd [3] S7 | KURAL LOW 60 | ACADEMIC_FIELD WARN Alan uymuyor -40\n", True))


if __name__ == "__main__":
    unittest.main()
