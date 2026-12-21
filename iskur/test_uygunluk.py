# -*- coding: utf-8 -*-
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oku  # noqa: E402
import uygunluk  # noqa: E402,F811


class _NoReader:  # testler gerçek okuyucuya (ücretli) hiç ulaşmaz
    def __init__(self):
        raise AssertionError("testte gerçek okuyucu çağrıldı")


uygunluk.Reader = _NoReader
import uygunluk as u  # noqa: E402
import ek  # noqa: E402

ek.EK = False  # resmî ilan ekleri test_ek.py'de

TODAY = dt.date(2026, 12, 19)


def job(i, il="SİNOP", scope="İl Geneli Başvuru", **kw):
    j = oku.new_job(id=str(i), occupation="Temizlik Görevlisi", employer=f"{il} İL SAĞLIK MÜDÜRLÜĞÜ", scope=scope, il=il, ilce="MERKEZ",
                    deadline="2026-12-30", minEducation="İlköğretim", maxEducation="Ortaöğretim (Lise ve Dengi)", method="LOTTERY",
                    specialTerms="1) 18 yaşını tamamlamış, 40 yaşından gün almamış olmak.", detailLoaded=True, detailKey="k")
    j.update(kw)
    return j


def raw(j):
    return {"schema": 2, "id": "x", "institution": u.INSTITUTION, "title": j["occupation"], "range": "", "read_at": "2026-12-19T10:00:00Z",
            "model": "m", "reading": 3,
            "result": {"declared_total": None, "academic": False, "kpss_year": None, "apply_start": None, "apply_end": None,
                       "general_conditions": [], "notes": "",
                       "positions": [{"code": None, "title": j["occupation"], "place": None, "count": None, "places": [],
                                      "education": ["ORTAOGRETIM"], "kpss_types": [], "department_kpss": [], "min_score": None,
                                      "departments": [], "any_department": True, "gender": None, "age_years": 40,
                                      "age_rule": "gun_almamis", "license_classes": [],
                                      "other_conditions": ["18 yaşını tamamlamış, 40 yaşından gün almamış olmak."]}]}}


class Reads:
    def __init__(self):
        self.n = 0

    def __call__(self, j):
        self.n += 1
        return raw(j)


