"""Aşama 3: bitirebilirsin, istenen kartlar, erken biten oyun, panel."""
import os
import random
import sys
import tempfile
import tkinter as tk
import unittest
from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arayuz
import helper
import kayit
import oneri
import ozet_oyunlar
import solver
import vision

C = lambda s: [vision.parse_card(x) for x in s.split()]


def done(value):
    f = Future()
    f.set_exception(value) if isinstance(value, Exception) else f.set_result(value)
    return f


def engine(advice, saved=None, wish=None, clock=None):
    return helper.Engine(lambda *a: done(advice), saved.append if saved is not None else None, **({"clock": clock} if clock else {}), wish=wish)


def feed(e, cards, count, n=helper.STABLE_READS):
    for _ in range(n):
        v = e.tick(NS(slots=[vision.parse_card(x) for x in cards.split()], count=count, score=None))
    return v


class FinishTest(unittest.TestCase):
    def test_rule(self):
        h = oneri.finish_hint
        self.assertIn("Gümüşe ulaşılamaz", h(100, 0.0, 0.0, True))
        self.assertIn("Gümüş garanti (320), 400 artık mümkün değil", h(320, 0.0, 1.0, True))
        self.assertIn("neredeyse imkânsız", h(320, 0.0, 1.0, False, 4000))
        self.assertIn("Altın garanti", h(400, 1.0, 1.0))
        for args in ((200, 0.0, 1.0, True),         # gümüş garanti ama üçlü daha oynanmadı: bitirmek erken olur
                     (200, 0.0, 0.2, True), (320, 0.01, 1.0, True), (320, 0.0, 1.0, False, 200), (0, None, None, True)):
            self.assertEqual(h(*args), "", args)

    def test_shown_after_play_and_before_move(self):
        e = engine(oneri.Advice(("play", C("6K 7K 8K")), 300, 0.0, 1.0, "", True))
        e.state.base_score = 220
        self.assertEqual(feed(e, "6K 7K 8K 1M 2S", 10).finish, "")        # 300, ancak üçlü oynanınca
        v = feed(e, "- - - 1M 2S", 10)
        self.assertEqual((v.text, v.finish[:20]), ("DESTEYE TIKLA", "Gümüş garanti (320),"))

    def test_not_shown_if_advice_not_followed(self):
        e = engine(oneri.Advice(("discard", C("1M")[0]), 100, 0.0, 0.0, "", True))
        self.assertTrue(feed(e, "6K 7K 8K 1M 2S", 10).finish)
        self.assertEqual(feed(e, "6K 7K 8K 1M -", 10).finish, "")         # başka kart atıldı: şanslar bilinmiyor


class WishTest(unittest.TestCase):
    def test_completing_card_is_wanted(self):
        field, seen = C("6K 7K 1M 3S 5M"), C("2M 4S 8M 1S 2K")
        w = oneri.wishes(field, seen, 0, ("discard", C("1M")[0]))
        if w is None:
            self.skipTest("numba yok")
        best = {x.card: x for x in w.cards}
        self.assertIn(C("8K")[0], best)
        self.assertEqual((sorted(best[C("8K")[0]].triple), best[C("8K")[0]].points), (C("6K 7K 8K"), 100))
        self.assertEqual(w.draws, 1)
        self.assertTrue(0 < w.useful < 1 and len(w.cards) <= 3)
        self.assertFalse({x.card for x in w.cards} & set(field + seen))

    def test_exact_endgame_agrees_with_advice(self):
        """Son kartlarda: gelecek kartların şans ortalaması, önerinin kendi şansıdır."""
        for seed in range(6):
            cards = list(solver.DECK)
            random.Random(seed).shuffle(cards)
            field, seen = cards[:5], cards[5:20]
            a = oneri.advise(field, seen, 220)
            if a.move[0] != "discard":
                continue
            f = solver._cards_to_mask([c for c in field if c != a.move[1]])
            r = solver._cards_to_mask(cards[20:])
            got = [oneri._if_drawn(f, r, 220, 1 << i, 0, {}, None) for i in range(24) if r >> i & 1]
            self.assertAlmostEqual(sum(g[1] for g in got) / len(got), a.gold)
            self.assertAlmostEqual(sum(g[2] for g in got) / len(got), a.silver)

    def test_nothing_without_deck(self):
        self.assertIsNone(oneri.wishes(C("6K 7K 1M 3S 5M"), [c for c in solver.DECK if c not in C("6K 7K 1M 3S 5M")], 0, ("discard", C("1M")[0])))

    def test_engine_shows_and_survives_errors(self):
        a = oneri.Advice(("discard", C("1M")[0]), 100, 0.1, 0.5, "", True)
        w = oneri.Wishes([oneri.Wish(C("8M")[0], (), 0, 0.2, 0.6)], 0.4)
        self.assertEqual(feed(engine(a, wish=lambda *x: done(w)), "6K 7K 8K 1M 2S", 10).wishes, w)
        for bad in (lambda *x: done(ValueError("x")), mock.Mock(side_effect=RuntimeError)):
            v = feed(engine(a, wish=bad), "6K 7K 8K 1M 2S", 10)
            self.assertEqual((v.text, v.wishes), ("AT: 1M", None))


