"""Madde 7-8 testleri: çerçeveler, şans, bugün satırı, şüpheli kareler, modlar, gerekçe, analiz, duraklatma."""
import os
import random
import sys
import tempfile
import unittest
from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest import mock

import cv2
import numpy as np


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ekran
import helper
import kayit
import oneri
import oracle
import overlay
import solver
import test_locate
import vision
from test_helper import C, done, fast


def now_submit(fn, *a):
    f = Future()
    try:
        f.set_result(fn(*a))
    except Exception as e:
        f.set_exception(e)
    return f


def feed(eng, cards, count):
    slots = [vision.parse_card(x) for x in cards.split()]
    for _ in range(helper.STABLE_READS):
        view = eng.tick(NS(slots=slots, count=count))
    return view


class FrameTest(test_locate.LocateTest):
    """Gerçek oyun karesi üstüne çerçeve çizilince okuma ve pencere bulma bozulmamalı."""

    def source(self, img):
        lv = ekran.Source(self.cfg, self.dir, test_locate.FakeScreen(img), suspects=ekran.Suspects(os.path.join(self.dir, "s")))
        lv.SEARCH_EVERY = 0
        return lv

    def draw(self, img, rects, color):
        bgr = tuple(int(color[i:i + 2], 16) for i in (5, 3, 1))
        for x, y, w, h in map(overlay.outline, rects):
            img[y:y + overlay.FRAME_WIDTH, x:x + w] = bgr
            img[y + h - overlay.FRAME_WIDTH:y + h, x:x + w] = bgr
            img[y:y + h, x:x + overlay.FRAME_WIDTH] = bgr
            img[y:y + h, x + w - overlay.FRAME_WIDTH:x + w] = bgr

    def test_frames_do_not_disturb_reading(self):
        at = (700, 400)
        for view in (helper.View("", "play", cards=tuple(test_locate.CARDS[:3])), helper.View("", "play", cards=tuple(test_locate.CARDS)),
                     helper.View("", "discard", cards=(test_locate.CARDS[4],)), helper.View("", "deck")):
            src = self.source(test_locate.desktop(at))
            clean = src.read()
            rects, color = overlay.marks(view, clean.slots, src.layout())
            self.assertEqual(len(rects), len(view.cards) or 1)
            self.draw(src.screen.img, rects, color)
            for s in (src, self.source(src.screen.img)):        # yerinde doğrulama ve baştan arama
                framed = s.read()
                self.assertEqual((framed.found, framed.slots, framed.count), (True, clean.slots, clean.count), view)
                for a, b in zip(framed.scores, clean.scores):
                    self.assertAlmostEqual(a, b, places=6)

    def test_frames_follow_window(self):
        src = self.source(test_locate.desktop((100, 100)))
        view = helper.View("", "discard", cards=(test_locate.CARDS[0],))
        for at in ((100, 100), (900, 640)):
            src.screen.img = test_locate.desktop(at)
            r = src.read()
            self.assertEqual(overlay.marks(view, r.slots, src.layout())[0], [[at[0] + 12, at[1] + 12, 34, 48]])
        src.screen.img = test_locate.desktop()
        r = src.read()
        self.assertEqual(overlay.marks(view, r.slots, src.layout()), ([], None))

    def test_no_frame_for_info(self):
        for kind in ("info", "wait"):
            self.assertEqual(overlay.marks(helper.View("", kind), test_locate.CARDS, self.cfg), ([], None))


# Üst sınıfın testleri test_locate.py'de zaten koşuyor
for name in [n for n in dir(test_locate.LocateTest) if n.startswith("test_")]:
    setattr(FrameTest, name, None)


class SuspectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 0.0
        self.s = ekran.Suspects(os.path.join(tmp.name, "supheli"), clock=lambda: self.now)

    def check(self, slots, scores, count=19):
        self.s.check(test_locate.GAME, vision.Reading(slots, count, scores), test_locate.LOCAL)
        return sorted(os.listdir(self.s.dir)) if os.path.exists(self.s.dir) else []

    def test_rules(self):
        good = ([*test_locate.CARDS], [.98] * 5)
        self.assertEqual(self.check(*good) + self.check(*good), [])
        bad = ([(2, "Y"), "?", (8, "R"), (5, "R"), None], [.98, .4, .85, .98, 0])
        self.assertEqual(self.check(*bad, None), [])            # tek kare: animasyon olabilir
        files = self.check(*bad, None)
        self.assertEqual([f.split("_", 1)[1] for f in files], ["sayac_0.00_okunamadi.png", "slot2_0.40_taninmadi.png", "slot3_0.85_8K.png"])
        self.assertEqual(vision.imread(os.path.join(self.s.dir, files[1])).shape, (60, 46, 3))
        self.assertEqual(len(self.check(*bad, None)), 3)        # yinelenen kaydedilmez
        self.now += ekran.AGAIN_S
        with mock.patch("ekran.time.strftime", return_value="20990101-000000"):
            self.assertEqual(len(self.check(*bad, None)), 6)

    def test_limit(self):
        os.makedirs(self.s.dir)
        for i in range(ekran.LIMIT + 5):
            open(os.path.join(self.s.dir, f"2020{i:04d}_slot1_0.85_6K.png"), "w").close()
        keep = os.path.join(self.s.dir, "notlarim.txt")
        open(keep, "w").close()
        bad = (["?"] + [None] * 4, [.5] * 5)
        self.check(*bad)
        files = self.check(*bad)
        self.assertEqual(len(files), ekran.LIMIT + 1)
        self.assertTrue(os.path.exists(keep))
        self.assertNotIn("20200000_slot1_0.85_6K.png", files)


class ModeTest(unittest.TestCase):
    def test_cycle_and_weights(self):
        calls = []

        def submit(f, s, p, w):
            calls.append(w)
            return done(("discard", (1, "B")))
        e = helper.Engine(submit)
        feed(e, "6K 7S 8K 1M 2S", 19)
        e.next_mode()
        self.assertEqual(feed(e, "6K 7S 8K 1M 2S", 19).text, "AT: 1M")
        self.assertEqual(calls, [None, (1200.0, 400.0)])
        feed(e, "6K 7S 8K - 2S", 19)
        self.assertEqual(e.summary()["mod"], "Dengeli+Güvenli")
        e.next_mode()
        self.assertEqual(e.mode, 0)

    def test_mode_change_while_playing_triple(self):
        e = helper.Engine(fast)
        text = feed(e, "6K 7K 8K 1M 2S", 19).text
        feed(e, "- 7K 8K 1M 2S", 19)
        e.next_mode()
        self.assertEqual(feed(e, "- 7K 8K 1M 2S", 19).text, text)

    def test_default_weights_equal_solver(self):
        """Parametreyle verilen 1200/120, solver.py'nin kendi ayarıyla aynı hamleyi vermeli."""
        rng = random.Random(8)
        with mock.patch.object(solver, "LIVE_SIMS", 60):
            for nr in (19, 12, 7, 4, 0):
                d = rng.sample(solver.DECK, 5 + nr)
                seen = [c for c in solver.DECK if c not in d]
                a, b = (oneri.advise(d[:5], seen, 200, w, random.Random(1)).move for w in (None, (solver.W_GOLD, solver.W_SILVER)))
                self.assertEqual(a, b)


class AdviceTextTest(unittest.TestCase):
    def test_why(self):
        w = oneri.explain
        self.assertEqual(w(C("6K 7K 8K 1M 2S"), [], ("play", C("6K 7K 8K"))), "+100: bu kartlarla daha yüksek üçlü kalmadı")
        self.assertIn("+100 için 8K", w(C("6K 7K 8M 1M 2S"), [], ("play", C("6K 7K 8M"))))
        self.assertEqual(w(C("6K 7K 1M 2S 4M"), [], ("discard", (1, "B"))),
                         "1M en az işe yarayan kart; 6K 7K tutuluyor (8K gelirse +100)")
        gone = [c for c in solver.DECK if c[0] in (1, 2, 3) and c != (1, "B")]
        self.assertIn("1M ile yapılacak üçlü kalmadı", w(C("1M 6K 7S 8M 4S"), gone, ("discard", (1, "B"))))

    def test_why_never_fails_and_is_short(self):
        rng = random.Random(1)
        for _ in range(300):
            nr = rng.randint(0, 19)
            d = rng.sample(solver.DECK, 5 + nr)
            field, seen = d[:5], [c for c in solver.DECK if c not in d]
            m = solver.best_move(field, seen, sims=0, exact_k=0)
            if m:
                self.assertTrue(5 < len(oneri.explain(field, seen, m)) < 95)

    def test_chance_shown(self):
        e = helper.Engine(fast)
        self.assertEqual(feed(e, "6K 7K 8K 1M 2S", 19).chance, "Altın şansı: %10 · Gümüş: %60")
        self.assertEqual(feed(e, "- - - 1M 2S", 19).chance, "")
        self.assertEqual([helper.percent(p) for p in (0, .004, .04, .996, 1)], ["%0", "<%1", "%4", ">%99", "%100"])

    def test_chance_without_simulation(self):
        """Çözücü 6-7-8'i simülasyonsuz oynatınca da şans gösterilmeli."""
        a = oneri.advise(C("6K 7K 8K 1M 2S"), [], 0)
        self.assertEqual(a.move[0], "play")
        self.assertTrue(0 < a.gold < a.silver < 1 and 250 < a.mean < 400, a)


class LogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def log(self, submit=now_submit):
        return kayit.GameLog(kayit.Recorder(self.dir, version="t"), submit)

    def test_analysis_and_today(self):
        log = self.log()
        self.assertEqual(log.today, "Bugün: henüz biten oyun yok")
        scores = []
        for seed in (1, 2, 3):
            real, _ = helper.play_demo(seed, fast, out=lambda *_: None, save=log)
            scores.append(real)
            row = next(r for r in kayit.read_games(self.dir) if r["puan"] == real)
            self.assertGreaterEqual(int(row["en_yuksek"]), real)
            self.assertEqual(log.note, f"En fazla {row['en_yuksek']} alınabilirdi, sen {real} aldın")
        self.assertEqual(self.log().today, kayit.today_text(scores))        # program yeniden açıldı
        self.assertEqual(kayit.today_text([410, 350, 300, 200]), "Bugün: 4 oyun · ort. 315 · altın 1 · gümüş 2")

    def test_best_possible_matches_oracle(self):
        deck = oracle.generate_decks(1, 5)[0]
        self.assertEqual(kayit.best_possible([solver._IDX_TO_CARD[i] for i in deck]), oracle.solve_deck(deck)[0])

    def game(self, e):
        feed(e, "6K 7K 8K 1M 2S", 19)
        feed(e, "- - - 1M 2S", 19)
        e.close("F10")
        return kayit.read_games(self.dir)[0]

    def test_incomplete_order(self):
        self.assertEqual(self.game(helper.Engine(fast, self.log()))["en_yuksek"], "sira eksik")

    def test_analysis_failure_still_saves(self):
        def broken(fn, *a):
            f = Future()
            f.set_exception(RuntimeError("x"))
            return f
        real, _ = helper.play_demo(4, fast, out=lambda *_: None, save=self.log(broken))
        self.assertEqual([(g["puan"], g["en_yuksek"]) for g in kayit.read_games(self.dir)], [(real, "hata")])

    def test_write_error_is_reported(self):
        log = self.log()
        with mock.patch.object(log.recorder, "save", side_effect=OSError("disk")):
            helper.play_demo(4, fast, out=lambda *_: None, save=log)
        self.assertIn("disk", log.error)