class Text(unittest.TestCase):
    def test_the_text_has_no_employer_province_or_date(self):
        d = u.document(job(1))
        for word in ("SİNOP", "MÜDÜRLÜĞÜ", "MERKEZ", "2026"):
            self.assertNotIn(word, d)
        self.assertEqual(u.key(u.document(job(1))), u.key(u.document(job(2, il="ANKARA"))))
        self.assertNotEqual(u.key(d), u.key(u.document(job(3, maxEducation="Lisans"))))

    def test_the_experience_field_is_a_line_of_its_own(self):
        plain = u.document(job(1))
        self.assertNotIn("deneyim", plain.lower().split("ilanın özel şartları")[0])
        self.assertEqual(plain, u.document(job(1, experienceMonths=None)))  # nothing new: the key stays
        self.assertIn("\nMeslekte deneyim: en az 5 yıl\n", u.document(job(1, experienceMonths=60)))
        self.assertIn("\nMeslekte deneyim: en az 1 yıl 6 ay\n", u.document(job(1, experienceMonths=18)))
        self.assertIn("\nMeslekte deneyim: en az 6 ay\n", u.document(job(1, experienceMonths=6)))
        self.assertNotEqual(u.key(plain), u.key(u.document(job(1, experienceMonths=60))))  # read again by itself
        self.assertEqual(plain, u.document(job(1, experienceMonths=0)))

    def test_the_program_table_is_a_line_of_its_own(self):
        plain = u.document(job(1))
        # A key that existed before the programs field must not change (frozen 2026-12-19, with the experience line).
        self.assertEqual("7b725e9f49c6d3227d99", u.key(plain))
        for none in (None, [], [{"level": "Lisans", "name": "  "}], ["İŞLETME"]):
            self.assertEqual(plain, u.document(job(1, programs=none)))
        ps = [{"level": "Lisans", "name": "EKONOMİ VE FİNANS"}, {"level": "Lisans", "name": "İŞLETME"},
              {"level": "Önlisans", "name": "MUHASEBE VE VERGİ UYGULAMALARI"}, {"level": "Lisans", "name": "İKTİSAT"},
              {"level": "", "name": "BİLGİSAYAR İLE ÇİZİM"}, {"level": "Lisans", "name": "işletme"}]
        d = u.document(job(1, programs=ps))
        self.assertIn("\nAranan öğrenim ve bölümler (e-Şube alanı): Lisans: Ekonomi ve Finans; İşletme; İktisat"
                      " / Önlisans: Muhasebe ve Vergi Uygulamaları / Düzey belirtilmemiş: Bilgisayar ile Çizim\nİlanın özel şartları:", d)
        self.assertNotEqual(u.key(plain), u.key(d))
        with_exp = u.document(job(1, experienceMonths=12, programs=ps[:1]))
        self.assertIn("\nMeslekte deneyim: en az 1 yıl\nAranan öğrenim ve bölümler (e-Şube alanı): Lisans: Ekonomi ve Finans\n", with_exp)

    def test_turkish_names(self):
        self.assertEqual([u.tr_title(s) for s in ("KIRKLARELİ", "İSTANBUL", "AĞRI", "ŞANLIURFA")],
                         ["Kırklareli", "İstanbul", "Ağrı", "Şanlıurfa"])

    def test_residence_comes_from_the_scope(self):
        self.assertEqual(u.residence(job(1))[1][0]["iller"], ["Sinop"])
        self.assertEqual(u.residence(job(1))[1][0]["ilce"], "")
        self.assertEqual(u.residence(job(1, scope="İlçe Geneli Başvuru"))[1][0]["ilce"], "Merkez")
        self.assertEqual(u.residence(job(1, scope="Ülke Geneli Başvuru")), (None, None))

    def test_the_upper_limit_becomes_a_sentence_once(self):
        r = u.with_limit(raw(job(1)), job(1))
        first = r["result"]["positions"][0]["other_conditions"][0]
        self.assertIn("daha üst öğrenim mezunları başvuramaz", first)
        self.assertEqual(len(u.with_limit(r, job(1))["result"]["positions"][0]["other_conditions"]), 2)
        self.assertEqual(len(u.with_limit(raw(job(1)), job(1, maxEducation=None))["result"]["positions"][0]["other_conditions"]), 1)


    def test_at_least_primary_school_takes_every_level(self):
        # Sağlık Bakanlığı temizlik görevlisi (2026-12-21): "En az 5 yıllık ilkokul": okuyucu öğrenimi boş bırakıyor (şemada
        # ilköğretim yok), telefon herkese "öğrenim okunamadı" diyordu. Lise ve üstü herkes başvurabilir.
        def bare():
            r = raw(job(1))
            p = r["result"]["positions"][0]
            p["education"], p["any_department"] = [], False
            p["other_conditions"] = ["Öğrenim: En az 5 yıllık ilkokul mezunu olmak (Yetişkinler II. Kademe Eğitimi Başarı Belgesine sahip olanlar dahil)."]
            return r
        out = u.with_floor(bare(), job(1, minEducation=None, maxEducation=None))["result"]["positions"][0]
        self.assertEqual((out["education"], out["any_department"]), (["ORTAOGRETIM", "ONLISANS", "LISANS"], True))
        # e-Şube'nin "en çok öğrenim" alanı varsa o düzeye kadar.
        self.assertEqual(u.with_floor(bare(), job(1))["result"]["positions"][0]["education"], ["ORTAOGRETIM"])
        # Yalnızca ilköğretim, okunmuş öğrenim ya da "en fazla" cümlesi: dokunulmaz.
        self.assertEqual(u.with_floor(bare(), job(1, maxEducation="İlköğretim"))["result"]["positions"][0]["education"], [])
        self.assertEqual(u.with_floor(raw(job(1)), job(1))["result"]["positions"][0]["education"], ["ORTAOGRETIM"])
        r = bare()
        r["result"]["positions"][0]["other_conditions"].append("En fazla ortaokul mezunu olmak.")
        self.assertEqual(u.with_floor(r, job(1, maxEducation=None))["result"]["positions"][0]["education"], [])

    def test_other_ways_to_say_primary_school(self):
        def edu(sentences, **kw):
            r = raw(job(1))
            p = r["result"]["positions"][0]
            p["education"], p["any_department"], p["other_conditions"] = [], False, sentences
            return u.with_floor(r, job(1, **dict({"minEducation": None, "maxEducation": None, "specialTerms": ""}, **kw)))["result"]["positions"][0]["education"]
        every = ["ORTAOGRETIM", "ONLISANS", "LISANS"]
        for s in ("Asgari ilkokul mezunu olmak.", "İlköğretim ve üzeri mezun olmak.", "En az ilk öğretim mezunu olmak.", "En az okuryazar olmak.", "Öğrenim şartı aranmaz."):
            self.assertEqual(edu([s]), every, s)
        # Yalnızca e-Şube alanı: metin öğrenimden söz ediyorsa ona güvenilmez.
        self.assertEqual(edu(["Vardiyalı çalışmak."], minEducation="İlköğretim"), every)
        self.assertEqual(edu(["Gemi makineleri bölümü mezunu olmak."], minEducation="İlköğretim"), [])
        self.assertEqual(edu(["Lise mezunu olmak."]), [])

    def test_en_fazla_about_age_is_not_an_education_limit(self):
        # "En fazla 40 yaşında olmak" öğrenim sınırı sanılıyor, iki öğrenim düzeltmesi de atlanıyordu (2026-12-21).
        r = raw(job(1))
        r["result"]["positions"][0]["other_conditions"] = ["En fazla 40 yaşında olmak."]
        self.assertIn("daha üst öğrenim mezunları başvuramaz", u.with_limit(r, job(1))["result"]["positions"][0]["other_conditions"][0])
        r = raw(job(1))
        p = r["result"]["positions"][0]
        p["education"], p["other_conditions"] = [], ["En az ilkokul mezunu olmak.", "En fazla 40 yaşında olmak."]
        self.assertEqual(u.with_floor(r, job(1, maxEducation=None))["result"]["positions"][0]["education"], ["ORTAOGRETIM", "ONLISANS", "LISANS"])
        for s in ("En fazla lise mezunu olmak.", "EN FAZLA LİSE MEZUNU OLMAK", "En çok 2 yıllık yüksekokul mezunu olmak.", "En fazla ön lisans mezunu olmak."):
            r = raw(job(1))
            r["result"]["positions"][0]["other_conditions"] = [s]
            self.assertEqual(u.with_limit(r, job(1))["result"]["positions"][0]["other_conditions"], [s])


