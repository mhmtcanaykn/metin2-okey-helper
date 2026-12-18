"""Okey penceresini bulma testleri: tests/oyun_karesi.png (gerçek oyundan, 1. slot (12,12)'de) sahte ekranlara yapıştırılır."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import helper
import vision

GAME = vision.imread(os.path.join(ROOT, "tests", "oyun_karesi.png"))
WIKI = vision.imread(os.path.join(ROOT, "tests", "wiki_kartlar.png"))
CARDS = [(2, "Y"), (1, "R"), (8, "R"), (5, "R"), (5, "Y")]
LOCAL = {"slots": [[12, 12, 34, 48], [70, 13, 34, 48], [127, 14, 34, 48], [188, 13, 34, 48], [247, 13, 34, 48]],
         "counter": [84, 228, 19, 12], "deck": [37, 211]}
HOME = (1731, 603)      # kalibrasyondaki yer


class FakeScreen:
    def __init__(self, img, origin=(0, 0)):
        self.img, self.bounds, self.full = img, [*origin, img.shape[1], img.shape[0]], 0

    def grab(self, rect):
        assert vision.inside(rect, self.bounds), rect
        x, y, w, h = rect[0] - self.bounds[0], rect[1] - self.bounds[1], *rect[2:]
        self.full += rect == self.bounds
        return self.img[y:y + h, x:x + w].copy()


def desktop(at=None, game=GAME):
    img = WIKI.copy()
    if at:
        x, y = at
        img[y:y + game.shape[0], x:x + game.shape[1]] = game
    return img


class LocateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        anchors = vision.save_anchors(GAME, LOCAL, self.dir)
        self.assertEqual(len(anchors), 4)
        self.cfg = dict(vision.shifted(LOCAL, *HOME), anchors=anchors)
        v = vision.Vision(LOCAL, self.dir)
        for i in (0, 1, 2, 3):      # 2, 1, 8, 5
            v.learn_card(GAME, LOCAL["slots"][i], CARDS[i][0])

    def live(self, img, origin=(0, 0), **kw):
        lv = vision.LiveVision(self.cfg, self.dir, FakeScreen(img, origin), **kw)
        lv.SEARCH_EVERY = 0
        return lv

    def assert_at(self, lv, at):
        r = lv.read()
        self.assertTrue(r.found, at)
        self.assertEqual(r.slots, CARDS, at)
        self.assertEqual(lv.pos, (at[0] + 12, at[1] + 12))

    def test_home_needs_no_search(self):
        lv = self.live(desktop(HOME))
        self.assert_at(lv, HOME)
        self.assertEqual(lv.screen.full, 0)

    def test_moved_anywhere(self):
        rng = np.random.default_rng(1)
        for at in [(0, 0), (2267, 1140), (1734, 601)] + [(int(rng.integers(2267)), int(rng.integers(1140))) for _ in range(12)]:
            with self.subTest(at=at):
                self.assert_at(self.live(desktop(at)), at)

    def test_moves_while_running_and_closes(self):
        lv = self.live(desktop(HOME))
        for at in (HOME, (100, 700), (103, 702), (900, 50)):
            lv.screen.img = desktop(at)
            self.assert_at(lv, at)
        lv.screen.img = desktop()
        self.assertFalse(lv.read().found)
        lv.screen.img = desktop((500, 500))
        self.assert_at(lv, (500, 500))

    def test_second_monitor_negative_coordinates(self):
        lv = self.live(desktop((200, 300)), origin=(-2560, -100))
        r = lv.read()
        self.assertEqual((r.slots, lv.pos), (CARDS, (200 + 12 - 2560, 300 + 12 - 100)))

    def test_partly_covered_noisy_dark(self):
        g = GAME.copy()
        cv2.rectangle(g, (15, 80), (80, 175), (200, 200, 200), -1)      # iki sol çapa kapalı
        g[90:165, 80:210] = 90                                          # masada kartlar
        rng = np.random.default_rng(0)
        noisy = np.clip(g * 0.85 + rng.normal(0, 5, g.shape), 0, 255).astype(np.uint8)
        for game in (g, noisy):
            self.assert_at(self.live(desktop((640, 400), game)), (640, 400))

    def test_not_found(self):
        noise = np.random.default_rng(0).integers(0, 255, WIKI.shape).astype(np.uint8)
        one = desktop()
        one[500:544, 500:556] = vision.imread(os.path.join(self.dir, "capa_1.png"))     # tek çapa yetmez
        for name, img in (("wiki", desktop()), ("siyah", np.zeros_like(WIKI)), ("gurultu", noise), ("tek", one)):
            with self.subTest(name):
                lv = self.live(img)
                self.assertFalse(lv.read().found)

    def test_cut_by_screen_edge_is_not_found(self):
        img = WIKI.copy()
        img[300:552, :193] = GAME[:, 100:]      # ilk iki slot ekran dışında
        self.assertFalse(self.live(img).read().found)

    def test_without_anchors_or_fixed_uses_manual_position(self):
        for lv in (self.live(desktop(HOME), fixed=True),):
            self.assertIsNone(lv.locator)
            self.assertEqual(lv.read().slots, CARDS)
        self.cfg.pop("anchors")
        lv = self.live(desktop(HOME))
        self.assertIsNone(lv.locator)
        self.assertEqual(lv.read().slots, CARDS)

    def test_empty_table_slot_is_empty(self):
        """Oyunun boş kart yeri görünümü (koyu yeşil kar tanesi) kart sanılmamalı."""
        v = vision.Vision(LOCAL, self.dir)
        for x in (85, 128, 171):
            self.assertIsNone(v.read_slot(GAME, [x, 101, 34, 48])[0])

    def test_helper_message_and_state_kept(self):
        e = helper.Engine(lambda *a: NS(done=lambda: False, cancel=lambda: None))
        ok = NS(slots=CARDS, count=19)
        for _ in range(helper.STABLE_READS):
            e.tick(ok)
        lost = vision.Reading([None] * 5, found=False)
        self.assertEqual(e.tick(lost).text, "Okey penceresi bulunamadı")
        self.assertEqual(e.tick(lost).text, "Okey penceresi bulunamadı")
        for _ in range(helper.STABLE_READS):
            e.tick(ok)
        self.assertEqual((e.state.field, e.state.all_seen), (frozenset(CARDS), set()))


if __name__ == "__main__":
    unittest.main()
