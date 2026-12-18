"""vision.py / calibrate.py testleri: wiki_kartlar.png'deki kartlardan sahte oyun ekranları.
python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import calibrate
import vision

WIKI = vision.imread(os.path.join(ROOT, "tests", "wiki_kartlar.png"))
CARD = (51, 67)
COLS = {"B": 632, "Y": 688, "R": 744}       # "Aynı Sayılar" tablosu
COUNTER = [520, 60, 52, 30]


def wiki_rect(n, c):
    return [COLS[c], round(458 + 70.3 * (n - 1)), *CARD]


DECK = [(n, c) for n in range(1, 9) for c in "BRY"]
CARDS = {k: vision.crop(WIKI, wiki_rect(*k)) for k in DECK}


def screen(cards, count=None, scale=1.0, shift=(0, 0), gain=1.0, noise=0, seed=0, bg=(38, 46, 58)):
    """5 slotlu sahte ekran; None = boş slot. (görüntü, config)"""
    rng = np.random.default_rng(seed)
    img = np.full((240, 640, 3), bg, np.uint8)
    w, h = round(CARD[0] * scale), round(CARD[1] * scale)
    slots = [[40 + i * (w + 12), 60, w, h] for i in range(5)]
    for (x, y, _, _), c in zip(slots, cards):
        cv2.rectangle(img, (x - 2, y - 2), (x + w + 1, y + h + 1), (70, 90, 110), 1)
        if c:
            x, y = x + shift[0], y + shift[1]
            img[y:y + h, x:x + w] = cv2.resize(CARDS[c], (w, h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    if count is not None:
        cv2.putText(img, str(count), (COUNTER[0] + 8, COUNTER[1] + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (230, 235, 240), 2, cv2.LINE_AA)
    f = img * gain + (rng.normal(0, noise, img.shape) if noise else 0)
    return np.clip(f, 0, 255).astype(np.uint8), {"slots": slots, "counter": COUNTER}


class VisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def trained(self, scale=1.0, colors="B"):
        """Yalnızca 8 sayı (tek renkten) ve sayaç rakamları öğretilmiş Vision."""
        _, cfg = screen([None] * 5, scale=scale)
        v = vision.Vision(cfg, self.tmp.name)
        for n in range(1, 9):
            img, _ = screen([(n, colors[n % len(colors)])], scale=scale)
            v.learn_card(img, cfg["slots"][0], n)
        for k in (19, 18, 17, 16, 15, 14, 13, 12, 10):
            self.assertTrue(v.learn_count(screen([], k)[0], k))
        return v

    def check_all(self, v, **kw):
        worst = 1.0
        for i in range(0, 24, 4):
            cards = DECK[i:i + 4] + [None]
            r = v.read(screen(cards, 24 - i, seed=i, **kw)[0])
            self.assertEqual(r.slots, cards, (kw, r.scores))
            self.assertEqual(r.count, 24 - i, kw)
            worst = min(worst, *r.scores[:4])
        return worst

    def test_24_cards_from_8_numbers(self):
        for colors in ("B", "R", "Y", "BRY"):
            with self.subTest(colors=colors), tempfile.TemporaryDirectory() as d:
                self.tmp.name, old = d, self.tmp.name
                self.check_all(self.trained(colors=colors))
                self.tmp.name = old

    def test_shift_brightness_noise(self):
        v = self.trained()
        for kw in (dict(shift=(3, -3)), dict(shift=(-4, 4)), dict(gain=0.75), dict(gain=1.2), dict(noise=8),
                   dict(shift=(2, 2), gain=0.85, noise=6)):
            with self.subTest(**kw):
                self.check_all(v, **kw)

    def test_other_card_sizes(self):
        for s in (0.7, 1.4):
            with self.subTest(scale=s), tempfile.TemporaryDirectory() as d:
                self.tmp.name, old = d, self.tmp.name
                self.check_all(self.trained(scale=s), scale=s)
                self.tmp.name = old

    def test_whole_wiki_tables(self):
        """Wiki'deki diğer iki tablonun 36 kartı, yalnızca ilk tablonun mavi sayılarıyla."""
        v = self.trained()
        suited = ["BBB", "YYY", "RRR", "BBB", "YYY", "RRR"]
        mixed = ["BYR", "BBR", "BYY", "RYR", "BYR", "YYR"]
        for x0, rows in ((1026, suited), (1427, mixed)):
            for i, row in enumerate(rows):
                for j, c in enumerate(row):
                    rect = [x0 + 56 * j, round(458 + 70.3 * i), *CARD]
                    self.assertEqual(v.read_slot(WIKI, rect)[0], (i + j + 1, c), (x0, i, j))

    def test_unlearned_number_is_unknown_not_wrong(self):
        for skip in range(1, 9):
            with self.subTest(skip=skip), tempfile.TemporaryDirectory() as d:
                _, cfg = screen([None] * 5)
                v = vision.Vision(cfg, d)
                for n in range(1, 9):
                    if n != skip:
                        v.learn_card(screen([(n, "B")])[0], cfg["slots"][0], n)
                cards = [(skip, "B"), (skip, "R"), (skip, "Y")]
                self.assertEqual(v.read(screen(cards)[0]).slots, ["?"] * 3 + [None] * 2)

    def test_colored_empty_slot_is_learned(self):
        v = self.trained()
        img, cfg = screen([None] * 5, bg=(30, 150, 190))     # altın sarısı boş slot
        self.assertEqual(v.read(img).slots, ["?"] * 5)
        v.learn_empty(img, cfg["slots"][0])
        self.assertEqual(v.read(img).slots, [None] * 5)
        self.check_all(v)

    def test_counter(self):
        v = self.trained()
        for k in range(25):
            self.assertEqual(v.read(screen([], k)[0]).count, k)
        self.assertIsNone(v.read(screen([])[0]).count)

    def test_label_round(self):
        """Kalibrasyon etiketleme akışı, sahte cevaplarla."""
        cards = [(3, "R"), (3, "B"), (5, "Y"), None, (8, "B")]
        img, cfg = screen(cards, 19)
        v = vision.Vision(cfg, self.tmp.name)
        answers = iter(["", "3", "9x", "5", "8", "19"])    # 3M kendiliğinden tanınır; 9x geçersiz
        calibrate.label_round(v, img, lambda q: next(answers))
        self.assertIsNone(next(answers, None))
        self.assertEqual(v.known_numbers(), {3, 5, 8})
        r = v.read(img)
        self.assertEqual((r.slots, r.count), (cards, 19))

    def test_different_game_color_is_learned(self):
        """Oyundaki mavi wiki'dekinden farklıysa '3M' etiketi rengi de öğretir."""
        v = self.trained()
        img, cfg = screen([(3, "B"), (7, "B"), (7, "R")])
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        hsv[..., 0] = np.where(hsv[..., 0] > 60, hsv[..., 0] + 30, hsv[..., 0])
        img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        self.assertNotEqual(v.read(img).slots[0], (3, "B"))
        answers = iter(["1", "3M", ""])
        calibrate.label_round(v, img, lambda q: next(answers))
        self.assertEqual(v.read(img).slots[:3], [(3, "B"), (7, "B"), (7, "R")])

    def test_labels_and_rects(self):
        self.assertEqual([vision.parse_label(x) for x in ("3", "3r", "K3", "7M", "1s", "9", "", "3X")],
                         [(3, None), (3, "R"), (3, "R"), (7, "B"), (1, "Y"), None, None, None])
        self.assertEqual(calibrate.make_rect((50, 80), (10, 20)), [10, 20, 40, 60])
        self.assertIsNone(calibrate.make_rect((5, 5), (6, 50)))
        u = calibrate.uniform_slots([[0, 0, 50, 70], [60, 1, 52, 68], [119, 0, 51, 69]])
        self.assertEqual({tuple(r[2:]) for r in u}, {(51, 69)})


if __name__ == "__main__":
    unittest.main()