class Apply(unittest.TestCase):
    def run_once(self, jobs, store, reader, gate=lambda recs, today: {}, **kw):
        doc = {"v": 1, "jobs": jobs}
        got = u.apply(doc, kw.pop("prev", None), full=False, today=TODAY, reader=reader, gate=gate, store=Path(store), log=lambda *_: None, **kw)
        return doc, got

    def test_jobs_with_the_same_terms_share_one_reading(self):
        with tempfile.TemporaryDirectory() as t:
            r = Reads()
            doc, got = self.run_once([job(1), job(2, il="ANKARA"), job(3, il="AĞRI", detailLoaded=False)], t, r)
            self.assertEqual((r.n, got["okunan"]), (1, 1))
            a, b, c = doc["jobs"]
            self.assertEqual(a["reading"], b["reading"])
            self.assertIsNone(c["reading"])                       # sayfası okunmamış ilan okumasız kalır
            self.assertEqual(c["kod"][0]["iller"], ["Ağrı"])      # ama ikamet kodu yazılır
            self.assertEqual(list(doc["readings"]), [a["reading"]])
            p = doc["readings"][a["reading"]]["result"]["positions"]
            self.assertEqual(len(p), 1)
            self.assertIn("daha üst öğrenim", p[0]["other_conditions"][0])
            r2 = Reads()
            doc2, got2 = self.run_once([job(1)], t, r2)            # ikinci çalıştırma: saklanan okuma, yeni harcama yok
            self.assertEqual((r2.n, got2["okunan"], doc2["jobs"][0]["reading"]), (0, 0, a["reading"]))

    def test_a_run_reads_only_so_many(self):
        with tempfile.TemporaryDirectory() as t:
            r = Reads()
            jobs = [job(i, specialTerms=f"şart {i}") for i in range(u.MAX_READS + 5)]
            doc, got = self.run_once(jobs, t, r)
            self.assertEqual((r.n, got["okunan"], got["bekleyen"]), (u.MAX_READS, u.MAX_READS, 5))

    def test_what_the_gate_sees_becomes_a_check_code(self):
        with tempfile.TemporaryDirectory() as t:
            gate = lambda recs, today: {recs[0]["id"]: [{"tur": "belge", "sartlar": ["Kule vinç operatör belgesi olmak."]}]}  # noqa: E731
            doc, _ = self.run_once([job(1)], t, Reads(), gate=gate)
            kod = doc["readings"][doc["jobs"][0]["reading"]]["result"]["positions"][0]["kod"]
            self.assertIn({"tur": "kontrol", "metin": "Kule vinç operatör belgesi olmak."}, kod)

    def test_a_reading_with_two_rows_is_not_used(self):
        with tempfile.TemporaryDirectory() as t:
            def two(j):
                r = raw(j)
                r["result"]["positions"] *= 2
                return r
            doc, _ = self.run_once([job(1)], t, two)
            self.assertIsNone(doc["jobs"][0]["reading"])
            self.assertEqual(doc["readings"], {})

    def test_a_failed_read_stops_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            def bad(j):
                raise RuntimeError("ağ")
            doc, got = self.run_once([job(1)], t, bad)
            self.assertIsNone(doc["jobs"][0]["reading"])
            self.assertEqual(got["bekleyen"], 1)

    def test_the_kind_is_kept_between_full_reads(self):
        with tempfile.TemporaryDirectory() as t:
            doc, _ = self.run_once([job(1)], t, Reads(), prev={"jobs": [dict(job(1), kind="DISABLED")]})
            self.assertEqual(doc["jobs"][0]["kind"], "DISABLED")