class EarlyTest(unittest.TestCase):
    def game(self, reason="yeni", finish=False):
        saved = []
        e = engine(oneri.Advice(("discard", C("1M")[0]), 100, 0.0, 0.0 if finish else 0.5, "", True), saved)
        feed(e, "6K 7K 8K 1M 2S", 19)
        feed(e, "6K 7K 8K - 2S", 19)
        if reason == "yeni":
            feed(e, "3M 5M 5S 7M 7S", 19)
        else:
            e.close(reason)
        return saved[0]["bitis"]

    def test_reasons(self):
        self.assertEqual(self.game(), "erken")
        self.assertEqual(self.game("F10"), "F10")               # oyun sürüyor olabilir
        self.assertEqual(self.game("F10", finish=True), "erken")

    def test_counter_zero_with_many_cards_left_is_early(self):
        saved, now = [], [0.0]
        e = engine(oneri.Advice(("discard", C("1M")[0]), 100, 0.0, 0.5, "", True), saved, clock=lambda: now[0])
        feed(e, "6K 7K 8K 1M 2S", 19)
        feed(e, "6K 7K 8K - 2S", 19)
        for _ in range(60):
            now[0] += 0.15
            feed(e, "- - - - -", 0, 1)
        self.assertEqual([(g["bitis"], g["tamamlandi"], g["kalan_kart"]) for g in saved], [("erken", False, 19)])

    def test_statistics(self):
        def row(m, p, b, left=0, done="evet"):
            return dict(tarih_saat=f"2026-12-16 08:{m}:00", puan=p, tamamlandi=done, bitis=b, kalan_kart=left, cozucu="s", mod="Dengeli", sayac_uyari=0)
        rows = [row(10, 300, "bitti"), row(11, 420, "bitti"), row(12, 310, "erken", 4, "hayir"), row(13, 30, "yeni oyun", 9, "hayir"), row(14, 90, "F10", 9, "hayir")]
        with tempfile.TemporaryDirectory() as d:
            for r in rows:
                kayit.Recorder._append(os.path.join(d, "oyun_kaydi.csv"), r)
            games = kayit.read_games(d)
            self.assertEqual([g["erken"] for g in games], [False, False, True, True, False])
            t = "\n".join(ozet_oyunlar.report(games))
            self.assertIn("erken bitirilen: 2", t)
            self.assertIn("(4 oyun, erken bitirilenler dahil): altın 1 · gümüş 2 · bronz 1", t)
            self.assertRegex(t, r"Hepsi +2 +360")
            with mock.patch.object(kayit.time, "strftime", return_value="2026-12-16"):
                self.assertEqual(kayit.GameLog(kayit.Recorder(d, version="x")).today, "Bugün: 4 oyun (2 erken) · ort. 360 · altın 1 · gümüş 2")


