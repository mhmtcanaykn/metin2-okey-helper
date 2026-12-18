"""Hızlı solver (s6400 dp7) ve helper ile bağlantısı."""
import os
import random
import sys
import tempfile
import unittest
from concurrent.futures import Future
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import kayit
import oneri
import ozet_oyunlar
import solver


def state(deck_left, seed):
    cards = list(solver.DECK)
    random.Random(seed).shuffle(cards)
    return cards[:5], cards[5:24 - deck_left], cards[24 - deck_left:]


def legal(move, field):
    if move[0] == "discard":
        return move[1] in field
    return set(move[1]) <= set(field) and solver.score(move[1]) > 0


@unittest.skipUnless(solver.fast_engine(), "numba yok")
class FastTest(unittest.TestCase):
    def test_settings(self):
        self.assertEqual((solver.FAST_SIMS, solver.EXACT_K, solver.W_GOLD, solver.W_SILVER), (6400, 7, 1200.0, 120.0))
        self.assertTrue(kayit.solver_version().startswith("s6400 dp7 w1200/120 #"))

    def test_legal_moves_and_chances(self):
        for left in (19, 14, 10, 8, 7, 6, 3, 1, 0):
            for weights in (None, (1200.0, 400.0)):
                field, seen, _ = state(left, left)
                a = oneri.advise(field, seen, 100, weights, random.Random(1))
                if a.move is None:
                    self.assertEqual(left, 0)
                    continue
                with self.subTest(deste=left, mod=weights):
                    self.assertTrue(legal(a.move, field))
                    self.assertTrue(0 <= a.gold <= a.silver <= 1 and a.mean >= 100)

    def test_python_rollouts_not_used_before_endgame(self):
        field, seen, _ = state(15, 3)
        with mock.patch.object(solver, "_rollout_mask", side_effect=AssertionError):
            oneri.advise(field, seen, 0)

    def test_chances_match_python_simulation(self):
        """Hızlı motorun şansları, aynı politikanın saf Python simülasyonuyla uyuşur."""
        field, _, _ = state(19, 8)
        f = solver._cards_to_mask(field[:4])
        r = oneri.FULL ^ solver._cards_to_mask(field)
        mean, gold, silver = solver.fast_engine().outcomes(f, r, 50, 20000, 5)
        with mock.patch.object(oneri, "SAMPLES", 3000):
            m2, g2, s2 = oneri._stats([50 + t for t in oneri._sample(f, r, random.Random(2))])
        self.assertAlmostEqual(mean, m2, delta=6)
        self.assertAlmostEqual(gold, g2, delta=0.03)
        self.assertAlmostEqual(silver, s2, delta=0.05)

    def test_works_without_numba(self):
        field, seen, _ = state(12, 4)
        with mock.patch.object(solver, "_FAST_ENGINE", False), mock.patch.object(solver, "LIVE_SIMS", 60):
            a = oneri.advise(field, seen, 0, None, random.Random(1))
            self.assertTrue(legal(a.move, field))
            self.assertIsNotNone(a.gold)
            self.assertTrue(kayit.solver_version().startswith("s60 "))


class UnsureTest(unittest.TestCase):
    def test_unsure_games_are_left_out(self):
        rows = [dict(tarih_saat=f"2026-12-16 08:{m}:00", puan=p, tamamlandi="evet", bitis=b, cozucu="s", mod="Dengeli", sayac_uyari=0)
                for m, p, b in ((22, 240, "bitti; puan belirsiz"), (30, 300, "bitti"), (40, 400, "bitti"))]
        with tempfile.TemporaryDirectory() as d:
            for r in rows:
                kayit.Recorder._append(os.path.join(d, "oyun_kaydi.csv"), r)
            games = kayit.read_games(d)
            self.assertEqual([g["belirsiz"] for g in games], [True, False, False])
            t = "\n".join(ozet_oyunlar.report(games))
            self.assertIn("tamamlanan: 2", t)
            self.assertIn("Puanı belirsiz: 1 oyun", t)
            self.assertRegex(t, r"Hepsi +2 +350")
            with mock.patch.object(kayit.time, "strftime", return_value="2026-12-16"):
                log = kayit.GameLog(kayit.Recorder(d, version="x"))
            self.assertTrue(log.today.startswith("Bugün: 2 oyun · ort. 350"), log.today)


class VersionTest(unittest.TestCase):
    def test_version_comes_from_worker(self):
        f = Future()
        f.set_result("s6400 dp7")
        self.assertEqual(kayit.Recorder(demo=True, version=f)._version(), "s6400 dp7")
        bad = Future()
        bad.set_exception(RuntimeError())
        self.assertEqual(kayit.Recorder(demo=True, version=bad)._version(), "?")


if __name__ == "__main__":
    unittest.main()