class Kinds(unittest.TestCase):
    class Site:
        def __init__(self, by_kind):
            self.by_kind, self.asked = by_kind, []

        def search_kamu(self, extra=None):
            self.asked.append(extra[u.KIND_FIELD])
            return self.by_kind.get(extra[u.KIND_FIELD])

        def next_page(self, shown, target):
            raise AssertionError("tek sayfa")

    def kinds(self, by_kind, complete=True, left=lambda: 1e9):
        real = oku.kamu_pages
        oku.kamu_pages = lambda first, nxt, time_left: {"jobs": [{"id": i} for i in first or []], "complete": complete}
        try:
            site = self.Site(by_kind)
            return u.kinds(site, left, ["1", "2", "3", "4"]), site.asked
        finally:
            oku.kamu_pages = real

    def test_three_small_searches_and_the_rest_is_general(self):
        got, asked = self.kinds({"10": ["2"], "13": ["3"]})
        self.assertEqual(asked, ["10", "13", "15"])               # genel araması yapılmaz
        self.assertEqual(got, {"1": "GENERAL", "2": "DISABLED", "3": "EX_CONVICT", "4": "GENERAL"})

    def test_an_unfinished_search_leaves_the_rest_unknown(self):
        self.assertEqual(self.kinds({"10": ["2"]}, complete=False)[0], {"2": "DISABLED"})
        self.assertEqual(self.kinds({"10": ["2"]}, left=lambda: 5)[0], {})

    def test_a_job_under_two_kinds_stays_unknown(self):
        self.assertEqual(self.kinds({"10": ["2"], "13": ["2"]})[0], {"1": "GENERAL", "3": "GENERAL", "4": "GENERAL"})


class KindsWhen(unittest.TestCase):
    def test_missing_kinds_are_read_on_a_light_run_too_and_known_ones_are_kept(self):
        real = u.kinds
        calls = []
        u.kinds = lambda site, left, ids: calls.append(ids) or {"1": "DISABLED"}
        try:
            with tempfile.TemporaryDirectory() as t:
                doc = {"v": 1, "jobs": [job(1), job(2)]}
                prev = {"jobs": [dict(job(1)), dict(job(2), kind="GENERAL")]}
                u.apply(doc, prev, full=False, site=object(), today=TODAY, reader=Reads(), gate=lambda r, d: {}, store=Path(t), log=lambda *_: None)
                self.assertEqual(len(calls), 1)
                self.assertEqual([j["kind"] for j in doc["jobs"]], ["DISABLED", "GENERAL"])   # bulunmayan, eldeki türüyle kalır
                u.apply(doc, {"jobs": [dict(j) for j in doc["jobs"]]}, full=False, site=object(), today=TODAY, reader=Reads(),
                        gate=lambda r, d: {}, store=Path(t), log=lambda *_: None)
                self.assertEqual(len(calls), 1)                                                # hepsi biliniyor: arama yok
        finally:
            u.kinds = real