def views():
    table = (frozenset(C("6K 7K 8K 1M 2S")), frozenset(C("3M")))
    w = oneri.Wishes([oneri.Wish(C("7M")[0], tuple(C("5M 6M 7M")), 90, 0.2, 0.9)], 0.3)
    kw = dict(table=table, gold=0.1, silver=0.6, score=90, deck=14)
    return [helper.View("OYNA: 6K 7K 8K (+100)", "play", "", "", tuple(C("6K 7K 8K")), why="x", gain=100, wishes=w, **kw),
            helper.View("AT: 2S", "discard", "", "uyarı", tuple(C("2S")), why="x", wishes=w, **kw),
            helper.View("AT: 2S", "discard", "", "", tuple(C("2S")), finish="Gümüş garanti (320).", **kw),
            helper.View("✓ ATILDI, BEKLE", "wait", **kw), helper.View("KART GELİYOR, BEKLE", "wait", **kw), helper.View("DESTEYE TIKLA", "deck", **kw),
            helper.View("BİTİR (hamle kalmadı)", "info", **kw), helper.View("OYUN BİTTİ", extra="En fazla 400", **kw),
            helper.View("HESAPLANIYOR...", **kw), helper.View("Okey penceresi bulunamadı"), helper.View("EKRAN OKUNAMADI", warning="hata")]


class ModelTest(unittest.TestCase):
    def test_states(self):
        ms = [arayuz.model(v, "Bugün", "Dengeli") for v in views()]
        self.assertEqual([(m["kind"], m["label"]) for m in ms], [
            ("play", "OYNA"), ("discard", "AT"), ("finish", "BİTİR"), ("wait", "✓ ATILDI"), ("wait", "KART GELİYOR"), ("deck", "DESTEYE TIKLA"),
            ("finish", "BİTİR"), ("info", "OYUN BİTTİ"), ("info", "HESAPLANIYOR..."), ("info", "Okey penceresi bulunamadı"), ("info", "EKRAN OKUNAMADI")])
        self.assertEqual((ms[0]["gain"], ms[0]["cards"], ms[0]["useful"]), ("+100", C("6K 7K 8K"), "Sıradaki kart işe yarar: %30"))
        self.assertEqual(ms[0]["rows"], [(C("7M")[0], "5M 6M 7M +90", "%10→%20", "%60→%90")])
        self.assertEqual(ms[0]["wanted"], {C("7M")[0]})
        self.assertEqual(ms[2]["reason"], "Gümüş garanti (320). Devam edersen: AT 2S")

    def test_settings(self):
        off = dict(tablo=False, istenen=False, bitir=False)
        m = arayuz.model(views()[2], settings=off)
        self.assertEqual((m["kind"], m["table"], m["show_wishes"]), ("discard", None, False))
        self.assertEqual(arayuz.model(views()[0], settings=off)["wanted"], frozenset())


class PanelTest(unittest.TestCase):
    def setUp(self):
        try:
            self.p = arayuz.Panel(pos=(-5000, -5000))
        except tk.TclError:
            self.skipTest("ekran yok")
        self.addCleanup(self.p.root.destroy)

    def test_draws_every_state_in_both_sizes(self):
        for _ in range(2):
            for v in views():
                self.p.show(v, "Bugün: 1 oyun", "Dengeli")
                self.p.root.update_idletasks()
                self.assertEqual(self.p.error, "")
            self.p.toggle_compact()

    def test_panel_error_falls_back_to_plain_window(self):
        with mock.patch.object(self.p, "_draw", side_effect=ValueError("bozuk")):
            for v in views():
                self.p.show(v, "Bugün: 1 oyun", "Dengeli")
                self.p.root.update_idletasks()
        self.assertIn("bozuk", self.p.error)
        self.assertEqual(self.p.plain.lines["text"].cget("text"), "EKRAN OKUNAMADI")
        self.p.toggle_compact()


if __name__ == "__main__":
    unittest.main()
