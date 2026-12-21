# -*- coding: utf-8 -*-
"""Kod dili (kod.py, 2026-12-19): okumadaki şartların telefonun karşılaştıracağı kodlara dökülmesi. Claude'a ve portala gitmez:
~/.kadrokpss/venv/bin/python -m unittest yapay_zeka/test_kod.py"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kod  # noqa: E402
import sozluk  # noqa: E402
from test_denetim import post, reading  # noqa: E402

CERTS = [{"id": "hijyen", "ad": "Hijyen Eğitimi Belgesi", "anahtar": ["hijyen eğitim", "hijyen belge"]},
         {"id": "ogg", "ad": "Özel Güvenlik Kimlik Kartı", "anahtar": ["özel güvenlik görevlisi kimlik"]},
         {"id": "ismakinesi", "ad": "İş Makinesi Operatörlük Belgesi", "anahtar": ["operatörlük belge", "operatör belge"]},
         {"id": "ehliyet", "ad": "Sürücü Belgesi", "anahtar": ["sürücü belge", "ehliyet"]}]
W = sozluk.BELGE_GERI
TABLE = "Boy ve kilo, Ek-2 standartları içinde olmalıdır: 164 cm: 51-72 kg; 165 cm: 52-72 kg; 166 cm: 52-72 kg; 210 cm: 84-115 kg"


def lise(*conditions, **kw):
    return post("İŞÇİ", **dict({"education": ["ORTAOGRETIM"], "kpss_types": ["P94"], "other_conditions": list(conditions)}, **kw))


def one(*conditions, general=(), **kw):
    """Tek kadrolu okumanın (kodlu, kod) çifti."""
    r = reading("a1", [lise(*conditions, **kw)], result={"general_conditions": list(general)})["result"]
    return kod.codes(r, CERTS)[0]


def kinds(entries):
    return [e["tur"] for e in entries]


class Pieces(unittest.TestCase):
    def test_provinces_are_proper_names(self):
        self.assertEqual(kod.provinces("Artvin veya Rize ilinde ikamet etmek."), ["Artvin", "Rize"])
        self.assertEqual(kod.provinces("ŞANLIURFA İLİNDE İKAMET ETMEK"), ["Şanlıurfa"])
        self.assertEqual(kod.provinces("Urfa'da ve Ağrı’da ikamet ediyor olmak"), ["Ağrı", "Şanlıurfa"])
        self.assertEqual(kod.provinces("Kütahya ili Emet ilçesinde ikamet ediyor olmak."), ["Kütahya"])
        # Sözcük olarak geçen "ordu", "aydın", "ağrı", "van" il değildir; adın içinde geçen de ("Vanlı", "Ordulular").
        self.assertEqual(kod.provinces("ordu mensubu olmamak, aydın bir kişi olmak, ağrı kesici kullanmamak; Vanlılar"), [])

    def test_certificate_ids_come_from_the_phones_own_key_phrases(self):
        self.assertEqual(kod.certificate_ids("Belge: Hijyen eğitimi belgesi", CERTS), ["hijyen"])
        self.assertEqual(kod.certificate_ids("Operatörlük belgesi veya G sınıfı sürücü belgesi", CERTS), ["ismakinesi", "ehliyet"])
        self.assertEqual(kod.certificate_ids("Belge: Yüksekte çalışma eğitimi sertifikası", CERTS), [])

    def test_long_sentences_are_cut(self):
        self.assertEqual(len(kod.text("a " * 400)), kod.MAX_TEXT)


class Rows(unittest.TestCase):
    def test_nothing_to_code(self):
        self.assertEqual(one("Türk vatandaşı olmak.", "Belge: Sağlık kurulu raporu", "Belge: Adli sicil kaydı"), ([], []))

    def test_residence(self):
        taken, entries = one("Vardiyalı çalışmak.", "Kütahya ili Emet ilçesinde ikamet etmek.")
        self.assertEqual(taken, ["ikamet"])
        self.assertEqual(entries, [{"tur": "ikamet", "iller": ["Kütahya"], "ilce": "Emet ilçesinde", "metin": "Kütahya ili Emet ilçesinde ikamet etmek."}])

    def test_residence_without_a_province_stays_the_phones(self):
        self.assertEqual(one("Bolvadin ilçesi sınırlarında ikamet ediyor olmak."), ([], []))
        # Bir cümlesi çözülemeyen tür hiç üstlenilmez.
        self.assertEqual(one("Artvin ilinde ikamet etmek.", "Başvurduğu işyerinin bulunduğu il sınırlarında ikamet ediyor olmak."), ([], []))
        self.assertEqual(one("İkamet şartı aranmaz."), ([], []))

    def test_higher_education_ban_and_kpss_free(self):
        taken, entries = one("En fazla ortaöğretim mezunu olmak.", "KPSS şartından muaftır.", kpss_types=[], min_score=None)
        self.assertEqual(taken, ["ust_ogrenim_yok", "kpss_yok"])
        self.assertEqual([e["metin"] for e in entries], ["En fazla ortaöğretim mezunu olmak.", "KPSS şartından muaftır."])
        # Puan türü olan kadroda "KPSS aranmaz" sözü koda dökülmez.
        self.assertEqual(one("KPSS şartı aranmaz."), ([], []))

    def test_certificates(self):
        taken, entries = one("Belge: Hijyen eğitimi belgesi", "Belge: Yüksekte çalışma eğitimi sertifikası", W, "Belge: Sağlık kurulu raporu")
        self.assertEqual(taken, ["belge"])
        self.assertEqual([(e["kimlik"], e["ad"]) for e in entries], [(["hijyen"], "Hijyen Eğitimi Belgesi"), ([], "Yüksekte çalışma eğitimi sertifikası")])

    def test_either_document_is_one_entry_and_both_are_two(self):
        _, entries = one("Operatörlük belgesi veya G sınıfı sürücü belgesine sahip olmak.")
        self.assertEqual([e["kimlik"] for e in entries], [["ismakinesi", "ehliyet"]])
        _, entries = one("Hijyen eğitimi belgesi ile operatörlük belgesine sahip olmak.")
        self.assertEqual([e["kimlik"] for e in entries], [["hijyen"], ["ismakinesi"]])

    def test_an_armed_card_allowed_too_is_one_entry(self):
        # Sağlık Bakanlığı sürekli işçi (2026-12-21): silahsız kart istenir, "silahlı ... sahip olanlar da başvurabilir": biri yeter.
        certs = CERTS + [{"id": "ogg_silahli", "ad": "Silahlı Özel Güvenlik Kimlik Kartı", "anahtar": ["silahlı özel güvenlik görevlisi kimlik"]}]
        s = ("Belge: 5188 sayılı Kanun gereğince geçerliliği devam eden özel güvenlik görevlisi kimlik kartına sahip olmak "
             "(silahlı özel güvenlik görevlisi kimlik kartına sahip olanlar da başvurabilir).")
        r = reading("a1", [lise(s)], result={"general_conditions": []})["result"]
        taken, entries = kod.codes(r, certs)[0]
        self.assertEqual((taken, [e["kimlik"] for e in entries]), (["belge"], [["ogg", "ogg_silahli"]]))

    def test_an_education_sentence_is_no_document(self):
        # "… başarı belgesine sahip olanlar dahil" yalnızca parantez içinde: belge şartı değil, türü Mac üstlenir (telefon sormaz).
        s = "Öğrenim: En az 5 yıllık ilkokul mezunu olmak (Yetişkinler II. Kademe Eğitimi Başarı Belgesine sahip olanlar dahil)."
        self.assertEqual(one(s), (["belge"], []))
        # Yanında gerçek bir belge varsa yalnızca o yazılır.
        taken, entries = one(s, "Belge: Hijyen eğitimi belgesi")
        self.assertEqual((taken, [e["kimlik"] for e in entries]), (["belge"], [["hijyen"]]))

    def test_a_general_statement_about_documents_is_no_requirement(self):
        # Telefonun da uyarmadığı genel söz düşer; yanındaki gerçek belge koda dökülür.
        taken, entries = one("Belge: Hijyen eğitimi belgesi", "İlanda aranan niteliklere ilişkin sertifikalar sınavla alınmış olmalıdır.")
        self.assertEqual((taken, [e["kimlik"] for e in entries]), (["belge"], [["hijyen"]]))
        self.assertEqual(one("Genel ve özel şartların (eğitim, öğrenim belgesi vb.) ilan tarihi itibarıyla sağlanıyor olması gerekir."), ([], []))

    def test_a_warning_the_phone_gives_today_is_never_dropped_by_itself(self):
        # Genel söz ama telefon bugün ehliyet şartı çıkarıyor: Mac üstlenmez, telefon bugünkü gibi okur.
        self.assertEqual(one("Belge: Hijyen eğitimi belgesi",
                             "Pozisyon için istenen sürücü belgesi, mezuniyet belgesi, sertifika gibi belgelere son gün itibarıyla sahip olmak."), ([], []))
        # "vb." geçen gerçek sertifika şartı genel söz değildir.
        _, entries = one("Belge: CCNP Enterprise, CCNP Security veya önceki dönem Cisco sertifikalarından (CCDP vb.) birine sahip olmak.")
        self.assertEqual([e["kimlik"] for e in entries], [[]])

    def test_the_driving_licence_has_its_own_field(self):
        self.assertEqual(one("En az (B) sınıfı sürücü belgesine sahip olmak.", license_classes=["B"]), ([], []))
        self.assertEqual(one("Belge: Hijyen eğitimi belgesi", "Belge: Sürücü belgesi fotokopisi"), ([], []))  # telefon bugün ehliyet sayıyor
        # Okuyucu alanı boş bıraktıysa şart kaybolmasın.
        taken, entries = one("En az (B) sınıfı sürücü belgesine sahip olmak.")
        self.assertEqual((taken, [e["kimlik"] for e in entries]), (["belge"], [["ehliyet"]]))

    def test_a_conditional_or_preferred_certificate_is_left_to_the_phone(self):
        self.assertEqual(one("Belge: Hijyen eğitimi belgesi", "Tercihen proje yönetimi sertifikasına sahip olmak."), ([], []))
        self.assertEqual(one("Belge: Hijyen eğitimi belgesi", "Engelli adaylar için sağlık kurulu raporu ve mesleki eğitim sertifikası."), ([], []))

    def test_height_is_never_coded_by_itself(self):
        # Kod dilini anlayan sürüm boy-kilo tablosunu kendisi, kilosuyla okur; kod onu yalnızca uyarıya düşürürdü.
        self.assertEqual(one(TABLE, "Boy en az 1,67 metre olmak."), ([], []))
        taken, entries = one(TABLE, kod_el=[{"tur": "boy", "en_az": 164, "en_cok": 210, "cinsiyet": None, "kilo": True, "metin": "elle"}], kodlu_el=["boy"])
        self.assertEqual((taken, kinds(entries)), (["boy"], ["boy"]))

    def test_documents_named_as_a_card_or_a_booklet(self):
        _, entries = one("Gemi adamı cüzdanı sahibi olmak.", "Basın kartı sahibi olmak.")
        self.assertEqual([(e["kimlik"], e["ad"]) for e in entries], [([], "Gemi adamı cüzdanı sahibi olmak."), ([], "Basın kartı sahibi olmak.")])

    def test_general_conditions_bind_every_post_or_the_named_ones(self):
        r = reading("a1", [lise(), lise()])["result"]
        r["positions"][0]["title"], r["positions"][1]["title"] = "BEKÇİ", "ŞOFÖR"
        r["general_conditions"] = ["Artvin ilinde ikamet etmek.", "Bekçi kadrosuna ön lisans ve lisans mezunlarının başvuruları kabul edilmeyecektir."]
        out = kod.codes(r, CERTS)
        self.assertEqual(out[0][0], ["ikamet", "ust_ogrenim_yok"])
        self.assertEqual(out[1][0], ["ikamet"])

    def test_the_same_requirement_in_the_row_and_in_the_general_conditions_counts_once(self):
        _, entries = one("En fazla ortaöğretim mezunu olmak.", general=["En fazla ortaöğretim mezunu olmak"])
        self.assertEqual(kinds(entries), ["ust_ogrenim_yok"])

    def test_hand_entries_are_always_added(self):
        taken, entries = one("Türk vatandaşı olmak.", kod_el=[{"tur": "kontrol", "metin": "Dalgıç brövesi"}, "bozuk"], kodlu_el=["belge", 5])
        self.assertEqual(taken, ["belge"])
        self.assertEqual(entries, [{"tur": "kontrol", "metin": "Dalgıç brövesi"}])

    def test_the_reading_is_not_changed_and_broken_shapes_do_not_throw(self):
        r = reading("a1", [lise("Artvin ilinde ikamet etmek.")])["result"]
        before = copy.deepcopy(r)
        kod.codes(r, CERTS)
        self.assertEqual(r, before)
        bad = {"positions": [None, {"title": "A", "other_conditions": [None, 5, "Artvin ilinde ikamet etmek."]}, {"other_conditions": "x"}], "general_conditions": None}
        self.assertEqual([t for t, _ in kod.codes(bad, [None, {"id": "x"}])], [["ikamet"], []])


class Apply(unittest.TestCase):
    def test_off_writes_nothing_and_clears_old_codes(self):
        r = reading("a1", [lise("Artvin ilinde ikamet etmek.", kod=[{"tur": "kontrol", "metin": "eski"}], kodlu=["ikamet"])])["result"]
        self.assertFalse(kod.KOD)  # telefon tarafı doğrulanmadan açılmaz
        self.assertEqual(kod.apply(r, CERTS), 0)
        self.assertNotIn("kod", r["positions"][0])
        self.assertNotIn("kodlu", r["positions"][0])

    def test_on_writes_the_codes(self):
        r = reading("a1", [lise("Artvin ilinde ikamet etmek."), lise("Türk vatandaşı olmak.")])["result"]
        with mock.patch.object(kod, "KOD", True):
            self.assertEqual(kod.apply(r, CERTS), 1)
        self.assertEqual(r["positions"][0]["kodlu"], ["ikamet"])
        self.assertEqual(r["positions"][0]["kod"][0]["iller"], ["Artvin"])
        self.assertNotIn("kod", r["positions"][1])
        json.dumps(r, ensure_ascii=False)


class ForTheGate(unittest.TestCase):
    def test_a_general_condition_naming_another_post_is_not_this_posts_code(self):
        full = reading("a1", [lise(), lise()])["result"]
        full["positions"][0]["title"], full["positions"][1]["title"] = "BEKÇİ", "ŞOFÖR"
        ban = "Bekçi kadrosuna ön lisans ve lisans mezunlarının başvuruları kabul edilmeyecektir."
        write = kod.coder(CERTS)
        for i, want in ((0, ["ikamet", "ust_ogrenim_yok"]), (1, ["ikamet"])):
            one = {"positions": [copy.deepcopy(full["positions"][i])], "general_conditions": ["Artvin ilinde ikamet etmek.", ban]}
            write(one, full, i)
            self.assertEqual(one["positions"][0]["kodlu"], want)
        bare = {"positions": [lise("Türk vatandaşı olmak.", kod=[1], kodlu=["x"])], "general_conditions": []}
        write(bare, bare, 0)
        self.assertNotIn("kod", bare["positions"][0])


class Wired(unittest.TestCase):
    """Sözlük turunun içinde: kodlar çevrilmiş okumaya yazılır, ikinci tur hiçbir şey değiştirmez, geri alınca kaybolur."""

    def setUp(self):
        from test_sozluk import DICT
        self.d = sozluk.Dictionary(DICT, sozluk.Vocab({"bolumler": {}, "lise_alanlari": [], "lise_dallari": {}, "belgeler": CERTS}))

    def rec(self):
        return reading("a1", [lise("Kütahya ili Emet ilçesinde ikamet ediyor olmak.", "Belge: Hijyen eğitimi belgesi"), lise("Türk vatandaşı olmak.")])

    def test_off_nothing_changes(self):
        self.assertIsNone(sozluk.translate(self.rec(), self.d, now="t1", day="2026-12-19"))

    def test_on_codes_are_written_once(self):
        rec = self.rec()
        with mock.patch.object(kod, "KOD", True):
            new = sozluk.translate(rec, self.d, now="t1", day="2026-12-19")
            self.assertEqual(new["result"]["positions"][0]["kodlu"], ["ikamet", "belge"])
            self.assertEqual([e["tur"] for e in new["result"]["positions"][0]["kod"]], ["ikamet", "belge"])
            self.assertNotIn("kod", new["result"]["positions"][1])
            self.assertEqual(new["result"]["positions"][0]["other_conditions"], rec["result"]["positions"][0]["other_conditions"])
            self.assertEqual((new["read_at"], new["okuyucu_read_at"]), ("t1", rec["read_at"]))
            self.assertIsNone(sozluk.translate(new, self.d, now="t2", day="2026-12-20"))
            self.assertEqual(sozluk.restored(new)["result"], rec["result"])
        # Anahtar kapanınca kodlar bir sonraki turda silinir.
        back = sozluk.translate(new, self.d, now="t3", day="2026-12-21")
        self.assertNotIn("kod", back["result"]["positions"][0])
        self.assertNotIn("kodlu", back["result"]["positions"][0])

    def test_hand_entries_survive_every_pass(self):
        rec = self.rec()
        rec["result"]["positions"][1]["kod_el"] = [{"tur": "kontrol", "metin": "Dalgıç brövesi"}]
        with mock.patch.object(kod, "KOD", True):
            new = sozluk.translate(rec, self.d, now="t1", day="2026-12-19")
            self.assertEqual(new["result"]["positions"][1]["kod"], [{"tur": "kontrol", "metin": "Dalgıç brövesi"}])
            self.assertIsNone(sozluk.translate(new, self.d, now="t2", day="2026-12-20"))


class Installed(unittest.TestCase):
    def test_the_phone_vocabulary_has_certificates_with_ids_and_key_phrases(self):
        certs = json.loads(sozluk.VOCAB_FILE.read_text(encoding="utf-8")).get("belgeler")
        self.assertTrue(len(certs) >= 30)
        self.assertTrue(all(b.get("id") and b.get("ad") for b in certs))
        self.assertEqual(kod.certificate_ids("Belge: Hijyen eğitimi belgesi", certs), ["hijyen"])


class NotARequirement(unittest.TestCase):
    """Başvuru şartı olmayan belge sözü (2026-12-21): telefon herkese "bu kadro belge istiyor" diyordu."""

    def test_priority_papers_and_unnamed_documents(self):
        for s in ("İşe göndermede öncelik hakkına sahip adaylar öncelik durumlarını gösterir belgeye sahip olmak.",
                  "Belge: Yerleşim yeri belgesi", "Başvuru tarihi itibarıyla ilanda aranan şartlara ve belgelere sahip olmak.",
                  "Hak kazanan adaylar istenen belgeleri süresi içinde teslim etmek.", "İşe başladıktan sonra hijyen eğitimi belgesi almak."):
            self.assertEqual(one(s), (["belge"], []), s)

    def test_a_named_certificate_stays_a_requirement(self):
        for s in ("Belge: Hijyen eğitimi belgesi", "Hijyen eğitimi belgesine sahip olmak ve işe başladıktan sonra yenilemek."):
            self.assertEqual(kinds(one(s)[1]), ["belge"], s)
        # Mac üstlenmez, telefon cümleyi kendisi okur.
        self.assertEqual(one("Gerekli belgeler: hijyen eğitimi belgesine sahip olmak."), ([], []))
        taken, entries = one("İşe göndermede öncelik durumlarını gösterir belgeye sahip olmak.", "Belge: Hijyen eğitimi belgesi")
        self.assertEqual((taken, kinds(entries)), (["belge"], ["belge"]))


if __name__ == "__main__":
    unittest.main()