class Kpss(unittest.TestCase):
    def test_the_score_type_follows_the_level_when_the_list_gives_none(self):
        j = job(1, method="KPSS")
        r = raw(j)
        self.assertEqual(u.with_kpss(r, j)["result"]["positions"][0]["kpss_types"], ["P94"])
        self.assertEqual(r["result"]["positions"][0]["kpss_types"], [])                       # saklanan okuma değişmez
        r["result"]["positions"][0]["education"] = ["ONLISANS", "LISANS"]
        self.assertEqual(u.with_kpss(r, j)["result"]["positions"][0]["kpss_types"], ["P93", "P3"])
        r["result"]["positions"][0]["education"] = []
        self.assertEqual(u.with_kpss(r, j)["result"]["positions"][0]["kpss_types"], [])       # düzey bilinmiyor: dokunulmaz
        self.assertEqual(u.with_kpss(raw(j), job(1))["result"]["positions"][0]["kpss_types"], [])  # kura ilanı
        with tempfile.TemporaryDirectory() as t:
            doc = {"v": 1, "jobs": [j]}
            u.apply(doc, None, full=False, today=TODAY, reader=Reads(), gate=lambda r, d: {}, store=Path(t), log=lambda *_: None)
            self.assertEqual(doc["readings"][j["reading"]]["result"]["positions"][0]["kpss_types"], ["P94"])


B3_TERMS = ("1- Ortaöğretim (lise) mezunu olmak. 2- Ön lisans ve lisans mezunları başvuramaz. "
            "3- Bilgisayar işletmenliği sertifikasına sahip olmak.")
B3_NOTES = ("Belgede çelişki var: öğrenim aralığı önlisans-lisans ve bölüm önlisans (Büro Yönetimi ve Yönetici Asistanlığı) olarak "
            "verilmiş, ancak özel şartlar ortaöğretim mezunu olmayı ister ve önlisans ile lisans mezunlarının başvuramayacağını söyler. "
            "Belgedeki gibi aktarıldı; adayın ilan metnini kontrol etmesi gerekir. İşveren, il, ilçe ve başvuru tarihleri belgede yoktur.")


def b3_job(**kw):
    """Sahte ilan denemesi 3. tur, 00009990008 (B3): e-Şube önlisans-lisans, özel şartlar yalnızca lise."""
    j = job("00009990008", il="KONYA", occupation="Büro Memuru", minEducation="Önlisans", maxEducation="Lisans", method="KPSS",
            scoreType="P94", specialTerms=B3_TERMS, programs=[{"level": "Önlisans", "name": "BÜRO YÖNETİMİ VE YÖNETİCİ ASİSTANLIĞI"}])
    j.update(kw)
    return j


def b3_raw(j):
    r = raw(j)
    p = r["result"]["positions"][0]
    p.update(education=["ONLISANS", "LISANS"], kpss_types=["P94"], departments=["Büro Yönetimi ve Yönetici Asistanlığı"],
             any_department=False, age_years=None, age_rule=None,
             other_conditions=["Ortaöğretim (lise) mezunu olmak.", "Ön lisans ve lisans mezunları başvuramaz.",
                               "Belge: Bilgisayar işletmenliği sertifikası"])
    r["result"]["notes"] = B3_NOTES
    return r


def checks(doc, j):
    rec = doc["readings"][j["reading"]]
    return [e for e in rec["result"]["positions"][0].get("kod") or [] if e.get("tur") == "kontrol"]