class MissedCardTest(unittest.TestCase):
    """Desteden gelen kart ekran oturmadan (0,6 sn) oynanırsa kaybolmamalı. 16.12.2026 oyun 1 ve 2'den."""

    def engine(self, left, base_score=90):
        now = [0.0]
        e = helper.Engine(fast, clock=lambda: now[0])
        e.now = now
        e.state.seen = set(solver.DECK) - set(C(left))
        e.state.base_score = base_score
        return e

    def fresh(self):
        now = [0.0]
        e = helper.Engine(fast, clock=lambda: now[0])
        e.now = now
        return e

    def reads(self, e, cards, count, n, score=None):
        slots, view = [vision.parse_card(x) for x in cards.split()], None
        for _ in range(n):
            e.now[0] += helper.POLL_MS / 1000
            view = e.tick(NS(slots=slots, count=count, score=score))
        return view

    def test_card_seen_0_3_to_0_5_s_then_played(self):
        for n in (1, 2, 3, 4):                  # 0,15 - 0,6 sn
            for steps in (["3S - - - -"], ["3S - 7M - 8M", "3S - - - 8M", "3S - - - -"]):     # birden / kart kart
                with self.subTest(okuma=n, adim=len(steps)):
                    e = self.engine("5S 6S 7M 7S 8M 3S 6M")
                    self.reads(e, "5S 6S 7M 7S 8M", 2, 4)
                    self.reads(e, "- - 7M - 8M", 2, 4)
                    self.reads(e, "3S 6M 7M - 8M", 0, n)
                    for s in steps[:-1]:
                        self.reads(e, s, 0, 1)
                    v = self.reads(e, steps[-1], 0, 4)
                    self.assertEqual((e.state.score, e.state.expected_deck), (280, 0))
                    self.assertNotIn("tutmuyor", v.warning)
                    self.assertEqual([a for _, acts in e.state.turns for a in acts if a[0] == "play"], [("play", tuple(C("5S 6S 7S")))])
                    self.assertEqual(e.state.pending_actions, [("play", tuple(C("6M 7M 8M")))])
                    self.assertEqual(e.missed, C("6M") if n < 4 else [])
                    self.assertEqual(sorted(c for g in e.state.drawn for c in g), sorted(C("5S 6S 7M 7S 8M 3S 6M")))

    def test_first_card_already_on_table(self):
        """Oyun 2: saha oturduğunda 6M çoktan masadaydı ve ara karelerde de hiç yakalanmadı."""
        for frames in (0, 2):
            e = self.engine("5K 6K 7M 7K 8M 2K 6M", 130)
            self.reads(e, "5K 6K 7M 7K 8M", 2, 4)
            self.reads(e, "- - 7M - 8M", 2, 4)
            self.reads(e, "2K 6M 7M - 8M", 0, frames)
            self.reads(e, "2K - 7M - 8M", 0, 4)
            self.reads(e, "2K - - - 8M", 0, 4)
            self.reads(e, "2K - - - -", 0, 4, 320)
            self.assertEqual((e.state.score, e.summary()["puan"], e.missed), (320, 320, C("6M")))
            self.assertEqual(e.final["puan"], 320)

    def test_middle_of_game(self):
        """Yeni gelen kart hemen atılıp yeniden desteye basılırsa."""
        e = self.fresh()
        self.reads(e, "1K 4S 6M 8K 2S", 19, 4)
        self.reads(e, "- 4S 6M 8K 2S", 19, 4)
        self.reads(e, "1S 4S 6M 8K 2S", 18, 2)
        self.reads(e, "- 4S 6M 8K 2S", 18, 1)
        v = self.reads(e, "3M 4S 6M 8K 2S", 17, 4)
        self.assertEqual((e.state.seen, e.state.expected_deck, e.state.score), (set(C("1K 1S")), 17, 0))
        self.assertEqual(v.warning, "Hızlı oynanan kart hesaba katıldı: 1S")
        self.assertEqual(e.state.drawn[1:], [C("1S"), C("3M")])

    def test_single_misread_frame_is_not_counted(self):
        """Ara karede yanlış okunan kart, sayaç kaçan kart göstermiyorsa hesaba katılmaz."""
        e = self.fresh()
        self.reads(e, "1K 4S 6M 8K 2S", 19, 4)
        self.reads(e, "- 4S 6M 8K 2S", 19, 4)
        self.reads(e, "3S 4S 6M 8K 2S", 18, 1)
        self.reads(e, "3M 4S 6M 8K 2S", 18, 4)
        self.assertEqual((e.state.seen, e.missed), (set(C("1K")), []))

    def test_misread_counter_zero_does_not_swallow_deck(self):
        e = self.fresh()
        self.reads(e, "1K 4S 6M 8K 2S", 19, 4)
        self.reads(e, "- 4S 6M 8K 2S", 19, 4)
        self.reads(e, "3M 4S 6M 8K 2S", 0, 4)
        self.assertEqual((e.state.seen, e.missed), (set(C("1K")), []))


