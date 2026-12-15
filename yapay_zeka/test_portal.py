"""ai/portal.json'daki okuma durumları (okuyucu.ai_status, write_portal). Claude'a ya da portala gitmez:
~/.kadrokpss/venv/bin/python -m unittest yapay_zeka/test_portal.py"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import okuyucu  # noqa: E402


def listing(lid: str, title: str = "5 MEMUR ALACAK") -> dict:
    return {"id": lid, "institution": "BİR KURUM", "title": title, "range": "1 Aralık - 5 Aralık", "href": "ilanDetay.aspx?kod=x"}


class PortalStatus(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = (okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH)
        okuyucu.OUT = Path(self.dir.name) / "ai"
        okuyucu.RESULTS = okuyucu.OUT / "ilan"
        okuyucu.STATE = okuyucu.OUT / "durum.json"
        okuyucu.HEALTH = okuyucu.OUT / "saglik.json"
        okuyucu.RESULTS.mkdir(parents=True)
        self.state = {"attempts": {}, "listings": {}, "pending": [], "spent": {}}

    def tearDown(self):
        okuyucu.OUT, okuyucu.RESULTS, okuyucu.STATE, okuyucu.HEALTH = self.old
        self.dir.cleanup()

    def publish(self, lid: str) -> None:
        (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps({"schema": 2, "id": lid, "read_at": "2026-12-14T16:13:49Z", "result": {"positions": []}}),
                                                     encoding="utf-8")

    def test_a_published_reading_is_okundu(self):
        self.publish("a1")
        self.assertEqual("okundu", okuyucu.ai_status(listing("a1"), self.state))
        # Akademik başlıklı ya da yanıtı kesilmiş olsa da: okuması varsa okunmuştur.
        self.state["listings"]["a1"] = {"kesildi": 1}
        self.assertEqual("okundu", okuyucu.ai_status(listing("a1", "4 ÖĞRETİM ELEMANI ALACAK"), self.state))

    def test_a_file_that_is_not_a_reading_is_never_okundu(self):
        # 2026-12-15 (Neon 21): yarım yazılmış ya da read_at'siz dosya ai/liste.json'a girmez; portal.json da onu "okundu"
        # demez. Telefonlar uyandırılır ve ilanı kendileri okur (Mac onu yeniden okumaz).
        (okuyucu.RESULTS / "yarim.json").write_text('{"schema": 2, "id": "yarim", "read_at": "2026-12-14T16:1', encoding="utf-8")
        (okuyucu.RESULTS / "bos.json").write_text("{}", encoding="utf-8")
        self.publish("tam")
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("yarim"), self.state))
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("bos"), self.state))
        okuyucu.save_state(self.state)
        self.assertEqual({"tam": "2026-12-14T16:13:49Z"}, json.loads((okuyucu.OUT / "liste.json").read_text(encoding="utf-8"))["ilanlar"])

    def test_queued_or_pending_is_okunuyor(self):
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("yeni"), self.state))
        self.state["pending"] = [{"batch": "b1", "ids": ["bekleyen"], "sent": "2026-11-27T13:00:00Z"}]
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("bekleyen"), self.state))
        self.state["attempts"]["yeni"] = okuyucu.MAX_ATTEMPTS - 1
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("yeni"), self.state))

    def test_what_the_mac_gives_up_is_okunmayacak(self):
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("akademik", "15 ÖĞRETİM ÜYESİ ALACAK"), self.state))
        # Bir kez kesilen ilan kısa yanıtla bir kez daha okunur (2026-12-15); ikinci kesilmede Mac bırakır.
        self.state["listings"]["kesik"] = {"kesildi": 1}
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("kesik"), self.state))
        self.state["listings"]["kesik"] = {"kesildi": okuyucu.MAX_CUTS}
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("kesik"), self.state))
        self.state["attempts"]["bozuk"] = okuyucu.MAX_ATTEMPTS
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("bozuk"), self.state))
        # Ayın sınırı dolunca sıradaki ilanlar da okunmayacak; toplu işte bekleyen yine okunuyor.
        self.state["spent"][okuyucu.month()] = okuyucu.MONTHLY_LIMIT_USD
        self.state["pending"] = [{"batch": "b1", "ids": ["bekleyen"]}]
        self.assertEqual("okunmayacak", okuyucu.ai_status(listing("yeni"), self.state))
        self.assertEqual("okunuyor", okuyucu.ai_status(listing("bekleyen"), self.state))

    def test_the_file_changes_only_when_something_changes(self):
        rows = [listing("b2"), listing("a1"), listing("c3", "7 ÖĞRETİM ELEMANI ALACAK")]
        okuyucu.write_portal(rows, self.state)
        path = okuyucu.OUT / "portal.json"
        first = path.read_text(encoding="utf-8")
        data = json.loads(first)
        self.assertEqual(1, data["schema"])
        self.assertEqual(["a1", "b2", "c3"], [r["id"] for r in data["ilanlar"]])
        self.assertEqual(["okunuyor", "okunuyor", "okunmayacak"], [r["ai"] for r in data["ilanlar"]])
        self.assertEqual({"ai", "id", "institution", "range", "title"}, set(data["ilanlar"][0]))
        stamp = path.stat().st_mtime_ns
        okuyucu.write_portal(list(reversed(rows)), self.state)
        self.assertEqual(stamp, path.stat().st_mtime_ns)
        # Bir okuma yayımlanınca yalnızca o satır değişir.
        self.publish("a1")
        okuyucu.write_portal(rows, self.state)
        self.assertEqual("okundu", json.loads(path.read_text(encoding="utf-8"))["ilanlar"][0]["ai"])
        # Boş bir liste (hata sayfası) son iyi listenin yerine yazılmaz.
        okuyucu.write_portal([], self.state)
        self.assertEqual(3, len(json.loads(path.read_text(encoding="utf-8"))["ilanlar"]))


class Rereading(PortalStatus):
    """Talimat sürümü büyüyünce (READING_VERSION) eski okumalar bir kez daha okunur; "korunsun" olanlar okunmaz."""

    def write(self, lid: str, **record):
        body = {"schema": 2, "id": lid, "read_at": "2026-11-23T19:14:32Z", "result": {"positions": [{"title": "MEMUR"}], "academic": False}}
        body.update(record)
        (okuyucu.RESULTS / f"{lid}.json").write_text(json.dumps(body), encoding="utf-8")

    def test_an_older_reading_is_stale(self):
        self.write("eski", reading=okuyucu.READING_VERSION - 1)
        self.write("surumsuz")
        self.write("yeni", reading=okuyucu.READING_VERSION)
        self.assertTrue(okuyucu.stale(listing("eski")))
        self.assertTrue(okuyucu.stale(listing("surumsuz")))
        self.assertFalse(okuyucu.stale(listing("yeni")))
        self.assertFalse(okuyucu.stale(listing("okunmamis")))

    def test_a_protected_reading_is_never_read_again(self):
        self.write("elle", reading=1, korunsun=True)
        self.assertTrue(okuyucu.protected("elle"))
        self.assertFalse(okuyucu.stale(listing("elle")))
        # Kadrosu olmayan korunan okuma da bağlantılı belgelerle yeniden denenmez.
        self.write("bos", reading=1, korunsun=True, result={"positions": [], "academic": False})
        self.assertFalse(okuyucu.postless(listing("bos"), self.state))
        self.write("bos2", reading=okuyucu.READING_VERSION, result={"positions": [], "academic": False})
        self.assertTrue(okuyucu.postless(listing("bos2"), self.state))
        self.assertFalse(okuyucu.protected("bos2"))
        self.assertFalse(okuyucu.protected("yok"))

    def test_the_schema_asks_for_the_general_conditions(self):
        self.assertIn("general_conditions", okuyucu.SCHEMA["required"])
        self.assertEqual({"type": "array", "items": {"type": "string"}}, okuyucu.SCHEMA["properties"]["general_conditions"])
        self.assertIn("general_conditions", okuyucu.SYSTEM)
        self.assertEqual(3, okuyucu.READING_VERSION)

    def test_the_two_big_readings_are_protected(self):
        real = Path(okuyucu.__file__).resolve().parent.parent / "ai" / "ilan"
        for lid in ("3894f29294e6d0a6c75f", "237a1fa6d3c61669b8c9"):
            d = json.loads((real / f"{lid}.json").read_text(encoding="utf-8"))
            self.assertTrue(d.get("korunsun"), lid)
            self.assertEqual(okuyucu.READING_VERSION, d["reading"], lid)
            self.assertTrue(d["result"]["general_conditions"], lid)


if __name__ == "__main__":
    unittest.main()
