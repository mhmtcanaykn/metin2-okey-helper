"""helper.py testleri: kart takibi, puan, öneri metinleri ve görüntüden öneriye uçtan uca oyun.
python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from concurrent.futures import Future
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper
import solver
from oneri import Advice
import test_vision
import vision


def C(s):
    return [vision.parse_card(x) for x in s.split()]


def fast(field, seen, score, weights=None):
    """Aynı süreçte, az simülasyonla çözen sahte havuz."""
    f = Future()
    f.set_result(Advice(solver.best_move(field, seen, sims=0, current_score=score, exact_k=3), score, 0.1, 0.7))
    return f


def done(move):
    f = Future()
    f.set_result(Advice(move))
    return f


class StateTest(unittest.TestCase):
    def setUp(self):
        self.s = helper.GameState()
        self.s.update(C("1M 6K 7K 8K 2S"), 19)

    def test_play_then_refill(self):
        for left in ("1M 7K 8K 2S", "1M 8K 2S", "1M 2S"):
            self.s.update(C(left), 19)
        self.assertEqual((self.s.score, self.s.expected_deck), (100, 19))
        self.s.update(C("1M 2S 3M 4M 5M"), 16)
        self.assertEqual((self.s.score, self.s.seen, self.s.expected_deck), (100, set(C("6K 7K 8K")), 16))

    def test_card_taken_back(self):
        self.s.update(C("1M 7K 8K 2S"), 19)
        self.s.update(C("1M 6K 7K 8K 2S"), 19)
        self.assertEqual((self.s.all_seen, self.s.score), (set(), 0))

    def test_discard(self):
        self.s.update(C("6K 7K 8K 2S"), 19)
        self.s.update(C("6K 7K 8K 2S 3S"), 18)
        self.assertEqual((self.s.seen, self.s.score), (set(C("1M")), 0))

    def test_discard_and_play_without_refill(self):
        for left in ("6K 7K 8K 2S", "7K 8K 2S", "8K 2S", "2S"):
            self.s.update(C(left), 19)
        self.assertEqual((self.s.score, len(self.s.all_seen)), (100, 4))

    def test_misread_is_rolled_back(self):
        self.s.update(C("1M 6K 7K 8K 3S"), 19 - 1)      # 2S bir an 3S okundu
        self.assertEqual(self.s.seen, set(C("2S")))
        self.s.update(C("1M 6K 7K 8K 2S"), None)
        self.assertEqual((self.s.seen, self.s.score), (set(), 0))

    def test_new_game_detected(self):
        self.s.update(C("6K 7K 8K 2S"), 19)
        self.s.update(C("6K 7K 8K 2S 3S"), 18)
        self.assertEqual(self.s.update(C("1M 2M 3M 4M 5M"), 19), "new_game")
        self.assertEqual((self.s.seen, self.s.score), (set(), 0))

    def test_conflict(self):
        self.s.update(C("6K 7K 8K 2S"), 19)
        self.s.update(C("6K 7K 8K 2S 3S"), 18)
        self.s.update(C("7K 8K 2S 3S 4S"), 17)
        self.assertEqual(self.s.update(C("1M 8K 5S 6S 4M"), 12), "conflict")


class EngineTest(unittest.TestCase):
    def feed(self, eng, cards, count):
        slots = [vision.parse_card(x) or ("?" if x == "?" else None) for x in cards.split()]
        for _ in range(helper.STABLE_READS):
            view = eng.tick(NS(slots=slots, count=count))
        return view

    def test_messages(self):
        e = helper.Engine(fast)
        self.assertEqual(self.feed(e, "- - - - -", 24).text, "DESTEYE TIKLA")
        self.assertEqual(self.feed(e, "6K 7K 8K 1M 2S", 19).text, "OYNA: 6K 7K 8K (+100)")
        self.assertEqual(self.feed(e, "- 7K 8K 1M 2S", 19).text, "OYNA: 6K 7K 8K (+100)")   # masaya konuyor
        v = self.feed(e, "- - - 1M 2S", 19)
        self.assertEqual((v.text, v.info), ("DESTEYE TIKLA", "Puan 100 | Deste 19 | Görülen 3"))
        self.assertTrue(self.feed(e, "4S 5M 8M 1M 2S", 16).text.startswith("AT: "))

    def test_warnings(self):
        e = helper.Engine(fast)
        self.assertIn("Kalan kart tutmuyor", self.feed(e, "6K 7K 8K 1M 2S", 12).warning)
        self.assertIn("Slot 2 tanınmadı", self.feed(e, "6K ? 8K 1M 2S", 19).warning)
        self.assertIn("Aynı kart", self.feed(e, "6K 6K 8K 1M 2S", 19).warning)
        self.assertEqual(self.feed(e, "6K 7K 8K 1M 2S", None).warning, "")      # sayaç okunamıyorsa uyarma

    def raw(self, eng, cards, count, n=1):
        """Ekran oturmadan önceki n kare."""
        for _ in range(n):
            view = eng.tick(NS(slots=[vision.parse_card(x) for x in cards.split()], count=count))
        return view

    def test_wait_shown_at_once(self):
        e = helper.Engine(lambda f, s, p, *a: done(("discard", (1, "B"))))
        self.assertEqual(self.feed(e, "6K 7S 8K 1M 2S", 19).text, "AT: 1M")
        self.assertEqual(self.raw(e, "6K 7S 8K - 2S", 19).text, "✓ ATILDI, BEKLE")
        self.assertEqual(self.raw(e, "6K 7S 8K - 2S", 19, 3).text, "DESTEYE TIKLA")
        self.assertEqual(self.raw(e, "6K 7S 8K 4M 2S", 18).text, "KART GELİYOR, BEKLE")
        self.assertEqual(self.raw(e, "6K 7S 8K 4M 2S", 18, 3).text, "AT: 1M")

    def test_wait_for_play(self):
        e = helper.Engine(fast)
        play = self.feed(e, "6K 7K 8K 1M 2S", 19).text
        self.assertEqual(self.raw(e, "- 7K 8K 1M 2S", 19).text, play)           # ilk kart masada: devam et
        self.assertEqual(self.raw(e, "- - - 1M 2S", 19).text, "✓ OYNANDI, BEKLE")
        self.assertEqual(self.raw(e, "6K 7K 8K 1M 2S", 19).text, play)          # geri alındı

    def test_old_suggestion_hidden_when_cards_change(self):
        """Atma ve deste tıklaması iki okuma arasında olduysa eski öneri en geç ikinci karede kalkar."""
        e = helper.Engine(fast)
        self.feed(e, "1K 4S 6M 8K 2S", 19)
        self.assertEqual(self.raw(e, "1K 4S 6M 8K 5S", 18, 2).text, "KART GELİYOR, BEKLE")

    def test_double_discard(self):
        now = [0.0]
        e = helper.Engine(lambda f, s, p, *a: done(("discard", (1, "B"))), clock=lambda: now[0])
        self.feed(e, "6K 7S 8K 1M 2S", 19)
        v = self.feed(e, "6K 7S 8K - -", 19)
        self.assertEqual((v.text, v.warning), ("DESTEYE TIKLA", "2 kart atıldı: 1M 2S"))
        self.assertEqual((e.state.all_seen, e.state.score, e.state.expected_deck), (set(C("1M 2S")), 0, 19))
        v = self.feed(e, "6K 7S 8K 3M 4M", 17)
        self.assertEqual((e.state.seen, v.info), (set(C("1M 2S")), "Puan 0 | Deste 17 | Görülen 2"))
        self.assertEqual(e.state.turns[0][1], [("discard", ((1, "B"),)), ("discard", ((2, "Y"),))])
        now[0] += helper.NOTICE_S
        self.assertEqual(self.feed(e, "6K 7S 8K 3M 4M", 17).warning, "")

    def test_double_discard_and_refill_between_reads(self):
        e = helper.Engine(fast)
        self.feed(e, "6K 7S 8K 1M 2S", 19)
        v = self.feed(e, "6K 7S 8K 3M 4M", 17)
        self.assertEqual((e.state.seen, e.state.score, v.warning), (set(C("1M 2S")), 0, "2 kart atıldı: 1M 2S"))

    def test_play_gives_no_discard_notice(self):
        e = helper.Engine(fast)
        self.feed(e, "6K 7K 8K 1M 2S", 19)
        self.assertEqual(self.feed(e, "- - 8K 1M 2S", 19).warning, "")      # iki kart masada
        self.assertEqual(self.feed(e, "- - - 1M 2S", 19).warning, "")
        self.assertEqual(e.state.score, 100)

    def test_triple_plus_extra_discard(self):
        """Deste bitince: önce 5K atılır, sonra 6K 7K 8K oynanır. 5-6-7 (90) değil 6-7-8 (100) sayılmalı."""
        s = helper.GameState()
        s.update(C("5K 6K 7K 8K 1S"), 0)
        s.update(C("6K 7K 8K 1S"), 0)
        s.update(C("1S"), 0)
        self.assertEqual((s.score, s.pending_actions[0]), (100, ("discard", ((5, "R"),))))
        s = helper.GameState()                                  # 8K atıldı, kalan 5-6-7 oynandı
        s.update(C("5K 6K 7K 8K 1S"), 0)
        s.update(C("5K 6K 7K 1S"), 0)
        s.update(C("1S"), 0)
        self.assertEqual((s.score, s.pending_actions[0]), (solver.score(C("5K 6K 7K")), ("discard", ((8, "R"),))))

    def test_single_glitch_frame_is_ignored(self):
        e = helper.Engine(fast)
        a = self.feed(e, "6K 7K 8K 1M 2S", 19)
        b = e.tick(NS(slots=C("6K 7K 8K 1M 3S"), count=19))
        self.assertEqual((a.text, e.state.all_seen), (b.text, set()))

    def test_solver_error_is_shown(self):
        f = Future()
        f.set_exception(RuntimeError("x"))
        v = self.feed(helper.Engine(lambda *a: f), "6K 7K 8K 1M 2S", 19)
        self.assertEqual(v.text, "HATA")

    def test_demo_games(self):
        for seed in range(40):
            real, tracked = helper.play_demo(seed, fast, out=lambda *_: None)
            self.assertEqual(real, tracked, seed)
            self.assertGreater(real, 0)


class EndToEndTest(unittest.TestCase):
    def test_game_through_images(self):
        """Her adım görüntüye çizilir, Vision okur, Engine önerir; sonuç gerçek oyunla tutmalı."""
        with tempfile.TemporaryDirectory() as d:
            vt = test_vision.VisionTest()
            vt.tmp = NS(name=d)
            v = vt.trained()

            class ImageGame(helper.DemoGame):
                def read(self):
                    img, _ = test_vision.screen(self.slots, len(self.deck), noise=5, shift=(1, -2), seed=len(self.deck))
                    r = v.read(img)
                    assert r.slots == self.slots and r.count == len(self.deck), (r, self.slots, len(self.deck))
                    return r

            original, helper.DemoGame = helper.DemoGame, ImageGame
            try:
                for seed in range(5):
                    real, tracked = helper.play_demo(seed, fast, out=lambda *_: None)
                    self.assertEqual(real, tracked)
            finally:
                helper.DemoGame = original


class SafetyTest(unittest.TestCase):
    def test_no_input_sending(self):
        """Programın hiçbir dosyası tıklama/tuş gönderen bir çağrı içermemeli."""
        banned = ("pyautogui", "pynput", "pydirectinput", "SendInput", "mouse_event", "keybd_event", "SetCursorPos",
                  "PostMessage", "SendMessage", "keyboard.press", "keyboard.send", "keyboard.write",
                  "keyboard.release", "suppress=True")
        for name in ("vision.py", "calibrate.py", "overlay.py", "helper.py", "solver.py", "oneri.py",
                     "kayit.py", "ozet_oyunlar.py", "ekran.py", "oracle.py", "solver_fast.py", "arayuz.py", "uygulama.py", "sihirbaz.py", "kalibrasyon.py", "ayarlar.py", "yollar.py", "vision.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as fp:
                src = fp.read()
            for b in banned:
                self.assertNotIn(b, src, name)


if __name__ == "__main__":
    unittest.main()