class GameScoreTest(MissedCardTest):
    def test_game_score_wins(self):
        e = self.fresh()
        self.reads(e, "1K 4S 6M 8K 2S", 19, 4, 0)
        v = self.reads(e, "1K 4S 6M 8K 2S", 19, 10, 100)
        self.assertEqual(e.state.score, 0)                              # henüz SCORE_S dolmadı
        v = self.reads(e, "1K 4S 6M 8K 2S", 19, 12, 100)
        self.assertEqual((e.state.score, v.warning), (100, "Puan düzeltildi: oyunda 100, programda 0"))
        self.assertEqual(e.key[2], 100)                                 # öneri yeni puanla hesaplandı
        self.assertTrue(v.info.startswith("Puan 100"))

    def test_lagging_box_after_play_is_not_an_error(self):
        e = self.fresh()
        self.reads(e, "6K 7K 8K 1M 2S", 19, 4, 0)
        self.reads(e, "- - - 1M 2S", 19, 30, 0)
        self.assertEqual((e.state.score, e.score_fixes), (100, []))
        self.reads(e, "4S 5M 8M 1M 2S", 16, 20, 100)
        self.assertEqual((e.state.score, e.score_fixes), (100, []))

    def test_last_move_missed_then_window_resets(self):
        """Kart bulunamasa bile kayda oyundaki puan girer; kapanışta kutunun 0 olması puanı bozmaz."""
        saved = []
        e = self.engine("5S 6S 7M 7S 8M 3S 6M")
        e.save = saved.append
        self.reads(e, "5S 6S 7M 7S 8M", 2, 4, 90)
        self.reads(e, "- - 7M - 8M", 2, 4, 180)
        self.reads(e, "3S - - - -", None, 6, 280)       # sayaç da okunamadı: 6M bulunamaz
        self.assertEqual((e.state.score, e.missed), (180, []))
        self.reads(e, "- - - - -", 24, 4, 0)
        self.assertEqual([(g["puan"], g["program_puani"], g["oyun_puani"]) for g in saved], [(280, 180, 280)])

    def test_finished_game_is_corrected(self):
        saved = []
        e = self.engine("6K 7K 8K 1M 4S", 200)
        e.save = saved.append
        self.reads(e, "6K 7K 8K 1M 4S", 0, 4, 250)
        self.reads(e, "- - - 1M 4S", 0, 60, 350)        # program baştan 50 eksik biliyordu
        self.assertEqual([(g["puan"], g["puan_duzeltmeleri"]) for g in saved], [(350, [(300, 350)])])

    def test_demo_score_box_never_needs_fixing(self):
        for seed in range(30):
            with mock.patch.object(helper.Engine, "_notify", side_effect=AssertionError):
                helper.play_demo(seed, fast, out=lambda *_: None)


for name in [n for n in dir(MissedCardTest) if n.startswith("test_")]:
    setattr(GameScoreTest, name, None)


class NewGameTest(unittest.TestCase):
    """16.12: öğretilmemiş 3, sayacı (13 -> 19) yanlış okutup oyunu sıfırlıyordu."""

    def setUp(self):
        self.saved = []
        self.e = helper.Engine(fast, self.saved.append)
        feed(self.e, "1K 4S 6M 8K 2S", 19)
        feed(self.e, "- 4S 6M 8K 2S", 19)
        feed(self.e, "3M 4S 6M 8K 2S", 18)

    def tick(self, cards, count, score=None):
        slots = [vision.parse_card(x) for x in cards.split()]
        for _ in range(helper.STABLE_READS):
            v = self.e.tick(NS(slots=slots, count=count, score=score))
        return v

    def test_counter_alone_never_resets(self):
        feed(self.e, "- 4S 6M 8K 2S", 18)
        v = feed(self.e, "5M 4S 6M 8K 2S", 19)          # gerçekte 17, 19 okundu
        self.assertEqual((self.saved, self.e.state.seen), ([], set(C("1K 3M"))))
        self.assertIn("Kalan kart tutmuyor (ekran 19, hesap 17)", v.warning)
        self.assertTrue(v.text.startswith(("AT", "OYNA")))
        self.assertEqual(self.e.deck_left, 17)
        feed(self.e, "5M 4S 6M 8K 2S", 24)
        feed(self.e, "5M 4S 6M 8K -", 24)
        self.assertEqual((self.saved, self.e.state.seen), ([], set(C("1K 3M"))))
        self.assertEqual(feed(self.e, "5M 4S 6M 8K 7K", 16).warning, "")

    def test_real_new_games(self):
        for cards, count, score in (("1K 5M 6S 7K 8S", 19, None),       # çıkmış kart geri geldi
                                    ("5M 5S 7M 7S 7K", 19, None),       # sahanın tamamı değişti
                                    ("- - - - -", 24, None),            # saha boş, deste dolu
                                    ("1K 3M 7M 7S 5K", 19, 0)):
            with self.subTest(cards):
                self.setUp()
                self.tick(cards, count, score)
                self.assertEqual((len(self.saved), self.e.state.seen), (1, set()))

    def test_score_box_zero_is_second_evidence(self):
        self.e.state.base_score = 60
        self.tick("3M 4S 5K 7M 7S", 19, 0)
        self.assertEqual(len(self.saved), 1)

    def test_one_misread_card_without_counter_does_not_reset(self):
        feed(self.e, "- 4S 6M 8K 2S", 18)
        feed(self.e, "5M 4S 6M 8K 2S", 17)
        feed(self.e, "5M 4S 6M 8K -", 17)
        v = feed(self.e, "5M 4S 6M 8K 1K", None)        # 1K çoktan çıkmıştı
        self.assertEqual((self.saved, v.text), ([], "OKUMA ÇELİŞKİSİ"))


