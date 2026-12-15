"""Okuma denetimi (denetim.py): kurallar, "bir kez denetle" ve harcama korumaları. Claude'a ve portala gitmez; motor,
indirme ve Claude sahteleriyle çalışır (son sınıf gerçek denetim.jar'ı varsa onu da dener):
~/.kadrokpss/venv/bin/python -m unittest yapay_zeka/test_denetim.py"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import denetim  # noqa: E402
import okuyucu  # noqa: E402

TODAY = dt.date(2026, 12, 1)


def post(title="MEMUR", count=5, **kw) -> dict:
    p = {"code": None, "title": title, "place": None, "count": count, "places": [], "education": ["LISANS"], "kpss_types": ["P3"],
         "department_kpss": [], "min_score": 70, "departments": [], "any_department": True, "gender": None, "age_years": None,
         "age_rule": None, "license_classes": [], "other_conditions": []}
    p.update(kw)
    return p


def reading(lid="a1", posts=None, read_at="2026-12-01T08:00:00Z", rng="14 Aralık - 18 Aralık", **kw) -> dict:
    posts = [post()] if posts is None else posts
    result = {"declared_total": sum(p["count"] or 0 for p in posts), "academic": False, "kpss_year": 2026, "apply_start": None, "apply_end": None,
              "positions": posts, "general_conditions": [], "notes": ""}
    result.update(kw.pop("result", {}))
    rec = {"schema": 2, "id": lid, "institution": "BİR KURUM", "title": "5 MEMUR ALACAK", "range": rng, "read_at": read_at,
           "model": "claude-sonnet-5-5", "result": result, "reading": 3}
    rec.update(kw)
    return rec


# HSK 8 memur, elle düzeltilmeden önceki haliyle (2026-11-29 okuması): sertifika yolu yalnızca cümlede.
HSK_SENTENCE = ("Yukarıdaki bölümlerden mezun olmayanlar için en az lise ve dengi okul mezunu olup, başvuru tarihinde Milli Eğitim Bakanlığınca onaylı "
                "ya da kamu kurum ve kuruluşlarınca düzenlenen kurslar sonucu verilen daktilo veya bilgisayar sertifikasına sahip olmak.")
VHKI = "VERİ HAZIRLAMA VE KONTROL İŞLETMENİ"


def hsk_before() -> dict:
    return reading("hsk", [
        post("İSTATİSTİKÇİ", 1, any_department=False, departments=["Fakültelerin ilgili bölümü"]),
        post(VHKI, 7, education=["ORTAOGRETIM", "ONLISANS", "LISANS"], kpss_types=["P3", "P93", "P94"], any_department=False,
             departments=["Adalet yüksekokulu", "Adalet meslek lisesi"],
             other_conditions=[HSK_SENTENCE, "Belge: Daktilo veya bilgisayar sertifikası (bölüm şartını taşımayanlar için)"]),
    ])


def hsk_after() -> dict:
    rec = hsk_before()
    rec["result"]["positions"][1]["other_conditions"] = []
    rec["result"]["positions"].append(post(VHKI + ", SERTİFİKA İLE", None, education=["ORTAOGRETIM", "ONLISANS", "LISANS"], kpss_types=["P3", "P93", "P94"],
                                           other_conditions=["Belge: Daktilo veya bilgisayar sertifikası"]))
    return rec


def codes(rec, level=denetim.ERROR):
    return [f["code"] for f in denetim.rule_flags(rec) if f["level"] == level]


class Rules(unittest.TestCase):
    def test_hsk_before_the_fix_is_flagged_and_after_it_passes(self):
        self.assertEqual(["yol"], codes(hsk_before()))
        self.assertEqual([], codes(hsk_after()))
        # "ilgili bölüm" yalnızca uyarıdır.
        self.assertEqual(["belirsiz"], codes(hsk_after(), denetim.WARNING))

    def test_other_route_wordings(self):
        for s in ("Bölüm şartını taşımayanlar için bilgisayar işletmenliği sertifikası.",
                  "İlgili bölümlerden mezun olmak veya en az lise mezunu olup bilgisayar sertifikasına sahip olmak."):
            self.assertEqual(["yol"], codes(reading(posts=[post(other_conditions=[s])])), s)
        # Denklik ikinci yol değildir; sıradan şartlar da değildir.
        for s in ("Listedeki bölümlerden mezun olmayanlar için YÖK'ten alınmış eşdeğerlik belgesi.", "Belge: Bilgisayar işletmenliği sertifikası",
                  "B sınıfı veya en az 3 yıllık sürücü belgesine sahip olmak."):
            self.assertEqual([], codes(reading(posts=[post(other_conditions=[s])])), s)

    def test_declared_total(self):
        self.assertEqual(["toplam"], codes(reading(posts=[post(count=3)], result={"declared_total": 5})))
        # Yerlere dağılmış sayılar ve kontenjanı paylaşan (sayısız) ikiz satır toplamı bozmaz.
        shared = [post(count=None, places=[{"place": "ANKARA", "count": 2}, {"place": "İZMİR", "count": 3}]), post("MEMUR, SERTİFİKA İLE", None)]
        self.assertEqual([], codes(reading(posts=shared, result={"declared_total": 5})))
        self.assertEqual([], codes(reading(result={"declared_total": None})))

    def test_several_kpss_years_only_in_the_notes(self):
        note = {"kpss_year": 2025, "notes": "KPSS 2025 veya 2026 yılı kabul ediliyor; şemada tek yıl alanı olduğu için 2025 yazıldı."}
        self.assertEqual(["yil"], codes(reading(result=note)))
        # Şartlarda iki yılı yazan cümle varsa uygulama ikisini de kabul eder: işaret yok.
        ok = dict(note, general_conditions=["2025 veya 2026 yılı KPSS'den en az 70 puan almış olmak."])
        self.assertEqual([], codes(reading(result=ok)))
        self.assertEqual([], codes(reading(result={"kpss_year": 2026, "notes": "2026 KPSS sonuçları 01.01.2026 tarihinden sonra açıklandı."})))

    def test_years_count_only_inside_one_kpss_sentence(self):
        # Bozköy Belediyesi zabıta memuru (8a9a3108, 2026-12-08): notlar iki yıl anıyor ama KPSS'yi anan parçada tek yıl var.
        note = ("Başvuru tarihleri belgede 2027 olarak yazılmıştır (18-20 Ocak 2027); KPSS yılı 2026 olarak belirtilmiştir. "
                "Tek kadro vardır.")
        self.assertEqual(set(), denetim.kpss_years([note]))
        self.assertEqual([], codes(reading(result={"kpss_year": 2026, "notes": note})))
        for s in ("2027 başvuru; 2026 KPSS", "Başvurular 2027'de alınır.\nKPSS 2026 puanı geçerlidir.", "İlan 2027 yılında. KPSS 2026."):
            self.assertEqual(set(), denetim.kpss_years([s]), s)
        # Birlikte kabul edilen yıllar yine ikisi de sayılır; tarih içindeki noktalar cümleyi bölmez.
        self.assertEqual({2025, 2026}, denetim.kpss_years(["2025 veya 2026 KPSS"]))
        self.assertEqual({2025, 2026}, denetim.kpss_years(["Adaylar 2025 veya 2026 KPSS (B) grubu sınavından 01.01.2026 itibarıyla en az 70 puan almış olmalıdır."]))
        self.assertEqual(["yil"], codes(reading(result={"kpss_year": 2025, "notes": "Başvuru 2027'de. 2025 veya 2026 KPSS sonuçları kabul edilir."})))

    def test_end_day(self):
        self.assertEqual(dt.date(2026, 12, 18), denetim.end_day(reading()))
        self.assertEqual(dt.date(2027, 1, 8), denetim.end_day(reading(rng="28 Aralık - 8 Ocak", read_at="2026-12-20T08:00:00Z")))
        self.assertEqual(dt.date(2026, 11, 22), denetim.end_day(reading(rng="9 Kasım - 22 Kasım", read_at="2026-11-21T08:00:00Z")))
        self.assertEqual(dt.date(2026, 12, 9), denetim.end_day(reading(rng="", result={"apply_end": "2026-12-09"})))
        self.assertTrue(denetim.ended(reading(rng="9 Kasım - 22 Kasım", read_at="2026-11-21T08:00:00Z"), TODAY, None))
        self.assertFalse(denetim.ended(reading(), TODAY, None))
        self.assertTrue(denetim.ended(reading(), TODAY, {"baska"}))

    def test_open_while_the_portal_or_the_document_says_so(self):
        # 2026-12-15 (Neon 28). Kaymakam adayı (879efe17): portal 1-7 Aralık, belge "nihai başvuru 16-21 Aralık".
        kaymakam = reading("879efe17925781ea428a", rng="1 Aralık - 7 Aralık", read_at="2026-11-27T16:35:22Z",
                           result={"apply_start": "2026-12-01", "apply_end": "2026-12-21"})
        self.assertEqual(dt.date(2026, 12, 21), denetim.end_day(kaymakam))
        self.assertFalse(denetim.ended(kaymakam, dt.date(2026, 12, 15), set()))  # portaldan kalktı ama başvuru sürüyor
        self.assertTrue(denetim.ended(kaymakam, dt.date(2026, 12, 22), set()))
        # Gelir uzman yardımcısı (f4206706): portal 13-20 Ocak, nihai başvuru 3 Şubat 2027.
        gib = reading(rng="13 Ocak - 20 Ocak", read_at="2026-11-30T08:02:56Z", result={"apply_end": "2027-02-03"})
        self.assertEqual(dt.date(2027, 2, 3), denetim.end_day(gib))
        # MSB sözleşmeli er (c3496c4a): belge 28 Aralık, portal 29 Aralık: portal daha geç, o sayılır.
        msb = reading(rng="9 Aralık - 29 Aralık", read_at="2026-12-10T06:32:26Z", result={"apply_end": "2026-12-28"})
        self.assertEqual(dt.date(2026, 12, 29), denetim.end_day(msb))
        self.assertFalse(denetim.ended(msb, dt.date(2026, 12, 29), {"a1"}))

    def test_a_last_day_later_than_the_portal_needs_an_extension(self):
        # 2026-12-15: iki aşamalı başvuru. Kaymakam adayı (879efe17) ve Gelir uzman yardımcısı (f4206706) nihai başvurunun
        # bitişini yazmıştı: telefon ilanı iki hafta fazla açık gösteriyordu.
        kaymakam = reading(rng="1 Aralık - 7 Aralık", read_at="2026-11-27T16:35:22Z", result={
            "apply_start": "2026-12-01", "apply_end": "2026-12-21",
            "notes": "Ön başvuru 1-7 Aralık 2026, nihai başvuru 16-21 Aralık 2026 (geç başvuru günü 29 Aralık 2026); apply_end nihai başvuru bitişidir."})
        self.assertEqual(["tarih"], codes(kaymakam))
        self.assertIn("Son başvuru portaldan geç", denetim.rule_flags(kaymakam)[0]["text"])
        gib = reading(rng="13 Ocak - 20 Ocak", read_at="2026-11-30T08:02:56Z", result={
            "apply_end": "2027-02-03", "notes": "Başvuru tarihleri: ön başvuru 13-20 Ocak 2027, nihai başvuru 29 Ocak-3 Şubat 2027, geç başvuru günü 8 Şubat 2027; apply_end nihai başvuru bitişi olarak alındı."})
        self.assertEqual(["tarih"], codes(gib))
        # İki güne kadar fark ve notlardaki süre uzatımı temiz; "uzatılmayacaktır" uzatım değildir.
        self.assertEqual([], codes(reading(rng="13 Ocak - 20 Ocak", read_at="2026-11-30T08:02:56Z", result={"apply_end": "2027-01-22"})))
        uzatim = {"apply_end": "2026-12-18", "notes": "Başvuru süresi 18 Aralık 2026 saat 16.00'ya kadar uzatılmıştır (önceki bitiş 11 Aralık 2026)."}
        self.assertEqual([], codes(reading(rng="7 Aralık - 11 Aralık", read_at="2026-12-14T12:18:05Z", result=uzatim)))
        degil = dict(uzatim, notes="Başvuru süresi uzatılmayacaktır.")
        self.assertEqual(["tarih"], codes(reading(rng="7 Aralık - 11 Aralık", read_at="2026-12-14T12:18:05Z", result=degil)))
        self.assertIn("first stage every candidate must complete", okuyucu.SYSTEM)

    def test_a_closing_hour_beside_the_last_day_needs_the_field(self):
        # İçişleri 1170 (237a1fa6) notu: saat yazılmış, alan boş → uyarı (düzeltme yok, masraf yok).
        note = "Başvuru 07-11 Aralık 2026 (11.12.2026 saat 16.00'da sona erer). Kadrolar Ek-1 tablolarından okundu."
        rec = reading(rng="7 Aralık - 11 Aralık", read_at="2026-12-01T10:31:13Z", result={"apply_end": "2026-12-11", "notes": note})
        self.assertEqual(["saat"], codes(rec, denetim.WARNING))
        self.assertEqual([], codes(rec))
        rec["result"]["apply_end_hour"] = "16:00"
        self.assertEqual([], codes(rec, denetim.WARNING))
        for sentence, end in (("Başvuru tarihleri saat bilgisiyle: 08/12/2026 09:00 - 22/12/2026 13:00.", "2026-12-22"),  # 0bba898e
                              ("Ön başvuru bitişi 28 Aralık 2026 (saat 23.59), sınav ücreti (250 TL) son ödeme 29 Aralık 2026.", "2026-12-28"),  # c3496c4a
                              ("Başvuru bitiş saati 17.00'dir.", "2026-12-26")):  # f0adecae
            self.assertEqual(["saat"], codes(reading(result={"apply_end": end, "notes": sentence}), denetim.WARNING), sentence)
        # Günün yanında olmayan saatler sayılmaz.
        for sentence in ("Başvuru saatleri: 09.00 - 13.00", "Haftada 40 saat çalışılır.", "Başvurular mesai saatleri içinde 18 Aralık 2026'ya kadar alınır.",
                         "En az 2000 saat uçuş tecrübesi.", "Sınav 05.01.2027 saat 10.00'da yapılacaktır."):
            self.assertEqual([], codes(reading(result={"apply_end": "2026-12-18", "notes": sentence}), denetim.WARNING), sentence)

    def test_licences_asked_together(self):
        # Munzur Üniversitesi (55984f9f) şoför: "E ve G" ikisi birden isteniyor, okuma ["E", "G"] (biri yeter) yazmış.
        munzur = post("DESTEK PERSONELİ (Şoför)", 1, license_classes=["E", "G"], other_conditions=["Belge: E ve G sınıfı sürücü belgeleri"])
        self.assertEqual(["ehliyet"], codes(reading(posts=[munzur])))
        self.assertEqual([], codes(reading(posts=[dict(munzur, license_classes=["E+G"])])))
        clean = (
            (["B", "E", "D"], "Belge: B veya E sınıfı sürücü belgesi veya Karayolları Trafik Yönetmeliğinde yapılan değişiklik ile 1 Ocak 2016"
                              " tarihi itibariyle yeni tip D sınıfı sürücü belgesi"),  # 0804d20b
            (["E", "D+C"], "Belge: Eski tip E sınıfı sürücü belgesi; ya da 01 Ocak 2016 itibarıyla yeni tip D ve C (birlikte) sınıfı sürücü belgesi"),  # 6557cf5f
            (["B", "C", "CE"], "C veya CE sınıfı sürücü belgesine sahip olmak (B sınıfı ehliyete de sahip olmak)."),  # 9e23e426
            (["G", "B"], "Sürücü belgesinde Beko Loder (Kazıcı-Yükleyici) operatörlüğüne uygun kodun bulunması."),  # 9e23e426
        )
        for classes, sentence in clean:
            self.assertEqual([], codes(reading(posts=[post(license_classes=classes, other_conditions=[sentence])])), sentence)
        self.assertEqual(["ehliyet"], codes(reading(posts=[post(license_classes=["D", "C"], other_conditions=["D ve C sınıfı sürücü belgelerine birlikte sahip olmak."])])))

    def test_a_narrow_trade_under_a_broad_heading_is_only_a_warning(self):
        # 0bba898e teknisyen (CNC freze tezgâhı) uretim + kaynak; c7f59cc8 "badana, boya ve duvar işleri" iki başlık doğru.
        def exp(jobs, text, codes_=()):
            return post("TEKNİSYEN", 1, experience={"min_days": 720, "jobs": jobs, "job_text": text, "sgk_codes": list(codes_), "sector": None,
                                                     "proof": "", "cutoff_ref": None, "cutoff": None, "instead": None})
        cnc = ("Freze Tezgâhı Ayarcı-Operatörü (Metal İşçiliği), CNC Freze Tezgâhı Operatörü, Bilgisayarlı Nümerik Kontrol (CNC) Teknisyeni veya"
               " Bilgisayarlı Makine (CNC Operatörü) işleri")
        self.assertEqual(["meslek"], codes(reading(posts=[exp(["kaynak", "uretim"], cnc)]), denetim.WARNING))
        self.assertEqual([], codes(reading(posts=[exp(["kaynak", "uretim"], cnc)])))  # hata değil: düzeltme çağrısı yok
        self.assertEqual([], codes(reading(posts=[exp(["diger"], cnc)]), denetim.WARNING))
        self.assertEqual([], codes(reading(posts=[exp(["uretim"], cnc, ["7223.06"])]), denetim.WARNING))
        self.assertEqual([], codes(reading(posts=[exp(["boya", "insaat"], "badana, boya ve duvar işleri")]), denetim.WARNING))
        self.assertIn("never a broad heading such as uretim or kaynak", okuyucu.SYSTEM)

    def test_reading_gaps_are_warnings(self):
        # Selçuk Üniversitesi hemşire (2b4327ea): lisans, bölüm yok ("ilgili bölümler"), any_department false.
        nurse = post("Hemşire", 1, departments=[], any_department=False,
                     other_conditions=["Yükseköğretim Kurumlarının Lisans düzeyinde eğitim veren ilgili bölümlerinden mezun olmak."])
        self.assertEqual(["bolum"], codes(reading(posts=[nurse]), denetim.WARNING))
        self.assertEqual([], codes(reading(posts=[nurse])))
        for ok in (dict(nurse, departments=["Hemşirelik"]), dict(nurse, any_department=True), dict(nurse, education=["ORTAOGRETIM", "ONLISANS"]),
                   dict(nurse, department_kpss=[{"department": "Hemşirelik", "kpss_types": ["P3"]}])):
            self.assertEqual([], codes(reading(posts=[ok]), denetim.WARNING))
        # Emniyet pilot (9645d152): öğrenim düzeyi yok.
        pilot = post("SÖZLEŞMELİ UÇAK PİLOTU (TAM ZAMANLI)", 1, education=[], kpss_types=[], any_department=False)
        self.assertEqual(["egitim"], codes(reading(posts=[pilot]), denetim.WARNING))
        # MSB sözleşmeli er (c3496c4a): belge 28 Aralık, portal 29 Aralık.
        msb = reading(rng="9 Aralık - 29 Aralık", read_at="2026-12-10T06:32:26Z", result={"apply_end": "2026-12-28"})
        self.assertEqual(["erken"], codes(msb, denetim.WARNING))
        self.assertEqual([], codes(msb))
        self.assertEqual([], codes(reading(rng="9 Aralık - 29 Aralık", read_at="2026-12-10T06:32:26Z", result={"apply_end": "2026-12-29"}), denetim.WARNING))

    def test_today_is_the_day_in_turkiye(self):
        # 31 Aralık 22:30 UTC Türkiye'de 1 Ocak 01:30: okuyucu ve denetim aynı günü ve ayı sayar.
        class Frozen(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                base = dt.datetime(2026, 12, 31, 22, 30, tzinfo=dt.timezone.utc)
                return base.astimezone(tz) if tz else base.replace(tzinfo=None)
        with mock.patch.object(okuyucu.dt, "datetime", Frozen):
            self.assertEqual(("2027-01-01", "2027-01"), (okuyucu.today(), okuyucu.month()))
            self.assertEqual(dt.date(2027, 1, 1), denetim.tr_today())
            self.assertEqual("2026-12-31T22:30:00Z", okuyucu.now_iso())  # kayıt zamanı UTC kalır


class Usage:
    def __init__(self, inp=100_000, out=20_000):
        self.input_tokens, self.output_tokens, self.cache_read_input_tokens, self.cache_creation_input_tokens = inp, out, 0, 0


def message(result, stop="end_turn"):
    return types.SimpleNamespace(usage=Usage(), stop_reason=stop, model="claude-sonnet-5-5",
                                 content=[types.SimpleNamespace(type="text", text=json.dumps(result, ensure_ascii=False))])


COST = (100_000 * 2.0 + 20_000 * 10.0) / 1e6  # doğrudan çağrı tam fiyat: 0,40 $


class APIStatusError(Exception):
    """anthropic.APIStatusError gibi: durum kodunu taşır (429, 500, 529 …)."""

    def __init__(self, status: int):
        super().__init__(f"Error code: {status}")
        self.status_code = status


class APIConnectionError(Exception):
    """anthropic.APIConnectionError gibi: yanıt hiç gelmedi."""


class Rig(unittest.TestCase):
    """Sahte motor: başlığında "BOZUK" geçen satırı olan okuma şüphelidir. Testleri Guards ve SelfRestore'dadır."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = (okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH)
        okuyucu.OUT = Path(self.dir.name) / "ai"
        okuyucu.RESULTS = okuyucu.OUT / "ilan"
        okuyucu.STATE = okuyucu.OUT / "durum.json"
        okuyucu.HEALTH = okuyucu.OUT / "saglik.json"
        okuyucu.RESULTS.mkdir(parents=True)
        okuyucu.save_state({"pending": [], "attempts": {}, "spent": {}, "listings": {}, "config": okuyucu.config_key()})
        self.calls, self.engine_runs, self.answer = [], [], None

    def tearDown(self):
        okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH = self.old
        self.dir.cleanup()

    def put(self, rec):
        (okuyucu.RESULTS / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")

    def get(self, lid):
        return json.loads((okuyucu.RESULTS / f"{lid}.json").read_text(encoding="utf-8"))

    def engine(self, files):
        self.engine_runs.append([Path(f).stem for f in files])
        out = {}
        for f in files:
            rec = json.loads(Path(f).read_text(encoding="utf-8"))
            bad = [p for p in rec["result"]["positions"] if "BOZUK" in p["title"]]
            out[Path(f).stem] = {"suspicious": bool(bad), "rows": [
                {"flagged": True, "title": p["title"], "tier": "Uygun Değil", "candidate": "Lisans", "blockers": [{"title": "KPSS", "summary": "tutmuyor"}], "warnings": []} for p in bad]}
        return out

    def call(self, client, params):
        self.calls.append(params)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def run_audit(self, **kw):
        return denetim.run(today=TODAY, engine=self.engine, fetch=lambda rec: (b"%PDF-1.4", []), client_factory=lambda: object(), call=self.call, **kw)

    def state(self):
        return denetim.load_audit_state()

    def report(self):
        return json.loads(denetim.report_path().read_text(encoding="utf-8"))["unresolved"] if denetim.report_path().exists() else []

    def bad(self, lid="b1", **kw):
        return reading(lid, [post("BOZUK MEMUR")], **kw)


class Guards(Rig):
    def test_a_clean_reading_is_audited_once_and_never_sent(self):
        self.put(reading())
        self.run_audit()
        self.run_audit()
        self.assertEqual([["a1"]], self.engine_runs)  # ikinci turda motor bile çalışmaz
        self.assertEqual([], self.calls)
        self.assertEqual("temiz", self.state()["audited"]["a1"]["sonuc"])
        self.assertFalse(denetim.report_path().exists())

    def test_an_accepted_correction_is_written_once_and_counted_twice(self):
        self.put(self.bad())
        self.answer = message(reading()["result"])
        s = self.run_audit()
        self.assertEqual((1, 1), (s["calls"], s["fixed"]))
        new = self.get("b1")
        self.assertTrue(new["denetlendi"])
        self.assertNotEqual("2026-12-01T08:00:00Z", new["read_at"])
        self.assertEqual(okuyucu.READING_VERSION, new["reading"])
        self.assertEqual("MEMUR", new["result"]["positions"][0]["title"])
        # Harcama iki sayaçta da: denetimin kendi sayacı ve okuyucunun aylık toplamı.
        m = okuyucu.month()
        self.assertAlmostEqual(COST, self.state()["spent"][m])
        self.assertAlmostEqual(COST, okuyucu.load_state()["spent"][m])
        # Telefonların indirdiği liste yeni read_at'i taşır.
        self.assertEqual(new["read_at"], json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"]["b1"])
        # İstek okuyucunun isteğidir (aynı model, talimat, şema) + işaretler.
        p = self.calls[0]
        self.assertEqual((okuyucu.MODEL, okuyucu.SYSTEM), (p["model"], p["system"][0]["text"]))
        self.assertIn("[motor]", p["messages"][0]["content"][-1]["text"])
        self.assertEqual([], self.report())
        # Düzeltilmiş okuma bir daha denetime de düzeltmeye de girmez.
        self.run_audit()
        self.run_audit()
        self.assertEqual(1, len(self.calls))
        self.assertEqual(2, len(self.engine_runs))  # ilk denetim + düzeltmenin kabul denetimi; sonraki turlarda motor da çalışmaz

    def test_a_correction_that_still_fails_keeps_the_old_reading_and_is_never_retried(self):
        self.put(self.bad())
        self.answer = message(self.bad()["result"])
        self.run_audit()
        self.assertEqual("2026-12-01T08:00:00Z", self.get("b1")["read_at"])
        self.assertNotIn("denetlendi", self.get("b1"))
        self.assertEqual(["b1"], [u["id"] for u in self.report()])
        self.assertIn("motor denetiminden geçmedi", self.report()[0]["why"])
        for _ in range(5):
            self.run_audit()
        self.assertEqual(1, len(self.calls))
        self.assertAlmostEqual(COST, self.state()["spent"][okuyucu.month()])  # reddedilen düzeltmenin parası da sayılır

    def test_a_worse_or_broken_answer_is_refused(self):
        for lid, answer in (("w1", message(dict(reading()["result"], positions=[]))), ("w2", message(reading()["result"], stop="max_tokens")),
                            ("w3", types.SimpleNamespace(usage=Usage(), stop_reason="end_turn", model="m", content=[types.SimpleNamespace(type="text", text="{bozuk")]))):
            self.put(reading(lid, [post("BOZUK A"), post("BOZUK B"), post("BOZUK C")]))
            self.answer = answer
            self.run_audit()
            self.assertNotIn("denetlendi", self.get(lid), lid)
        self.assertEqual({"w1", "w2", "w3"}, {u["id"] for u in self.report()})

    def test_an_api_error_uses_the_attempt_and_stops_the_run(self):
        for lid in ("e1", "e2"):
            self.put(self.bad(lid))
        self.answer = RuntimeError("bağlantı koptu sk-ant-" + "x" * 30)
        self.run_audit()
        self.assertEqual(1, len(self.calls))  # ikinci ilan için çağrı yapılmadı
        self.assertEqual("api_hatasi", self.state()["attempts"]["e1|2026-12-01T08:00:00Z"]["sonuc"])
        self.assertEqual({"e1", "e2"}, {u["id"] for u in self.report()})
        self.answer = message(reading()["result"])
        for _ in range(3):
            self.run_audit()
        self.assertEqual(1, len(self.calls))  # sonraki turlar da yeniden denemez

    def test_a_transient_error_gives_the_attempt_back_at_most_twice(self):
        # 2026-12-15 (Neon 23): 11 Aralık'taki kesintide 3f77ce94 (406 kadronun 170'i okunmuş) "api_hatasi" ile hakkını
        # yaktı ve bir daha hiç düzeltilmedi. Faturalanmayan hata (529) hakkı geri verir; okuma ve o çalıştırmada sırası
        # gelmeyen okumalar sonraki çalıştırmada yeniden denenir. Üçüncü geçici hata eskisi gibi hakkı kullanır.
        for lid in ("e1", "e2"):
            self.put(self.bad(lid))
        self.answer = APIStatusError(529)
        for n in (1, 2):
            self.run_audit()
            self.assertEqual(n, len(self.calls))
            s = self.state()
            self.assertEqual(({}, {}), (s["attempts"], s["by_id"]))
            self.assertEqual(n, s["gecici"]["e1|2026-12-01T08:00:00Z"]["sayi"])
            self.assertEqual(["ertelendi", "ertelendi"], [s["audited"][x]["sonuc"] for x in ("e1", "e2")])
            self.assertEqual([], self.report())  # ertelenen okuma e-posta göndermez
        self.run_audit()
        self.assertEqual(3, len(self.calls))
        s = self.state()
        self.assertEqual("api_hatasi", s["attempts"]["e1|2026-12-01T08:00:00Z"]["sonuc"])
        self.assertEqual({"e1": 1}, s["by_id"])
        self.assertEqual(["e1"], [u["id"] for u in self.report()])
        self.assertIn("3. kez geçici API hatası", self.report()[0]["why"])
        self.assertEqual("ertelendi", s["audited"]["e2"]["sonuc"])  # e2 hiç çağrılmadı: o da yanmaz
        self.answer = message(reading()["result"])
        self.run_audit()
        self.run_audit()
        self.assertEqual(4, len(self.calls))  # yalnızca e2; e1 bir daha denenmez
        self.assertEqual("duzeltildi", self.state()["audited"]["e2"]["sonuc"])
        self.assertTrue(self.get("e2")["denetlendi"])

    def test_no_call_before_the_reader_has_tried_its_new_settings(self):
        # Yeni sürüm kurulunca talimat ve şema değişir; okuyucu deneme isteğini ilk toplu işinden önce gönderir. O zamana
        # kadar düzeltme yapılmaz, okuma ertelenir (hak yanmaz, e-posta yok).
        reader = okuyucu.load_state()
        reader["config"] = "000000000000"  # önceki sürümün ayarı
        okuyucu.save_state(reader)
        self.put(self.bad())
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertEqual("ertelendi", self.state()["audited"]["b1"]["sonuc"])
        self.assertEqual([], self.report())
        reader["config"] = okuyucu.config_key()
        okuyucu.save_state(reader)
        self.run_audit()
        self.assertEqual(1, len(self.calls))
        self.assertEqual("duzeltildi", self.state()["audited"]["b1"]["sonuc"])

    def test_which_errors_are_unbilled(self):
        for e in (APIStatusError(529), APIStatusError(500), APIStatusError(503), APIStatusError(429), APIConnectionError("bağlantı kurulamadı"),
                  TimeoutError("zaman aşımı")):
            self.assertTrue(denetim.unbilled(e), e)
        late = APIStatusError(529)
        late.akis_basladi = True  # yanıt akarken kesildi: faturalanmış olabilir
        for e in (APIStatusError(400), APIStatusError(401), RuntimeError("bağlantı koptu"), ValueError("x"), late):
            self.assertFalse(denetim.unbilled(e), e)

    def test_an_error_after_the_answer_started_counts_as_today(self):
        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                raise APIConnectionError("yanıt yarıda kesildi")

        client = types.SimpleNamespace(messages=types.SimpleNamespace(stream=lambda **p: Stream()))
        with self.assertRaises(APIConnectionError) as c:
            denetim.call_claude(client, {})
        self.assertFalse(denetim.unbilled(c.exception))
        self.put(self.bad())
        self.answer = c.exception
        self.run_audit()
        self.assertEqual("api_hatasi", self.state()["attempts"]["b1|2026-12-01T08:00:00Z"]["sonuc"])
        self.assertEqual({"b1": 1}, self.state()["by_id"])

    def test_a_bad_request_counts_as_today(self):
        self.put(self.bad())
        self.answer = APIStatusError(400)
        self.run_audit()
        self.run_audit()
        self.assertEqual(1, len(self.calls))
        self.assertEqual("api_hatasi", self.state()["attempts"]["b1|2026-12-01T08:00:00Z"]["sonuc"])
        self.assertEqual(["b1"], [u["id"] for u in self.report()])

    def test_at_most_three_calls_per_run_and_the_rest_are_not_retried(self):
        for i in range(5):
            self.put(self.bad(f"m{i}"))
        self.answer = message(self.bad()["result"])
        self.run_audit()
        self.assertEqual(denetim.MAX_CORRECTIONS_PER_RUN, len(self.calls))
        self.assertEqual(5, len(self.report()))
        self.assertIn("en çok 3", [u for u in self.report() if u["id"] == "m4"][0]["why"])
        self.run_audit()
        self.assertEqual(3, len(self.calls))

    def test_the_audits_own_monthly_cap(self):
        s = self.state()
        s["spent"][okuyucu.month()] = denetim.AUDIT_MONTHLY_LIMIT_USD - denetim.RESERVE_USD + 0.01
        denetim.save_audit_state(s)
        self.put(self.bad())
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertIn("aylık sınırı", self.report()[0]["why"])

    def test_the_readers_monthly_limit_stops_corrections(self):
        st = okuyucu.load_state()
        st["spent"][okuyucu.month()] = okuyucu.MONTHLY_LIMIT_USD
        okuyucu.save_state(st)
        self.put(self.bad())
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertIn("okuyucunun aylık sınırı", self.report()[0]["why"])

    def test_a_protected_reading_is_flagged_only(self):
        self.put(self.bad(korunsun=True))
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertIn("korunan", self.report()[0]["why"])
        # Elle bakılıp onaylanınca (yeni read_at + denetim_tamam) listeden düşer.
        self.put(self.bad(korunsun=True, denetim_tamam=True, read_at="2026-12-02T08:00:00Z"))
        self.run_audit()
        self.assertEqual([], self.report())

    def test_a_corrected_reading_is_never_corrected_again_even_if_flagged(self):
        self.put(self.bad(denetlendi=True))
        self.answer = message(reading()["result"])
        self.run_audit()
        self.assertEqual([], self.calls)
        self.assertEqual(1, len(self.report()))

    def test_a_listing_is_corrected_at_most_twice_in_its_life(self):
        self.answer = message(self.bad()["result"])
        for day in (1, 2, 3, 4):  # okuyucu ilanı her gün yeniden okumuş olsun
            self.put(self.bad(read_at=f"2026-12-0{day}T08:00:00Z"))
            self.run_audit()
        self.assertEqual(denetim.MAX_CORRECTIONS_PER_ID, len(self.calls))

    def test_no_key_no_call(self):
        self.put(self.bad())
        denetim.run(today=TODAY, engine=self.engine, fetch=lambda rec: (b"%PDF", []), client_factory=lambda: None, call=self.call)
        self.assertEqual([], self.calls)
        self.assertIn("anahtarı yok", self.report()[0]["why"])

    def test_an_ended_listing_is_not_audited_and_leaves_the_list(self):
        self.put(self.bad("eski", rng="9 Kasım - 22 Kasım", read_at="2026-11-21T08:00:00Z"))
        self.put(self.bad("acik"))
        self.answer = message(self.bad()["result"])
        self.run_audit()
        self.assertEqual(["acik"], [u["id"] for u in self.report()])
        self.assertEqual("kapali", self.state()["audited"]["eski"]["sonuc"])
        # Başvurusu bitince listeden düşer.
        denetim.run(today=dt.date(2026, 12, 19), engine=self.engine, client_factory=lambda: None, call=self.call)
        self.assertEqual([], self.report())

    def test_a_later_good_reading_leaves_the_list(self):
        self.put(self.bad(korunsun=True))
        self.run_audit()
        self.assertEqual(1, len(self.report()))
        self.put(reading("b1", read_at="2026-12-02T09:00:00Z"))
        self.run_audit()
        self.assertEqual([], self.report())

    def test_the_report_is_not_rewritten_when_nothing_changes(self):
        self.put(self.bad(korunsun=True))
        self.run_audit()
        first = denetim.report_path().read_text(encoding="utf-8")
        state = denetim.state_path().read_text(encoding="utf-8")
        self.run_audit()
        self.assertEqual(first, denetim.report_path().read_text(encoding="utf-8"))
        self.assertEqual(state, denetim.state_path().read_text(encoding="utf-8"))

    def test_dry_run_writes_nothing_and_calls_nobody(self):
        for i in range(5):
            self.put(self.bad(f"k{i}"))
        s = denetim.run(dry=True, today=TODAY, engine=self.engine, client_factory=lambda: self.fail("anahtar okunmamalı"), call=self.call)
        self.assertEqual(3, len(s["would_fix"]))  # çalıştırma sınırı kuru çalıştırmada da görünür
        self.assertEqual([], self.calls)
        self.assertFalse(denetim.state_path().exists())
        self.assertFalse(denetim.report_path().exists())

    def test_without_the_engine_nothing_is_marked_audited(self):
        self.put(self.bad())
        denetim.run(today=TODAY, engine=lambda files: None, client_factory=lambda: self.fail("çağrı olmamalı"), call=self.call)
        self.assertEqual({}, self.state()["audited"])
        self.assertEqual([], self.calls)

    def test_a_broken_audit_state_stops_the_audit_until_it_is_restored(self):
        # 2026-12-15 (Neon 21): ai/denetim_durum.json yarım yazılmışsa boş bir durumla devam edilmez (her okumanın düzeltme
        # hakkı ve aylık harcama sıfırlanırdı): dosya kenara alınır, ai/saglik.json'a "denetim" alanı yazılır.
        self.put(self.bad())
        half = '{\n "attempts": {\n  "3f77ce9414069bcb0dec|2026-12-03T21:02:21Z": {\n   "at": "2026-12-03T21:02:25Z",\n   "sonuc": "redd'
        denetim.state_path().write_text(half, encoding="utf-8")
        self.answer = message(reading()["result"])
        with self.assertRaises(okuyucu.BozukDurum) as c:
            self.run_audit()
        denetim.stop_broken(c.exception, live=True)
        self.assertEqual([], self.calls)
        aside = okuyucu.set_aside_copies(denetim.state_path())
        self.assertEqual([half], [a.read_text(encoding="utf-8") for a in aside])
        note = json.loads(okuyucu.HEALTH.read_text(encoding="utf-8"))["denetim"]
        self.assertIn("ai/denetim_durum.json okunamadı", note)
        self.assertIn(aside[0].name, note)
        with self.assertRaises(okuyucu.BozukDurum):
            self.run_audit()
        self.assertEqual([], self.calls)
        # Okuyucunun bozuk dosyası denetimi de durdurur; onu okuyucu kenara alır, denetim dokunmaz.
        okuyucu.STATE.write_text("{", encoding="utf-8")
        with self.assertRaises(okuyucu.BozukDurum) as c2:
            denetim.run(dry=True, today=TODAY, engine=self.engine)
        denetim.stop_broken(c2.exception, live=True)
        self.assertEqual("{", okuyucu.STATE.read_text(encoding="utf-8"))


class AgeDay(unittest.TestCase):
    """Yaşın sayıldığı gün (age_ref_date, talimatın 12a kuralı): yalnızca uyarı."""

    def rec(self, result_day=None, row_day=None, start="2026-12-14", end="2026-12-18"):
        res = {"apply_start": start, "apply_end": end}
        if result_day is not None:
            res["age_ref_date"] = result_day
        return reading(posts=[post(**({} if row_day is None else {"age_ref_date": row_day}))], result=res)

    def texts(self, rec):
        return [f["text"] for f in denetim.rule_flags(rec) if f["code"] == "yas"]

    def test_no_day_or_a_likely_day_says_nothing(self):
        for rec in (self.rec(), self.rec("2027-01-01"), self.rec(None, "2026-12-18"), self.rec("2026-01-01", "2028-12-18")):
            self.assertEqual([], self.texts(rec))
            self.assertEqual([], codes(rec))

    def test_a_day_that_is_not_real_is_a_warning(self):
        rec = self.rec("2027-02-30", "1 Ocak 2027")
        self.assertEqual(["yas", "yas"], codes(rec, denetim.WARNING))
        self.assertEqual([], codes(rec))  # hata değil: düzeltme çağrısı yapılmaz
        self.assertEqual(['Yaş hesabı günü (age_ref_date) gerçek bir tarih değil: "2027-02-30"; uygulama onu yok sayar.',
                          '"MEMUR" kadrosunda yaş hesabı günü (age_ref_date) gerçek bir tarih değil: "1 Ocak 2027"; uygulama onu yok sayar.'],
                         self.texts(rec))

    def test_a_day_two_years_away_is_a_warning(self):
        far = self.rec("2029-01-01", "2024-12-01")
        self.assertEqual(["yas", "yas"], codes(far, denetim.WARNING))
        self.assertEqual([], codes(far))
        self.assertIn("01.01.2029, başvuru tarihlerinden (14.12.2026, 18.12.2026) iki yıldan uzak: yılı yanlış olabilir.", self.texts(far)[0])
        # Başvuru tarihi okunmamışsa portalın son günüyle ölçülür.
        self.assertEqual(["yas"], codes(self.rec("1990-01-01", start=None, end=None), denetim.WARNING))


@unittest.skipUnless(shutil.which("git"), "git yok")
class SelfRestore(Rig):
    """Denetim durumunun git'ten onarımı, geçici ve yalnızca yerel bir git deposunda (ai/ deponun kökünde)."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.dir.name)
        (self.root / ".gitignore").write_text(".*.tmp\n*.bozuk-*.json\n", encoding="utf-8")
        self.git("init", "-q", ".")
        self.put(reading())
        self.run_audit()  # a1 temiz: denetim durumu yazıldı
        self.commit()

    def git(self, *args) -> str:
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
        p = subprocess.run([shutil.which("git"), "-c", "user.name=deneme", "-c", "user.email=deneme@example.invalid", "-c", "commit.gpgsign=false",
                            "-c", "core.hooksPath=/dev/null", "-c", "init.defaultBranch=main", *args],
                           cwd=str(self.root), capture_output=True, env=env, timeout=60)
        if p.returncode:
            raise RuntimeError(p.stderr.decode("utf-8", "replace"))
        return p.stdout.decode("utf-8", "replace")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "deneme")

    def head(self, name) -> bytes:
        return self.git("show", f"HEAD:ai/{name}").encode("utf-8")

    def note(self):
        return json.loads(okuyucu.HEALTH.read_text(encoding="utf-8")).get("denetim") if okuyucu.HEALTH.exists() else None

    def test_the_audits_own_file_comes_back_from_git(self):
        half = denetim.state_path().read_text(encoding="utf-8")[:60]
        denetim.state_path().write_text(half, encoding="utf-8")
        with self.assertRaises(okuyucu.BozukDurum) as c:
            self.run_audit()
        denetim.stop_broken(c.exception, live=True)
        self.assertEqual(self.head("denetim_durum.json"), denetim.state_path().read_bytes())
        aside = okuyucu.set_aside_copies(denetim.state_path())
        self.assertEqual([half], [a.read_text(encoding="utf-8") for a in aside])
        self.assertIn(f"Denetim durdu: ai/denetim_durum.json bozuktu, son yayımlanan sürümü geri kondu; bozuk kopya: ai/{aside[0].name}", self.note())
        status = self.git("status", "--porcelain", "ai")
        self.assertNotIn("denetim_durum", status)  # ne silme ne değişiklik
        self.assertNotIn("D ", status)
        # Sonraki tur geri konan durumla sürer: a1 yeniden denetlenmez, yeni şüpheli okuma düzeltilir.
        self.put(self.bad())
        self.answer = message(reading()["result"])
        s = self.run_audit()
        self.assertEqual((1, 1), (s["calls"], s["fixed"]))
        self.assertEqual([["a1"], ["b1"], ["b1"]], self.engine_runs)

    def test_the_audit_works_from_the_readers_restored_file(self):
        okuyucu.STATE.write_text('{\n "attempts": {', encoding="utf-8")
        with self.assertRaises(okuyucu.BozukDurum) as c:
            okuyucu.load_state()
        with self.assertRaises(SystemExit):
            okuyucu.stop_broken(c.exception, live=True)  # okuyucu dosyayı git'ten geri koydu ve durdu
        # Sarmalayıcı denetimi yine de çalıştırır: geri konan dosyayla çalışır.
        self.put(self.bad())
        self.answer = message(reading()["result"])
        s = self.run_audit()
        self.assertEqual((1, 1), (s["calls"], s["fixed"]))
        self.assertAlmostEqual(COST, okuyucu.load_state()["spent"][okuyucu.month()])
        self.assertNotIn("D ", self.git("status", "--porcelain", "ai"))

    def test_the_audit_stops_cleanly_when_the_reader_could_not_restore(self):
        okuyucu.STATE.write_text("{", encoding="utf-8")
        self.commit()  # bozuk dosya git'e de girmiş: okuyucu geri koyamaz
        with self.assertRaises(okuyucu.BozukDurum) as c:
            okuyucu.load_state()
        with self.assertRaises(SystemExit):
            okuyucu.stop_broken(c.exception, live=True)
        own = denetim.state_path().read_bytes()
        before = okuyucu.HEALTH.read_bytes()
        self.put(self.bad())
        self.answer = message(reading()["result"])
        with self.assertRaises(okuyucu.BozukDurum) as c2:
            self.run_audit()
        denetim.stop_broken(c2.exception, live=True)
        self.assertEqual([], self.calls)
        self.assertEqual((b"{", own, before), (okuyucu.STATE.read_bytes(), denetim.state_path().read_bytes(), okuyucu.HEALTH.read_bytes()))
        self.assertEqual("", self.git("status", "--porcelain", "ai/durum.json", "ai/denetim_durum.json"))


@unittest.skipUnless(denetim.jar_path() and (Path(__file__).resolve().parent.parent / "ai" / "ilan" / "a400a053973cf0d6608e.json").exists(), "denetim.jar ya da HSK okuması yok")
class RealEngine(unittest.TestCase):
    def test_the_fixed_hsk_reading_passes_both_checks(self):
        f = Path(__file__).resolve().parent.parent / "ai" / "ilan" / "a400a053973cf0d6608e.json"
        rec = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual([], codes(rec))
        self.assertEqual([], denetim.engine_flags(denetim.run_engine([f])[f.stem]))


if __name__ == "__main__":
    unittest.main()
