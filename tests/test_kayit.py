"""Oyun kaydı ve öneri istatistikleri testleri."""
import itertools
import json
import os
import random
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper
import kayit
import oneri
import ozet_oyunlar
import solver
import vision
from test_helper import C, fast


class AdviceTest(unittest.TestCase):
    def test_same_move_as_solver(self):
        rng = random.Random(5)
        with mock.patch.object(solver, "LIVE_SIMS", 60), mock.patch.object(solver, "EXACT_K", 4):
            for nr in (19, 14, 9, 6, 4, 3, 1, 0):
                for cur in (0, 210, 330, 410):
                    d = rng.sample(solver.DECK, 5 + nr)
                    field, seen = d[:5], [c for c in solver.DECK if c not in d]
                    a = oneri.advise(field, seen, cur, rng=random.Random(1))
                    self.assertEqual(a.move, solver.best_move(field, seen, current_score=cur, rng=random.Random(1)))
                    if a.mean is not None:
                        self.assertGreaterEqual(a.mean, cur)
                        self.assertTrue(0 <= a.gold <= a.silver <= 1)
                        self.assertTrue(cur < 400 or a.gold == 1)

    def test_endgame_is_exact(self):
        """Kesin şanslar, DP hamleleriyle tüm kart sıralarını oynayarak bulunanla aynı olmalı."""
        rng = random.Random(2)
        for nr in (0, 1, 3):
            d = rng.sample(solver.DECK, 5 + nr)
            field, rest, seen = d[:5], d[5:], [c for c in solver.DECK if c not in d]
            totals = []
            for order in itertools.permutations(rest):
                f, deck, gone, total = list(field), list(order), list(seen), 310
                while f:
                    m = solver.best_move(f, gone, current_score=total)
                    if m is None:
                        break
                    what = m[1] if m[0] == "play" else [m[1]]
                    total += solver.score(what) if m[0] == "play" else 0
                    f = [c for c in f if c not in what]
                    gone += what
                    while len(f) < 5 and deck:
                        f.append(deck.pop(0))
                totals.append(total)
            a = oneri.advise(field, seen, 310)
            for got, want in zip((a.mean, a.gold, a.silver), oneri._stats(totals)):
                self.assertAlmostEqual(got, want, places=6)

    def test_solver_restored(self):
        before = solver._rollout_mask
        with mock.patch.object(solver, "best_move", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            oneri.advise(C("1M 2M 3M 4K 5S"), [], 0)
        self.assertIs(solver._rollout_mask, before)


class RecordTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.rec = kayit.Recorder(self.dir, version="test")
        self.now = 0.0
        self.e = helper.Engine(fast, self.rec.save, clock=lambda: self.now)

    def feed(self, cards, count):
        slots = [vision.parse_card(x) for x in cards.split()]
        for _ in range(helper.STABLE_READS):
            view = self.e.tick(NS(slots=slots, count=count))
        return view

    def games(self):
        return kayit.read_games(self.dir)

    def test_demo_games_are_recorded(self):
        reals = []
        for seed in range(15):
            reals.append(helper.play_demo(seed, fast, out=lambda *_: None, save=self.rec.save)[0])
        games = self.games()
        self.assertEqual(sorted(reals), sorted(g["puan"] for g in games))
        for g in games:
            self.assertEqual((g["tamamlandi"], g["sayac_uyari"], g["cozucu"], g["bitis"]), (True, "0", "test", "bitti"))
            with open(os.path.join(self.dir, "oyun_kayitlari", g["gunluk"]), encoding="utf-8") as fp:
                log = json.load(fp)
            self.assertEqual(sorted(c for x in log["cekilis_sirasi"] for c in x.split()), sorted(map(helper.text, solver.DECK)))
            self.assertEqual(sum(len(t["yapilan"]) for t in log["turlar"]), int(g["hamle"]))
            self.assertTrue(all(t["oneriler"] for t in log["turlar"]))

    def test_interrupted_and_untouched(self):
        self.feed("6K 7K 8K 1M 2S", 19)
        self.e.new_game()                       # hiç hamle yok: kayıt yok
        self.assertEqual(self.games(), [])
        self.feed("6K 7K 8K 1M 2S", 19)
        self.feed("- - - 1M 2S", 19)
        self.e.close("F10")
        self.e.close("çıkış")                   # ikinci kez yazmaz
        self.assertEqual([(r["puan"], r["tamamlandi"], r["bitis"], r["hamle"], r["kalan_kart"]) for r in self.games()],
                         [(100, False, "F10", "1", "19")])

    def test_new_game_saves_previous(self):
        self.feed("6K 7K 8K 1M 2S", 19)
        self.feed("6K 7K 8K - 2S", 19)
        self.feed("6K 7K 8K 3S 2S", 18)
        self.feed("1M 2M 3M 4M 5M", 19)
        self.assertEqual([(r["puan"], r["bitis"], r["hamle"], r["kalan_kart"]) for r in self.games()],
                         [(0, "erken", "1", "18")])
        self.assertEqual((self.e.saved, self.e.state.turns), (False, []))

    def finish(self):
        """Son 5 kart: üçlü oynanır, geriye oynanamayan 2 kart kalır."""
        self.e.state.seen = set(solver.DECK) - set(C("6K 7K 8K 1M 4S"))
        self.e.state.base_score = 200
        self.feed("6K 7K 8K 1M 4S", 0)
        return self.feed("- - - 1M 4S", 0)

    def test_finished_after_delay_once(self):
        self.assertTrue(self.finish().text.startswith("BİTİR"))
        self.assertEqual(self.games(), [])
        self.now += helper.FINISH_S
        self.feed("- - - 1M 4S", 0)
        self.feed("- - - - -", 0)
        self.feed("- - - - -", 24)
        self.assertEqual([(r["puan"], r["tamamlandi"], r["bitis"], r["hamle"]) for r in self.games()],
                         [(300, True, "bitti", "1")])

    def test_cards_cleared_by_finish_button_are_not_moves(self):
        self.finish()
        self.feed("- - - - -", 0)               # Bitir'e basıldı, kalan kartlar silindi
        self.feed("- - - - -", 24)
        self.assertEqual([(r["puan"], r["hamle"], r["tamamlandi"]) for r in self.games()], [(300, "1", True)])

    def test_warnings_counted(self):
        self.feed("6K 7K 8K 1M 2S", 12)
        self.feed("6K 7K 8K 1M 2S", 11)
        for _ in range(5):
            self.e.tick(NS(slots=C("6K 7K 8K 1M") + ["?"], count=11))
        self.assertEqual(self.e.warned, [2, 1])

    def test_save_failure_does_not_stop(self):
        def broken(game):
            raise OSError("disk dolu")
        self.e.save = broken
        self.feed("6K 7K 8K 1M 2S", 19)
        self.feed("- - - 1M 2S", 19)
        v = self.feed("3M 4M 5M 3S 4S", 19)
        self.assertIn("disk dolu", v.warning)
        self.assertTrue(v.text.startswith(("OYNA", "AT")))

    def test_summary_bug_does_not_stop(self):
        with mock.patch.object(helper.Engine, "summary", side_effect=KeyError("x")):
            self.feed("6K 7K 8K 1M 2S", 19)
            self.feed("- - - 1M 2S", 19)
            v = self.feed("1M 2M 3M 4M 5M", 19)
            self.assertTrue(v.text.startswith(("OYNA", "AT")))
            self.e.close("F10")

    def test_locked_csv_goes_to_extra_file(self):
        original = kayit.Recorder._append

        def locked(path, row):
            if path == self.rec.csv:
                raise PermissionError
            original(path, row)
        self.feed("6K 7K 8K 1M 2S", 19)
        self.feed("- - - 1M 2S", 19)
        with mock.patch.object(kayit.Recorder, "_append", staticmethod(locked)):
            self.e.close("F9")
        self.assertEqual([r["puan"] for r in self.games()], [100])

    def test_report(self):
        def g(p, done=True, v="s400"):
            return dict(puan=p, tamamlandi=done, cozucu=v, mod="", sayac_uyari="0")
        t = "\n".join(ozet_oyunlar.report([g(300), g(420), g(50, False), g(280, v="s6400")]))
        for part in ("Kayıtlı oyun: 4", "tamamlanan: 3", "333", "67", "s6400", "≈322"):
            self.assertIn(part, t)
        self.assertIn("Henüz", "\n".join(ozet_oyunlar.report([])))

    def test_version_text(self):
        self.assertRegex(kayit.solver_version(), r"^s\d+ dp\d w1200/120 #[0-9a-f]{6}$")


if __name__ == "__main__":
    unittest.main()