class SelfContradicting(unittest.TestCase):
    """2026-12-20, sahte ilan B3: kendi içinde çelişkili ilanda kimse Tam Uygun olmaz (satıra "kontrol" kodu)."""

    def run_once(self, jobs, store, reader):
        doc = {"v": 1, "jobs": jobs}
        u.apply(doc, None, full=False, today=TODAY, reader=reader, gate=lambda r, d: {}, store=Path(store), log=lambda *_: None)
        return doc

    def test_the_fake_job_gets_a_check_code(self):
        with tempfile.TemporaryDirectory() as t:
            j = b3_job()
            doc = self.run_once([j], t, b3_raw)
            got = checks(doc, j)
            self.assertEqual(len(got), 1)
            self.assertEqual(set(got[0]), {"tur", "metin"})                       # kapının kontrol koduyla aynı biçim
            self.assertIn("“Ön lisans ve lisans mezunları başvuramaz.”", got[0]["metin"])
            self.assertIn("ön lisans–lisans", got[0]["metin"])
            self.assertLessEqual(len(got[0]["metin"]), 300)
            kinds = [e["tur"] for e in doc["readings"][j["reading"]]["result"]["positions"][0]["kod"]]
            self.assertEqual(kinds.count("kontrol"), 1)                           # ust_ogrenim_yok / belge kodları yerinde
            # Saklanan okuma değişmez (yalnızca yayımlanan kopyaya eklenir); ikinci çalıştırma okumadan, aynı tek kodu yazar.
            stored = json.loads((Path(t) / f"{j['reading']}.json").read_text(encoding="utf-8"))
            self.assertFalse(any(e.get("tur") == "kontrol" for e in stored["result"]["positions"][0].get("kod") or []))
            again = b3_job()
            doc2 = self.run_once([again], t, Reads())
            self.assertEqual(again["reading"], j["reading"])
            self.assertEqual(checks(doc2, again), got)

    def test_the_key_and_the_text_do_not_change(self):
        self.assertEqual(u.document(b3_job()), u.document(b3_job(kind="GENERAL")))  # okuma metni ilanın kendi alanlarıdır
        r = b3_raw(b3_job())
        before = json.dumps(r, sort_keys=True)
        u.with_check(r, b3_job())
        self.assertEqual(json.dumps(r, sort_keys=True), before)

    def test_switched_off_nothing_is_added(self):
        was, u.CELISKI = u.CELISKI, False
        try:
            r = b3_raw(b3_job())
            self.assertIs(u.with_check(r, b3_job()), r)
        finally:
            u.CELISKI = was

    def test_a_ban_that_agrees_with_e_sube_adds_nothing(self):
        for lo, hi, terms in (("İlköğretim", "Ortaöğretim (Lise ve Dengi)", "1) 18 yaşını tamamlamış olmak. 2) Lisans mezunları başvuramaz."),
                              ("İlköğretim", "Ortaöğretim (Lise ve Dengi)", "Ön lisans ve lisans mezunları başvuru yapamaz."),
                              ("Ortaöğretim (Lise ve Dengi)", "Ortaöğretim (Lise ve Dengi)", "Üniversite mezunları başvuramaz."),
                              ("Ortaöğretim (Lise ve Dengi)", "Önlisans", "Lisans ve üzeri mezunlar başvuramaz."),
                              ("Önlisans", "Lisans", "En fazla lisans mezunu olmak; daha üst öğrenim mezunları başvuramaz."),
                              ("Önlisans", "Lisans", "Lisans mezunu olmayanlar başvuramaz. Ön lisans mezunları dışındakiler başvuramaz."),
                              ("Lisans", "Lisans", "Ön lisans mezunları başvuramaz.")):
            j = job(1, minEducation=lo, maxEducation=hi, specialTerms=terms)
            self.assertIsNone(u.clash(raw(j), j), terms)
        j = job(1, minEducation=None, maxEducation=None, specialTerms="Lisans mezunları başvuramaz.")
        self.assertIsNone(u.clash(raw(j), j))                                    # e-Şube düzey vermiyor: karşılaştırılacak bir şey yok

    def test_a_ban_against_e_sube_is_caught_in_its_usual_forms(self):
        for lo, hi, programs, terms in (
                ("İlköğretim", "Ortaöğretim (Lise ve Dengi)", None, "Lise ve üzeri öğrenim mezunları başvuramaz."),
                ("Ortaöğretim (Lise ve Dengi)", "Lisans", None, "Lise mezunu olmak, üniversite mezunları başvuru yapamaz."),
                (None, None, [{"level": "Lisans", "name": "İŞLETME"}], "1) Lisans mezunları bu ilana başvuramaz."),
                ("Önlisans", None, None, "Ön lisans (MYO) mezunlarının başvuruları kabul edilmeyecektir."),
                ("Ortaöğretim (Lise ve Dengi)", "Lisans", None, "Lisans mezunu olmamak.")):
            j = job(1, minEducation=lo, maxEducation=hi, programs=programs, specialTerms=terms)
            self.assertIsNotNone(u.clash(raw(j), j), terms)

    def test_the_readers_note_counts_only_when_it_says_the_page_contradicts_itself(self):
        j = job(1, minEducation=None, maxEducation=None)
        def note(text):
            r = raw(j)
            r["result"]["notes"] = text
            return u.clash(r, j)
        self.assertEqual(note(B3_NOTES), u.CHECK_NOTE)
        self.assertEqual(note("Öğrenim düzeyi e-Şube alanı ile ilan metninde tutarsız; metindeki yazıldı."), u.CHECK_NOTE)
        self.assertEqual(note("Bölüm listesi e-Şube alanıyla uyuşmuyor."), u.CHECK_NOTE)
        for quiet in ("Belgede çelişki yok; öğrenim lisans olarak verilmiştir.",
                      "Öğrenim şartında herhangi bir çelişki bulunmamaktadır.",
                      "Öğrenim aralığı ile özel şartlar arasında bir çelişkiye rastlanmadı.",
                      "e-Şube alanı ile ilan metni çelişmiyor, öğrenim lisans.",
                      "Bölüm listesi e-Şube alanıyla uyuşmaktadır.",
                      "İlköğretim düzeyi öğrenim şemasıyla uyuşmuyor, alan boş bırakıldı.",  # okuyucunun kendi şeması
                      "İşveren adı ile il çelişkili görünüyor.",                    # şart değil
                      "Seçim yöntemi KPSS puan sıralaması olarak belirtilmiş ancak KPSS puan türü, yılı ve asgari puan verilmemiştir.",
                      "İlan metnindeki öğrenim bölümleri e-Şube alanındaki listeden biraz daha geniştir.", "", None):
            self.assertIsNone(note(quiet), quiet)

    def test_banned_levels(self):
        for text, levels in (("Ön lisans ve lisans mezunları başvuramaz.", {2, 3}),
                             ("Ön lisans, lisans ve yüksek lisans mezunları bu ilana başvuramaz.", {2, 3, 4}),
                             ("Ortaöğretim mezunu olup, ön lisans ve üzeri mezunlar başvuru yapamaz.", {2, 3, 4, 5}),
                             ("Yükseköğretim kurumlarından mezun olanlar başvuramaz.", {2, 3, 4, 5}),
                             ("Lise mezunları için P94, lisans mezunları başvuramaz.", {3}),
                             ("Yükseköğretim kurumlarından mezun olmamak.", {2, 3, 4, 5}),
                             ("Herhangi bir önlisans veya lisans programında kayıtlı öğrenci ve yükseköğretim mezunu olmamak.", {2, 3, 4, 5}),
                             ("Açıköğretim lisesinde kayıtlı öğrenci ve lisans mezunu olmamak.", {3}),
                             ("Lisans programında kayıtlı öğrenci olmamak.", set()),
                             ("Ortaöğretim (lise) mezunu olmak.", set()),
                             ("Lisans mezunu olmayanlar başvuramaz.", set()),
                             ("Lisans mezunları dışındakiler başvuramaz.", set()),
                             ("En fazla lise mezunu olmak; daha üst öğrenim mezunları başvuramaz.", set()),
                             ("Meslek liselerinin ilgili bölümlerinden mezun olanlarda başvuru yapabilecektir.", set()),
                             ("Elden teslim etmeyen adaylar kuraya dahil olamayacaklardır.", set())):
            self.assertEqual(u.barred_levels(text), levels, text)


class Off(unittest.TestCase):
    def test_switched_off_the_list_is_written_as_before(self):
        j = job(1, kind="GENERAL", reading="abc", kodlu=["ikamet"], kod=[{"tur": "ikamet"}])
        doc = {"v": 1, "jobs": [j], "readings": {"abc": {}}}
        u.strip(doc)
        self.assertNotIn("readings", doc)
        self.assertEqual(set(oku.out_job(j)) & set(u.EXTRA), set())
        self.assertEqual(json.loads(oku.dumps_list(doc))["jobs"][0].get("kind"), None)


if __name__ == "__main__":
    unittest.main()