class ScoreBoxTest(unittest.TestCase):
    def setUp(self):
        d = os.path.join(ROOT, "templates")
        self.digits = vision.Vision(test_locate.LOCAL, d).digits

    def draw(self, value):
        """Gerçek karedeki Puan kutusuna, oyunun rakam şekilleriyle (gerçekteki gibi 7 piksel yükseklik) sayı yazar."""
        img = test_locate.GAME.copy()
        img[227:240, 190:274] = 0
        glyphs = []
        for ch in str(value):
            t = next(t for d, t in self.digits if d == int(ch))
            cols = np.flatnonzero(t.max(0) > 127)
            t = t[:, cols[0]:cols[-1] + 1]
            glyphs.append(cv2.resize(t, (max(1, round(t.shape[1] * 7 / 32)), 7), interpolation=cv2.INTER_AREA))
        x = 232 - sum(g.shape[1] + 2 for g in glyphs) // 2
        for g in glyphs:
            img[231:238, x:x + g.shape[1]] = g[..., None]
            x += g.shape[1] + 2
        return img

    def test_real_frame(self):
        self.assertEqual(ekran.read_score(test_locate.GAME, test_locate.LOCAL, self.digits), 0)

    @unittest.skipUnless(len({p.split("_")[1] for p in os.listdir(os.path.join(ROOT, "templates")) if p.startswith("rakam")}) == 10, "eksik rakam")
    def test_all_scores(self):
        for v in range(0, 610, 10):
            self.assertEqual(ekran.read_score(self.draw(v), test_locate.LOCAL, self.digits), v)

    def test_rejected(self):
        for v in (5, 123, 990):
            self.assertIsNone(ekran.read_score(self.draw(v), test_locate.LOCAL, self.digits))
        dark = test_locate.GAME.copy()
        dark[220:245, 180:280] = 0
        self.assertIsNone(ekran.read_score(dark, test_locate.LOCAL, self.digits))
        self.assertIsNone(ekran.read_score(test_locate.GAME[:200], test_locate.LOCAL, self.digits))

    def test_live_source_reports_score(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = dict(vision.shifted(test_locate.LOCAL, 800, 300), anchors=vision.save_anchors(test_locate.GAME, test_locate.LOCAL, tmp.name))
        for d, t in self.digits:
            vision.imwrite(os.path.join(tmp.name, f"rakam_{d}_{len(os.listdir(tmp.name)):02d}.png"), cv2.cvtColor(t, cv2.COLOR_GRAY2BGR))
        for at in ((800, 300), (50, 700)):
            s = ekran.Source(cfg, tmp.name, test_locate.FakeScreen(test_locate.desktop(at, self.draw(270))), suspects=ekran.Suspects(tmp.name + "/s"))
            self.assertEqual(s.read().score, 270)


class PauseTest(unittest.TestCase):
    def test_pause_and_resume(self):
        now = [0.0]
        e = helper.Engine(fast, clock=lambda: now[0])
        before = feed(e, "6K 7K 8K 1M 2S", 19)
        lost = vision.Reading([None] * 5, found=False)
        self.assertEqual((e.tick(lost).text, e.poll_ms), ("Okey penceresi bulunamadı", helper.POLL_MS))
        now[0] += 5
        self.assertEqual((e.tick(lost).text, e.poll_ms), ("Okey penceresi bulunamadı", helper.LOST_POLL_MS))
        now[0] += helper.PAUSE_S
        self.assertEqual(e.tick(lost).text, "DURAKLATILDI")
        after = feed(e, "6K 7K 8K 1M 2S", 19)
        self.assertEqual((after.text, after.table, e.poll_ms), (before.text, (frozenset(C("6K 7K 8K 1M 2S")), frozenset()), helper.POLL_MS))


if __name__ == "__main__":
    unittest.main()
