# -*- coding: utf-8 -*-
"""Tıkanan toplu iş sırası (sira.py, 2026-12-30). Saat ve Claude sahtedir, ağa çıkmaz:
~/.kadrokpss/venv/bin/python -I -m unittest discover -s yapay_zeka -p 'test_*.py'"""
import collections
import datetime as dt
import json
import os
import random
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akademik  # noqa: E402
import okuyucu  # noqa: E402
import sira  # noqa: E402
from test_akademik import reading  # noqa: E402
from test_okuyucu import Fake, answer, listing  # noqa: E402

MAIN, SECOND, THIRD = okuyucu.QUEUES
NEVER = float("inf")


class Clock:
    """sleep beklemez, saati ilerletir. off: Mac'in kapanacağı an (o anda çalıştırma yarıda kalır)."""

    def __init__(self, start="2026-12-30T00:00:00+03:00"):
        self.t, self.off = dt.datetime.fromisoformat(start).timestamp(), NEVER

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s
        if self.t >= self.off:
            self.off = NEVER
            raise Closed

    def dt(self):
        clock = self

        class Now(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return dt.datetime.fromtimestamp(clock.t, tz)
        return types.SimpleNamespace(datetime=Now, timezone=dt.timezone, timedelta=dt.timedelta, date=dt.date)


class Closed(BaseException):
    """Mac kapandı."""


class Refused(Exception):
    status_code = 400


class Claude:
    """Toplu iş servisi: her modelin kendi sırası vardır. shut: [(model, baş, son)] arasında gelen istek modele son'da gider. İptal, modele
    gitmemiş istekleri geri çevirir, gitmişler biter ve parası ödenir (paid)."""

    def __init__(self, clock, shut=(), work=100, cancel_takes=15):
        self.clock, self.shut, self.work, self.cancel_takes = clock, list(shut), work, cancel_takes
        self.batches, self.paid, self.refuse, self.alone, self.cancels = {}, [], set(), set(), []
        self.messages = types.SimpleNamespace(batches=types.SimpleNamespace(create=self.create, retrieve=self.retrieve, results=self.results, cancel=self.cancel),
                                              create=mock.Mock(side_effect=AssertionError("doğrudan istek gönderildi")))

    def start(self, model, lid):
        t = self.clock.t
        if (model, lid) in self.alone:      # yalnız bu istek sırada kalır
            return NEVER
        while hit := [e for m, s, e in self.shut if m == model and s <= t < e]:
            t = max(hit)
        return t

    def create(self, requests):
        model = {r["params"]["model"] for r in requests}
        assert len(model) == 1
        model = model.pop()
        if model in self.refuse:
            raise Refused("model bu isteği kabul etmiyor")
        bid = f"msgbatch_deneme{len(self.batches):04d}"
        self.batches[bid] = {"model": model, "requests": requests, "start": {r["custom_id"]: self.start(model, r["custom_id"]) for r in requests}, "cancel": None,
                             "work": self.work, "cancel_takes": self.cancel_takes}
        return types.SimpleNamespace(id=bid)

    def ends(self, b):
        c = b["cancel"]
        times = [s + b["work"] for s in b["start"].values() if c is None or s <= c]
        return max(times + ([] if c is None else [c + b["cancel_takes"]]))

    def retrieve(self, bid):
        b = self.batches[bid]
        return types.SimpleNamespace(processing_status="ended" if self.clock.t >= self.ends(b) else "in_progress" if b["cancel"] is None else "canceling")

    def cancel(self, bid):
        b = self.batches[bid]
        if self.clock.t >= self.ends(b):
            raise Refused("cannot be canceled because it has already finished processing")
        self.cancels.append((bid, b["model"]))
        b["cancel"] = self.clock.t if b["cancel"] is None else b["cancel"]
        return self.retrieve(bid)

    def results(self, bid):
        b = self.batches[bid]
        assert self.clock.t >= self.ends(b)
        for r in b["requests"]:
            lid = r["custom_id"]
            if b["cancel"] is not None and b["start"][lid] > b["cancel"]:
                yield types.SimpleNamespace(custom_id=lid, result=types.SimpleNamespace(type="canceled"))
                continue
            if (bid, lid) not in self.paid:
                self.paid.append((bid, lid))
            a = answer(lid, result=reading(declared_total=2) if r["params"]["system"][0]["text"] == akademik.SYSTEM else None)
            a.result.message.model = b["model"]
            yield a

    def sent(self, lid):
        return [b["model"] for b in self.batches.values() if lid in b["start"]]


def ids(n, first=1):
    return [f"{i:020x}" for i in range(first, first + n)]


class Case(Fake):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.t0 = self.clock.t
        for target, name, value in ((okuyucu.os, "fsync", lambda _: None), (okuyucu, "time", self.clock), (sira, "time", self.clock), (okuyucu, "dt", self.clock.dt()), (sira, "dt", self.clock.dt())):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.state["akademik_config"] = akademik.config_key()
        okuyucu.save_state(self.state)
        self.claude = Claude(self.clock)

    def shut(self, model, a, b):
        """Sıra, denemenin başından a. dakika ile b. dakika arasında tıkalı."""
        self.claude.shut.append((model, self.t0 + a * 60, self.t0 + b * 60))

    def now(self):
        return (self.clock.t - self.t0) / 60

    def one_run(self, rows):
        """Bir çalıştırma, 15 dakikalık iş gibi: durum diskten okunur. Mac kapanırsa False."""
        try:
            okuyucu.run(self.claude, okuyucu.load_state(), rows, 12)
        except Closed:
            return False
        return True

    def play(self, rows, until, each=lambda: None):
        """rows: [(ilan, açıldığı dakika)]. Çeyrek saatlerde, önceki çalıştırma bitmişse çalışır. {kimlik: okunana kadar geçen dakika}."""
        waited, born = {}, {l["id"]: m for l, m in rows}
        while self.now() < until:
            self.one_run([l for l, m in rows if m <= self.now()])
            for lid in born:
                rec = okuyucu.stored(lid)
                if rec and lid not in waited:
                    waited[lid] = self.now() - born[lid]
            each()
            self.clock.t = (self.clock.t // 900 + 1) * 900
        return waited

    def paid(self):
        return collections.Counter(lid for _, lid in self.claude.paid)


class ThirtiethOfDecember(Case):
    """O günün ilanları (açıldıkları dakika, kaç ilan) ve o günkü tıkanma: Sonnet 5.5, 00.00-13.00."""
    DAY = [(0, 21), (15, 15), (30, 9), (45, 6), (75, 1), (480, 1), (495, 1), (510, 3), (525, 5), (540, 4), (555, 1), (570, 1), (600, 3), (630, 2), (645, 3), (690, 1), (705, 1), (780, 2)]

    def day(self):
        rows, at = [], 1
        for minute, n in self.DAY:
            rows += [(listing(lid), minute) for lid in ids(n, at)]
            at += n
        self.shut(MAIN, 0, 780)
        return rows, self.play(rows, 960)

    def test_before(self):
        with mock.patch.object(sira, "ON", False):
            rows, waited = self.day()
        self.assertGreater(max(waited.values()), 700)       # o gün 775 dakika
        self.assertEqual([], self.claude.cancels)

    def test_now(self):
        rows, waited = self.day()
        self.assertEqual({l["id"] for l, _ in rows}, set(waited))
        self.assertLess(max(waited.values()), 20)
        self.assertLess(sorted(waited.values())[len(waited) // 2], 6)
        self.assertEqual({1}, set(self.paid().values()))     # hiçbir ilana iki kez para ödenmedi
        state = okuyucu.load_state()
        self.assertEqual(({}, []), (state["attempts"], state["pending"]))
        self.assertLessEqual(len(self.claude.cancels), 3)    # dinlenen sıra 6 saatte bir yeniden denendi


class OneRun(Case):
    def test_a_stuck_packet_moves_in_the_same_run_and_the_next_listing_goes_straight(self):
        self.shut(MAIN, 0, 600)
        a, b = listing(ids(1)[0]), listing(ids(1, 9)[0])
        self.assertTrue(self.one_run([a]))
        self.assertLess(self.now(), 16)
        self.assertEqual([MAIN, SECOND], self.claude.sent(a["id"]))
        self.assertEqual(SECOND, okuyucu.stored(a["id"])["model"])
        self.assertIn(MAIN, json.loads(okuyucu.HEALTH.read_text(encoding="utf-8"))["sira"])
        self.clock.t += 600
        self.one_run([a, b])
        self.assertEqual([SECOND], self.claude.sent(b["id"]))
        # Altı saat sonra asıl sıra yeniden denenir; açılmışsa not da kalkar.
        self.clock.t = self.t0 + 11 * 3600
        c = listing(ids(1, 20)[0])
        self.one_run([a, b, c])
        self.assertEqual([MAIN], self.claude.sent(c["id"]))
        self.assertNotIn("sira", json.loads(okuyucu.HEALTH.read_text(encoding="utf-8")))

    def test_a_normal_packet_is_never_cancelled(self):
        self.claude.work = 9 * 60
        l = listing(ids(1)[0])
        self.one_run([l])
        self.assertEqual(([], [MAIN]), (self.claude.cancels, self.claude.sent(l["id"])))
        self.assertTrue(okuyucu.stored(l["id"]))

    def test_the_answered_ones_are_kept_and_only_the_rest_moves(self):
        rows = [listing(i) for i in ids(5)]
        self.claude.alone = {(MAIN, rows[1]["id"]), (MAIN, rows[4]["id"])}
        self.one_run(rows)
        self.assertEqual([[MAIN], [MAIN, SECOND], [MAIN], [MAIN], [MAIN, SECOND]], [self.claude.sent(l["id"]) for l in rows])
        self.assertEqual({1}, set(self.paid().values()))
        self.assertEqual([], okuyucu.load_state()["pending"])

    def test_a_long_answer_already_with_the_model_is_not_sent_twice(self):
        """Modele gitmiş istek iptalle yarıda kesilmez: yanıtı gelir, ilan öteki sıraya gönderilmez, sıra da tıkalı sayılmaz."""
        self.claude.work = 14 * 60
        l = listing(ids(1)[0])
        self.play([(l, 0)], 45)
        self.assertEqual(([MAIN], 1), (self.claude.sent(l["id"]), self.paid()[l["id"]]))
        self.assertEqual({}, okuyucu.load_state().get("sira") or {})

    def test_academic_listings_move_too_and_keep_their_tries(self):
        self.shut(MAIN, 0, 600)
        ak = listing(ids(1)[0], "16 ÖĞRETİM ÜYESİ ALACAK", "ADANA ÜNİVERSİTESİ")
        self.one_run([ak, listing(ids(1, 5)[0])])
        self.assertEqual([MAIN, SECOND], self.claude.sent(ak["id"]))
        self.assertEqual(2, len(okuyucu.stored(ak["id"])["akademik"]["rows"]))
        self.assertNotIn("ak_deneme", okuyucu.load_state()["listings"][ak["id"]])

    def test_two_packets_of_a_run_both_move(self):
        """Akademik paket önce gider, memur paketi belgeler indirildikten sonra: ikisi ayrı anlarda takılır, ikisi de bu çalıştırmada taşınır."""
        self.shut(MAIN, 0, 600)
        rows = [listing(i) for i in ids(40, 10)] + [listing(ids(1)[0], "16 ÖĞRETİM ÜYESİ ALACAK")]
        self.one_run(rows)
        self.assertLess(self.now(), 17)
        self.assertTrue(all(okuyucu.stored(l["id"]) for l in rows))
        self.assertEqual({1}, set(self.paid().values()))

    def test_the_portal_closed_at_the_second_sending(self):
        self.shut(MAIN, 0, 600)
        l, real = listing(ids(1)[0]), okuyucu.opener
        with mock.patch.object(okuyucu, "opener", lambda: real() if self.now() < 5 else mock.Mock(open=mock.Mock(side_effect=OSError("portal kapalı")))):
            self.assertTrue(self.one_run([l]))
        self.assertEqual("iyi", self.health()["durum"])
        self.one_run([l])
        self.assertEqual([MAIN, SECOND], self.claude.sent(l["id"]))

    def test_off(self):
        self.shut(MAIN, 0, 600)
        with mock.patch.object(sira, "ON", False):
            self.one_run([listing(ids(1)[0])])
        self.assertEqual(([], 1), (self.claude.cancels, len(okuyucu.load_state()["pending"])))


class Marks(Case):
    """Kadrosuz okunmuş ilanın ikinci denemesi (bağlantılı belgeler, Kariyer Kapısı) sırada kalırsa öteki sıraya aynı belgelerle gider."""

    def setUp(self):
        super().setUp()
        self.l = listing(ids(1)[0])
        rec = {"schema": 2, "id": self.l["id"], "read_at": "2026-12-29T00:00:00Z", "reading": okuyucu.READING_VERSION, "result": {"academic": False, "positions": []}}
        okuyucu.write_atomic(okuyucu.RESULTS / f"{self.l['id']}.json", json.dumps(rec))
        self.docs = [("https://x.gov.tr/ek.pdf", b"%PDF ek")]
        for name, value in (("linked_documents", lambda *_: self.docs), ("page_count", lambda _: 1), ("trimmed", lambda d, _: d),
                            ("kk_listings", lambda: ["satır"]), ("kk_match", lambda *_: {"guid": "g1"}), ("kk_text", lambda _: "Kariyer Kapısı metni")):
            p = mock.patch.object(okuyucu, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_the_second_try_goes_with_the_same_documents(self):
        self.shut(MAIN, 0, 600)
        self.one_run([self.l])
        self.assertEqual([MAIN, SECOND], self.claude.sent(self.l["id"]))
        first, second = [[len(c.get("source", {}).get("data", "")) or c["text"] for c in b["requests"][0]["params"]["messages"][0]["content"]] for b in self.claude.batches.values()]
        self.assertEqual(first, second)
        self.assertEqual(3, sum(isinstance(x, int) for x in first))      # ilan, bağlantılı belgesi, Kariyer Kapısı sayfası
        rec, meta = okuyucu.stored(self.l["id"]), okuyucu.load_state()["listings"][self.l["id"]]
        self.assertEqual((1, ["https://x.gov.tr/ek.pdf"]), (len(rec["result"]["positions"]), rec["ekler"]))
        self.assertEqual((True, "g1"), (meta["ekler_denendi"], meta["kk"]))

    def test_claude_unreachable_at_the_second_sending(self):
        """Gönderilemeyen ilanın işaretleri kalırsa ilan bir daha hiç gönderilmezdi."""
        self.shut(MAIN, 0, 600)
        real, calls = self.claude.create, []

        def create(requests):
            calls.append(1)
            if len(calls) == 2:
                raise ConnectionError("API yok")
            return real(requests)
        self.claude.messages.batches.create = create
        self.play([(self.l, 0)], 30)
        self.assertEqual(([MAIN, SECOND], ["https://x.gov.tr/ek.pdf"]), (self.claude.sent(self.l["id"]), okuyucu.stored(self.l["id"])["ekler"]))

    def test_documents_closed_at_the_second_sending(self):
        """Belgenin sitesi birkaç dakika açılmıyor: ilan belgesiz sayılıp bırakılmaz, eksik belgeyle de okunmaz."""
        self.shut(MAIN, 0, 600)
        self.docs.append(("https://x.gov.tr/ek2.pdf", b"%PDF ek2"))
        good, fewer = list(self.docs), self.docs[:1]
        with mock.patch.object(okuyucu, "linked_documents", lambda *_: [] if 5 < self.now() < 25 else fewer if self.now() < 40 and self.now() > 25 else good):
            self.play([(self.l, 0)], 90)
        rec, meta = okuyucu.stored(self.l["id"]), okuyucu.load_state()["listings"][self.l["id"]]
        self.assertEqual(([MAIN, SECOND], [u for u, _ in good]), (self.claude.sent(self.l["id"]), rec["ekler"]))
        self.assertFalse({"dondu", "belge"} & set(meta))

    def test_documents_gone_for_good(self):
        """Bir gün açılmayan belge beklenmez: eldekiyle okunur."""
        self.shut(MAIN, 0, 600)
        with mock.patch.object(okuyucu, "linked_documents", lambda *_: self.docs if self.now() < 5 else []):
            self.play([(self.l, 0)], 1600)
        self.assertEqual(2, len(self.claude.sent(self.l["id"])))
        self.assertTrue(okuyucu.stored(self.l["id"])["result"]["positions"])

    def test_a_passing_error_does_not_use_up_the_second_try(self):
        self.one_run([])
        state = okuyucu.load_state()
        okuyucu.submit(self.claude, state, [self.l], dry=False)
        bad = types.SimpleNamespace(custom_id=self.l["id"], result=types.SimpleNamespace(type="errored", error=types.SimpleNamespace(type="overloaded_error", message="")))
        with mock.patch.object(self.claude.messages.batches, "results", lambda _: iter([bad])):
            self.clock.t += 300
            okuyucu.collect(self.claude, state)
        self.assertTrue(okuyucu.postless(self.l, state))


class Trouble(Case):
    def test_all_queues_shut_the_packet_stops_moving_and_is_read_when_they_open(self):
        for m in okuyucu.QUEUES:
            self.shut(m, 0, 300)
        l = listing(ids(1)[0])
        notes = []
        waited = self.play([(l, 0)], 420, lambda: notes.append(json.loads(okuyucu.HEALTH.read_text(encoding="utf-8")).get("sira") or ""))
        self.assertEqual([MAIN, SECOND, THIRD], self.claude.sent(l["id"]))
        self.assertLess(waited[l["id"]], 320)
        self.assertEqual(1, self.paid()[l["id"]])
        self.assertTrue(any("1 ilan bir saatten uzun süredir sırada" in n for n in notes))
        self.assertEqual("iyi", self.health()["durum"])

    def test_a_cancel_that_never_ends_does_not_hold_the_listing(self):
        self.shut(MAIN, 0, 600)
        self.claude.cancel_takes = 5 * 3600
        l = listing(ids(1)[0])
        waited = self.play([(l, 0)], 90)
        self.assertLess(waited[l["id"]], 50)
        self.assertEqual([MAIN, SECOND], self.claude.sent(l["id"]))
        before = okuyucu.stored(l["id"])
        self.play([(l, 0)], 480)      # iptal sonunda biter: yeniden gönderilmez, okuma değişmez
        self.assertEqual(([MAIN, SECOND], before, []), (self.claude.sent(l["id"]), okuyucu.stored(l["id"]), okuyucu.load_state()["pending"]))
        self.assertEqual(1, self.paid()[l["id"]])

    def test_a_hanging_packet_does_not_stop_the_next_move(self):
        self.shut(MAIN, 0, 600)
        self.claude.cancel_takes = 5 * 3600
        l, m = listing(ids(1)[0]), listing(ids(1, 5)[0])
        self.play([(l, 0)], 60)
        self.claude.cancel_takes = 15
        self.shut(SECOND, 60, 600)
        waited = self.play([(l, 0), (m, 60)], 120)
        self.assertEqual([SECOND, THIRD], self.claude.sent(m["id"]))
        self.assertLess(waited[m["id"]], 20)

    def test_a_late_answer_does_not_replace_the_newer_reading(self):
        """İptali bitmeyen paketteki istek aslında modele gitmişse yanıtı sonradan gelir: parası yazılır, yeni okuma kalır."""
        l, m = listing(ids(1)[0]), listing(ids(1, 2)[0], "16 ÖĞRETİM ÜYESİ ALACAK")
        self.claude.work = 3600
        okuyucu.submit(self.claude, okuyucu.load_state(), [l, m], dry=False)
        self.claude.work = 100
        waited = self.play([(l, 0), (m, 0)], 55)
        self.assertEqual([MAIN, SECOND], self.claude.sent(l["id"]))
        self.assertEqual([MAIN, SECOND], self.claude.sent(m["id"]))
        before = [okuyucu.stored(x["id"]) for x in (l, m)]
        self.assertTrue(all(before), waited)
        spent = okuyucu.load_state()["spent"][okuyucu.month()]
        self.play([(l, 0), (m, 0)], 120)
        self.assertEqual((before, []), ([okuyucu.stored(x["id"]) for x in (l, m)], okuyucu.load_state()["pending"]))
        self.assertGreater(okuyucu.load_state()["spent"][okuyucu.month()], spent)

    def test_the_mac_closes_while_waiting(self):
        """Hangi anda kapanırsa kapansın: ilan okunur, iki kez ödenmez, tıkanan sıraya bir daha gitmez."""
        for seconds in (5, 100, 400, 590, 605, 615, 640, 700, 760):
            with self.subTest(seconds):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                self.shut(MAIN, 0, 600)
                l = listing(ids(1)[0])
                self.clock.off = self.t0 + seconds
                waited = self.play([(l, 0)], 90)
                self.assertLess(waited.get(l["id"], NEVER), 45)
                self.assertEqual((1, [MAIN, SECOND]), (self.paid()[l["id"]], self.claude.sent(l["id"])))
                self.assertEqual({}, okuyucu.load_state()["attempts"])

    def test_a_backup_that_refuses_the_packet_is_skipped(self):
        self.shut(MAIN, 0, 600)
        self.claude.refuse = {SECOND}
        l = listing(ids(1)[0])
        self.one_run([l])
        self.assertEqual([MAIN, THIRD], self.claude.sent(l["id"]))
        self.claude.refuse = {SECOND, THIRD}
        m = listing(ids(1, 5)[0])
        self.clock.t = self.t0 + 7 * 3600       # asıl sıra yeniden denenir, hâlâ tıkalı; yedeklerin ikisi de kabul etmiyor
        self.one_run([l, m])
        self.assertEqual([MAIN], self.claude.sent(m["id"])[:1])
        self.assertEqual({MAIN}, set(self.claude.sent(m["id"])))

    def test_a_rescued_packet_is_written_with_its_institution(self):
        """Bozuk durum dosyasından kurtarılan paketin ilan kaydı yoktur; kurum ve başlık portaldan gelir."""
        self.shut(MAIN, 0, 20)
        l = listing(ids(1)[0])
        self.clock.off = self.t0 + 60
        self.one_run([l])
        s = okuyucu.load_state()
        s["listings"] = {}
        okuyucu.save_state(s)
        self.play([(l, 0)], 45)
        rec = okuyucu.stored(l["id"])
        self.assertEqual((l["institution"], l["title"], l["range"]), (rec["institution"], rec["title"], rec["range"]))

    def test_the_main_queue_still_raises_its_own_errors(self):
        self.claude.refuse = {MAIN}
        with self.assertRaises(Refused):
            okuyucu.run(self.claude, okuyucu.load_state(), [listing(ids(1)[0])], 0)

    def test_a_cancel_that_cannot_be_asked_is_asked_again(self):
        self.shut(MAIN, 0, 600)
        real, calls = self.claude.cancel, []

        def cancel(bid):
            calls.append(bid)
            if len(calls) < 3:
                raise ConnectionError("ağ yok")
            return real(bid)
        self.claude.messages.batches.cancel = cancel
        l = listing(ids(1)[0])
        self.one_run([l])
        self.assertEqual((3, [MAIN, SECOND]), (len(calls), self.claude.sent(l["id"])))

    def test_chance(self):
        """Gelişigüzel tıkanmalar, uzun iptaller ve kapanan Mac: her ilan okunur, hakkı yanmaz, iptali biten hiçbir ilana iki kez ödenmez."""
        first, n = map(int, os.environ.get("TOHUM", "0,8").split(","))      # daha çoğu elle: TOHUM=100,200
        for seed in range(first, first + n):
            with self.subTest(seed):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                r = random.Random(seed)
                for m in okuyucu.QUEUES:
                    for _ in range(r.randint(0, 3)):
                        a = r.randint(0, 600)
                        self.shut(m, a, a + r.choice((5, 20, 60, 200, 400)))
                self.claude.work, self.claude.cancel_takes = r.choice((60, 100, 300, 700)), r.choice((5, 15, 60, 400, 4000))
                rows = [(listing(lid, r.choice(("5 MEMUR ALACAK", "3 ÖĞRETİM ÜYESİ ALACAK"))), r.randint(0, 600)) for lid in ids(r.randint(1, 25))]
                if r.random() < 0.5:
                    self.clock.off = self.t0 + r.randint(0, 36000)
                live = []

                def each():
                    s = okuyucu.load_state()
                    n = collections.Counter(i for p in s["pending"] for i in p["ids"])
                    self.assertLessEqual(max(n.values(), default=0), 1)      # bir ilan aynı anda iki pakette değil
                    live.append(len(s["pending"]))
                waited = self.play(rows, 1440, each)
                state = okuyucu.load_state()
                self.assertEqual({l["id"] for l, _ in rows}, set(waited))
                self.assertEqual(({}, []), (state["attempts"], state["pending"]))
                self.assertFalse([1 for m in state["listings"].values() if m.get("ak_deneme")])
                if self.claude.cancel_takes < sira.GIVE_UP * 60 and self.claude.work < sira.GIVE_UP * 60:
                    self.assertEqual({1}, set(self.paid().values()))
                self.assertLessEqual(max(self.paid().values()), len(okuyucu.QUEUES))     # her sırada iptal GIVE_UP dakikada bitmezse


def errored(kind):
    return types.SimpleNamespace(type="errored", error=types.SimpleNamespace(type=kind, message=""))


class Harmless(Case):
    """Taşınmak ilana zarar vermez: yerinde beklese okunacak olan ilan, taşındığı için okunmaz kalmaz."""
    KINDS = (("5 MEMUR ALACAK", ""), ("3 ÖĞRETİM ÜYESİ ALACAK", "akademik"))

    def answers(self, change):
        """change(model, yanıt): servisin yanıtını değiştirir."""
        real = self.claude.results

        def results(bid):
            for a in real(bid):
                yield change(self.claude.batches[bid]["model"], a) or a
        self.claude.messages.batches.results = results

    def restart(self):
        self.doCleanups()
        self.tearDown()
        self.setUp()

    def untouched(self, lid):
        s = okuyucu.load_state()
        self.assertEqual({}, s["attempts"])
        self.assertFalse({"kesildi", "ak_deneme", "ak_kesildi", "dondu", "belge"} & set(s["listings"][lid]))
        self.assertFalse(s.get("okuyamadi"))

    def test_what_a_backup_cannot_read_goes_to_the_next_queue(self):
        for title, _ in self.KINDS:
            for reason in ("schema_enforcement_failed", "max_tokens", "refusal", "bozuk", "invalid_request_error"):
                with self.subTest((title, reason)):
                    self.restart()
                    self.shut(MAIN, 0, 300)
                    l, m = listing(ids(1)[0], title), listing(ids(1, 5)[0], title)

                    def change(model, a):
                        if model == SECOND and a.custom_id == l["id"] and a.result.type == "succeeded":
                            if reason == "invalid_request_error":
                                return types.SimpleNamespace(custom_id=a.custom_id, result=errored(reason))
                            if reason == "bozuk":
                                a.result.message.content = [types.SimpleNamespace(type="text", text="{yarım")]
                            else:
                                a.result.message.stop_reason = reason
                    self.answers(change)
                    waited = self.play([(l, 0), (m, 0)], 60)
                    self.assertEqual(([MAIN, SECOND, THIRD], [MAIN, SECOND]), (self.claude.sent(l["id"]), self.claude.sent(m["id"])))
                    self.assertLess(waited[l["id"]], 20)
                    self.untouched(l["id"])

    def test_what_no_backup_can_read_waits_in_the_main_queue(self):
        for title, kind in self.KINDS:
            with self.subTest(title):
                self.restart()
                self.shut(MAIN, 0, 300)
                l = listing(ids(1)[0], title)

                def change(model, a):
                    if model != MAIN and a.result.type == "succeeded":
                        a.result.message.stop_reason = "schema_enforcement_failed"
                self.answers(change)
                waited = self.play([(l, 0)], 290)
                p = okuyucu.load_state()["pending"][0]
                self.assertEqual((MAIN, [], None), (p["model"], p.get("yol"), p.get("iptal")))
                self.assertEqual("okunuyor", akademik.status(l, okuyucu.load_state()) if kind else okuyucu.ai_status(l, okuyucu.load_state()))
                waited = self.play([(l, 0)], 330)
                self.assertEqual([MAIN, SECOND, THIRD, MAIN], self.claude.sent(l["id"]))
                self.assertTrue(waited)
                self.untouched(l["id"])

    def test_one_backup_cannot_read_it_and_the_others_are_shut(self):
        """Okuyamamış model çıkış yolu sayılmaz: ilan tıkalı iki sıra arasında gidip gelmez."""
        for title, _ in self.KINDS:
            with self.subTest(title):
                self.restart()
                self.shut(MAIN, 0, 780)
                self.shut(THIRD, 0, 780)
                l = listing(ids(1)[0], title)

                def change(model, a):
                    if model == SECOND and a.result.type == "succeeded":
                        a.result.message.stop_reason = "max_tokens"
                self.answers(change)
                waited = self.play([(l, 0)], 1000)
                self.assertEqual([MAIN, SECOND, THIRD], self.claude.sent(l["id"]))
                self.assertLess(waited[l["id"]], 800)
                self.untouched(l["id"])

    def test_every_queue_is_slow_for_hours(self):
        """Her sıra 7 saatte yanıtlıyor: dinlenme süresi (REST) biten sıra, bekleyen paketi yerinden oynatmaz."""
        real = self.claude.start
        self.claude.start = lambda model, lid: real(model, lid) + 7 * 3600      # yanıt değil sıra uzun: iptal edilen sona döner
        l = listing(ids(1)[0])
        waited = self.play([(l, 0)], 1000)
        self.assertEqual([MAIN, SECOND, THIRD], self.claude.sent(l["id"]))
        self.assertLess(waited[l["id"]], 8 * 60)

    def test_a_queue_that_answers_again_is_open_again(self):
        self.shut(MAIN, 0, 60)
        a, b, c = (listing(i) for i in ids(3))
        self.play([(a, 0), (b, 400)], 420)
        self.assertEqual(([MAIN, SECOND], [MAIN], {}), (self.claude.sent(a["id"]), self.claude.sent(b["id"]), okuyucu.load_state()["sira"]))
        self.shut(MAIN, 420, 900)
        self.shut(SECOND, 420, 900)
        self.play([(a, 0), (b, 0), (c, 420)], 460)
        self.assertEqual([MAIN, SECOND, THIRD], self.claude.sent(c["id"]))

    def test_nothing_is_cancelled_when_the_months_limit_is_full(self):
        self.shut(MAIN, 0, 300)
        l = listing(ids(1)[0])
        self.clock.off = self.t0 + 60
        self.one_run([l])
        s = okuyucu.load_state()
        s["spent"][okuyucu.month()] = okuyucu.MONTHLY_LIMIT_USD
        okuyucu.save_state(s)
        self.play([(l, 0)], 330)
        self.assertEqual(([], [MAIN]), (self.claude.cancels, self.claude.sent(l["id"])))
        self.assertTrue(okuyucu.stored(l["id"]))

    def test_the_main_models_own_failures_still_count(self):
        def change(model, a):
            a.result.message.stop_reason = "max_tokens"
        self.answers(change)
        l = listing(ids(1)[0])
        self.play([(l, 0)], 120)
        self.assertEqual(([MAIN] * okuyucu.MAX_CUTS, "okunmayacak"), (self.claude.sent(l["id"]), okuyucu.ai_status(l, okuyucu.load_state())))

    def test_a_closed_backup_rests(self):
        """Model hesabımıza kapanmış: paket kabul edilir ama her istek hatayla döner."""
        for title, _ in self.KINDS:
            with self.subTest(title):
                self.restart()
                self.shut(MAIN, 0, 300)
                self.claude.messages.create = mock.Mock(side_effect=Refused("model yok"))
                self.answers(lambda model, a: types.SimpleNamespace(custom_id=a.custom_id, result=errored("not_found_error")) if model == SECOND else None)
                l, m = listing(ids(1)[0], title), listing(ids(1, 5)[0], title)
                self.play([(l, 0), (m, 60)], 90)
                self.assertEqual(([MAIN, SECOND, THIRD], [THIRD]), (self.claude.sent(l["id"]), self.claude.sent(m["id"])))
                self.untouched(l["id"])

    def test_the_accounts_own_trouble_does_not_shut_the_backups(self):
        """Kredi bitince her model 400 verir: yarım saat sonra kredi yüklenince yedek sıralar 6 saat kapalı kalmaz."""
        self.shut(MAIN, 0, 780)
        a, b = listing(ids(1)[0]), listing(ids(1, 5)[0])
        self.play([(a, 0)], 30)
        self.claude.refuse = set(okuyucu.QUEUES)
        for _ in range(2):
            s = okuyucu.load_state()
            with self.assertRaises(Refused):
                okuyucu.run(self.claude, s, [a, b], 12)
            okuyucu.save_state(s)       # okuyucu.main böyle yapar
        self.claude.refuse = set()
        self.one_run([a, b])
        self.assertEqual([SECOND], self.claude.sent(b["id"]))

    def test_a_cancel_whose_answer_is_lost(self):
        self.shut(MAIN, 0, 600)
        real, calls = self.claude.cancel, []

        def cancel(bid):
            calls.append(bid)
            real(bid)
            raise ConnectionError("bağlantı koptu")
        self.claude.messages.batches.cancel = cancel
        l = listing(ids(1)[0])
        self.one_run([l])
        self.assertEqual((1, [MAIN, SECOND], "iyi"), (len(calls), self.claude.sent(l["id"]), self.health()["durum"]))
        self.assertEqual(0, okuyucu.load_state()["saglik"].get("hatali", 0))

    def test_health_recovers_while_a_cancel_hangs(self):
        self.shut(MAIN, 0, 600)
        self.claude.cancel_takes = 5 * 3600
        l = listing(ids(1)[0])
        self.play([(l, 0)], 60)
        s = okuyucu.load_state()
        self.assertEqual([[]], [p["ids"] for p in s["pending"]])
        for _ in range(okuyucu.FAILS_TO_ALERT):
            okuyucu.health(s, False, "portal açılmadı")
        okuyucu.save_state(s)
        self.one_run([l])
        self.assertEqual("iyi", self.health()["durum"])

    def test_the_portal_does_not_give_the_pdf_again_for_an_hour(self):
        for (title, _), body in zip(self.KINDS, (OSError("HTTP 500"), b"<html>bakim</html>")):
            with self.subTest(title):
                self.restart()
                self.shut(MAIN, 0, 300)
                l, real = listing(ids(1)[0], title), okuyucu.opener()

                def fetch(url, timeout=0):
                    if url != okuyucu.BASE and 5 < self.now() < 80:
                        if isinstance(body, Exception):
                            raise body
                        return types.SimpleNamespace(read=lambda: body)
                    return real.open(url, timeout=timeout)
                with mock.patch.object(okuyucu, "opener", lambda: types.SimpleNamespace(open=fetch)):
                    waited = self.play([(l, 0)], 120)
                self.assertEqual([MAIN, SECOND], self.claude.sent(l["id"]))
                self.assertLess(waited[l["id"]], 95)
                self.untouched(l["id"])


class Requests(unittest.TestCase):
    def test_the_main_request_is_untouched_and_the_backup_thinks_as_much(self):
        p = okuyucu.request_params(b"%PDF", "KURUM", "5 MEMUR ALACAK")
        self.assertIs(p, okuyucu.for_queue(p, MAIN))
        self.assertNotIn("effort", p["output_config"])
        for m in (SECOND, THIRD):
            q = okuyucu.for_queue(p, m)
            self.assertEqual((m, "high", p["output_config"]["format"]), (q["model"], q["output_config"]["effort"], q["output_config"]["format"]))
            self.assertEqual({k: v for k, v in p.items() if k not in ("model", "output_config")}, {k: v for k, v in q.items() if k not in ("model", "output_config")})

    def test_the_last_text_is_the_answer(self):
        part = lambda t, x="": types.SimpleNamespace(type=t, text=x)
        self.assertEqual("{}", okuyucu.text_of(types.SimpleNamespace(content=[part("thinking"), part("text", "Okuyorum"), part("text", "{}")])))
        with self.assertRaises(ValueError):
            okuyucu.text_of(types.SimpleNamespace(content=[part("thinking")]))

    def test_unreadable_times_and_states(self):
        self.assertEqual(NEVER, sira.minutes(None))
        self.assertEqual(NEVER, sira.minutes("2026-12-30T00:00:00"))
        self.assertEqual(MAIN, sira.choose({"sira": "bozuk"}, okuyucu.QUEUES))
        self.assertEqual("", sira.report({"pending": []}, okuyucu.QUEUES))


class Unusable(Case):
    def test_an_answer_outside_the_schema_is_not_a_reading(self):
        """Sonnet 5.6'da yanıt şemaya uydurulamazsa istek yine "succeeded" döner; içindeki yarım liste okuma sayılmaz."""
        for title, kind in (("5 MEMUR ALACAK", "attempts"), ("3 ÖĞRETİM ÜYESİ ALACAK", "ak_deneme")):
            l = listing(ids(1)[0], title)
            real = self.claude.results

            def results(bid):
                for a in real(bid):
                    a.result.message.stop_reason = "schema_enforcement_failed"
                    yield a
            with mock.patch.object(self.claude.messages.batches, "results", results):
                self.one_run([l])
            s = okuyucu.load_state()
            self.assertIsNone(okuyucu.stored(l["id"]))
            self.assertEqual(1, s["attempts"].get(l["id"]) if kind == "attempts" else s["listings"][l["id"]][kind])


if __name__ == "__main__":
    unittest.main()
