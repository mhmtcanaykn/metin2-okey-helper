"""Aşama 4: ayarlar, kalibrasyon çekirdeği, sihirbaz, ana pencere. Oyun yerine tests/oyun_karesi.png kullanılır."""
import json
import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from concurrent.futures import Future
from types import SimpleNamespace as NS
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayarlar
import ekran
import helper
import kalibrasyon
import kayit
import sihirbaz
import uygulama
import vision
import yollar
from test_locate import CARDS, GAME, LOCAL, FakeScreen, desktop

CLEAN = GAME.copy()         # karedeki yeşil hata ayıklama kutuları sayacı bozuyor
CLEAN[np.all(GAME == (0, 255, 0), axis=2)] = 0
AT = (600, 200)
OFF = [-5000, -5000]


def boxes(scale=1.0, at=AT):
    """1. ve 5. kartın işaretleri, 1-2 piksel el kaymasıyla"""
    r = lambda b, d: [round((at[0] + b[0]) * scale) + d, round((at[1] + b[1]) * scale) - d, round(b[2] * scale) + 1, round(b[3] * scale)]
    return r(LOCAL["slots"][0], 1), r(LOCAL["slots"][4], -1)


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.paths = [os.path.join(self.dir, n) for n in ("config.json", "templates", "yedek")]

    def cal(self):
        c = kalibrasyon.Calibration(*self.paths)
        self.addCleanup(c.close)
        return c

    def taught(self, scale=1.0):
        c = self.cal()
        c.use_image(self.screen(AT, scale), (-100, 50))
        c.mark(*boxes(scale))
        self.assertTrue(c.save_anchors())
        for i in (0, 1, 2, 3):
            c.teach_card(i, CARDS[i][0])
        self.assertTrue(c.teach_count(19))
        return c

    def screen(self, at, scale=1.0):
        img = desktop(at, CLEAN)
        return cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR) if scale != 1 else img


class SettingsTest(Temp):
    def test_round_trip_and_bad_values(self):
        p = os.path.join(self.dir, "ayarlar.json")
        self.assertEqual(ayarlar.load(p), ayarlar.DEFAULTS)
        ayarlar.save({**ayarlar.DEFAULTS, "tablo": False, "panel_konum": [5, 6]}, p)
        s = ayarlar.load(p)
        self.assertEqual((s["tablo"], s["panel_konum"], s["cerceve"]), (False, [5, 6], True))
        for bad in ("bozuk", "[1]", '{"tablo": "evet", "mod": true, "panel_konum": [1], "yabanci": 1}'):
            with open(p, "w") as fp:
                fp.write(bad)
            self.assertEqual(ayarlar.load(p), ayarlar.DEFAULTS, bad)
        ayarlar.save(s, os.path.join(self.dir, "yok", "a.json"))       # yazılamıyor: hata yok

    def test_position_on_missing_monitor(self):
        b = (0, 0, 1920, 1080)
        self.assertEqual(ayarlar.visible([100, 200], bounds=b), [100, 200])
        self.assertEqual(ayarlar.visible([-1500, 200], bounds=b), [40, 40])
        self.assertEqual(ayarlar.visible(None, (120, 120), b), [120, 120])


class PathsTest(Temp):
    def test_first_run_copies_calibration_and_engine(self):
        packed, data = os.path.join(self.dir, "paket"), os.path.join(self.dir, "veri")
        for name, content in (("varsayilan/config.json", "{}"), ("varsayilan/templates/sayi_1_01.png", "x"), ("motor/solver_fast.py", "A = 1")):
            p = os.path.join(packed, *name.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fp:
                fp.write(content)
        with mock.patch.object(sys, "path", list(sys.path)):
            yollar.prepare(packed, data, True)
            self.assertEqual(sys.path[0], os.path.join(data, "motor"))
            self.assertTrue(os.path.exists(os.path.join(data, "templates", "sayi_1_01.png")))
            with open(os.path.join(data, "config.json"), "w") as fp:
                fp.write('{"benim": 1}')
            before = os.stat(os.path.join(data, "motor", "solver_fast.py")).st_mtime_ns
            yollar.prepare(packed, data, True)
        with open(os.path.join(data, "config.json")) as fp:
            self.assertEqual(fp.read(), '{"benim": 1}')          # kullanıcının kalibrasyonu ezilmez
        self.assertEqual(os.stat(os.path.join(data, "motor", "solver_fast.py")).st_mtime_ns, before)   # önbellek geçerli kalır


class CalibrationTest(Temp):
    def test_full_calibration_reads_moved_window(self):
        """Farklı arayüz ölçeklerinde: 2 işaret + öğretme -> pencere taşınsa da okunur."""
        for scale in (1.0, 1.25, 1.5):
            with self.subTest(scale):
                c = self.taught(scale)
                self.assertEqual([s[:2] for s in c.read().slots], CARDS)
                self.assertEqual(c.read().count, 19)
                c.commit()
                to = (900, 420)
                live = vision.LiveVision(vision.load_config(self.paths[0]), self.paths[1], FakeScreen(self.screen(to, scale)))
                r = live.read()
                self.assertTrue(r.found)
                self.assertEqual((r.slots, r.count), (CARDS, 19))
                self.assertEqual(kalibrasyon.status(*self.paths[:2])[0], "eksik")

    def test_score_box(self):
        """El kaymasına rağmen puan kutusu yerinde; pencereyle taşınır; elle düzeltilebilir."""
        c = self.taught()
        self.assertEqual(c.cfg["scale"], 1.0)
        x, y, w, h = [AT[0] + 12 + ekran.SCORE_BOX[0], AT[1] + 12 + ekran.SCORE_BOX[1], *ekran.SCORE_BOX[2:]]      # gerçek yeri
        zero = vision.digit_glyphs(vision.crop(c.img, [x, y, w, h]))
        self.assertEqual(len(zero), 1)
        self.assertEqual(ekran.read_score(c.img, c.local, [(0, zero[0])]), 0)
        moved = vision.shifted(c.local, 7, 9)["score"]
        self.assertEqual(moved, [c.local["score"][0] + 7, c.local["score"][1] + 9, w, h])
        c = self.taught(1.25)
        c.adjust("Puan", [round(v * 1.25) for v in (x, y, w, h)])
        big = vision.digit_glyphs(vision.crop(c.img, c.local["score"]))
        self.assertEqual(ekran.read_score(c.img, c.local, [(0, big[0])]), 0)

    def test_finds_window_with_previous_calibration(self):
        self.taught().commit()
        c = self.cal()
        c.use_image(self.screen((300, 500)), (-1920, 0))
        self.assertTrue(c.locate())
        self.assertEqual(c.read().slots, CARDS)
        c.use_image(desktop(), (0, 0))
        self.assertFalse(c.locate())

    def test_nothing_changes_until_commit_and_backup(self):
        c = self.taught()
        self.assertFalse(os.path.exists(self.paths[0]) or os.path.exists(self.paths[1]))
        self.assertIsNone(c.commit())
        with open(self.paths[0], "rb") as fp:
            old = fp.read()
        c = self.cal()
        c.use_image(self.screen(AT, 1.25), (0, 0))
        c.mark(*boxes(1.25))
        self.assertEqual(c.missing()[0], list(range(1, 9)))         # başka ölçeğin kart görüntüleri atıldı
        self.assertNotIn(9, c.missing()[1])                         # rakamlar ölçekten bağımsız
        backup = c.commit()
        with open(os.path.join(backup, "config.json"), "rb") as fp:
            self.assertEqual(fp.read(), old)
        self.assertIn("sayi_2_01.png", os.listdir(os.path.join(backup, "templates")))
        self.assertNotIn("sayi_2_01.png", os.listdir(self.paths[1]))

    def test_bad_marks_are_refused(self):
        c = self.cal()
        c.use_image(self.screen(AT))
        a, b = boxes()
        for first, last in ((a, a), (a, [b[0], b[1] + 60, *b[2:]]), (a, [b[0], b[1], b[2] * 3, b[3]]), ([0, 0, 300, 300], b)):
            with self.assertRaises(ValueError):
                c.mark(first, last)
        c.mark(b, a)                                    # ters sırayla da olur
        self.assertLess(c.cfg["slots"][0][0], c.cfg["slots"][4][0])

    def test_adjust(self):
        c = self.cal()
        c.use_image(self.screen(AT), (10, 20))
        c.mark(*boxes())
        size = c.cfg["slots"][1][2:]
        c.adjust("Kart 2", [700, 300, 40, 60])
        self.assertEqual(c.local["slots"][1], [round(720 - size[0] / 2), round(330 - size[1] / 2), *size])
        c.adjust("Sayaç", [5, 6, 20, 10])
        c.adjust("Deste", [100, 100, 40, 60])
        self.assertEqual((c.cfg["counter"], c.cfg["deck"]), ([15, 26, 20, 10], [130, 150]))

    def test_status(self):
        self.assertEqual(kalibrasyon.status(*self.paths[:2])[0], "yok")
        with open(self.paths[0], "w") as fp:
            fp.write("bozuk")
        self.assertEqual(kalibrasyon.status(*self.paths[:2]), ("yok", "Bozuk, yeniden yap"))
        self.assertEqual(kalibrasyon.status()[0], "tamam")


class Pool:
    def submit(self, f, *a):
        out = Future()
        try:
            out.set_result(f(*a))
        except Exception as e:
            out.set_exception(e)
        return out


class WindowTest(Temp):
    def setUp(self):
        super().setUp()
        for target, name, value in ((ayarlar, "visible", lambda *a, **k: OFF), (helper.oneri, "wishes", lambda *a, **k: None),
                                    (kayit, "HERE", self.dir)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = None
        p = mock.patch.object(helper, "make_log", lambda demo, submit, version=None: kayit.GameLog(kayit.Recorder(self.dir, demo, "x"), submit))
        p.start()
        self.addCleanup(p.stop)

    def open(self, **kw):
        try:
            self.app = uygulama.App(pools=(Pool(), Pool()), watch=False, keys=False, settings_path=os.path.join(self.dir, "ayarlar.json"), **kw)
        except tk.TclError:
            self.skipTest("ekran yok")
        self.addCleanup(self.close)
        self.app.root.geometry("+-5000+-5000")
        return self.app

    def close(self):
        if self.app:
            self.app.quit()
            self.app = None

    def spin(self, until, seconds=20):
        end = time.time() + seconds
        while not until() and time.time() < end:
            self.app.root.update()
            time.sleep(0.005)
        self.assertTrue(until())

    def test_demo_start_stop_and_options(self):
        a = self.open()
        a.start(demo=True)
        s = a.session
        self.spin(lambda: s.n >= 4)
        self.assertEqual(a.go.cget("text"), "Durdur")
        self.assertEqual(a.status()["pencere"][0], "Deneme oyunu oynanıyor")
        for key in ("tablo", "istenen", "bitir", "kompakt", "cerceve"):
            a.switches[key].toggle()
        self.assertEqual((a.panel.settings["tablo"], a.panel.compact, a.panel.error), (False, True, ""))
        a.set_mode("Güvenli")
        self.spin(lambda: s.mode == "Güvenli")
        a.press("f6")
        self.spin(lambda: not a.panel.compact)
        a.press("f10")
        self.spin(lambda: a.session is None)
        self.assertEqual((a.go.cget("text"), a.settings["kompakt"]), ("Başlat", False))
        a.start(demo=True)                          # yeniden başlatılabilir
        self.spin(lambda: a.session.n >= 2)
        self.close()
        saved = ayarlar.load(os.path.join(self.dir, "ayarlar.json"))
        self.assertEqual((saved["tablo"], saved["cerceve"], saved["mod"], saved["panel_konum"]), (False, False, 1, OFF))

    def test_start_errors_are_shown(self):
        a = self.open(source=mock.Mock(side_effect=RuntimeError("Kalibrasyon yok")))
        a.start()
        self.assertIsNone(a.session)
        self.assertEqual(a.message.cget("text"), "Kalibrasyon yok")
        a.source = mock.Mock(side_effect=OSError("x"))
        a.start()
        self.assertIn("Başlatılamadı", a.message.cget("text"))

    def test_unreadable_screen_does_not_stop(self):
        source = NS(read=mock.Mock(side_effect=ValueError("bozuk")), layout=lambda: None)
        a = self.open(source=lambda: source)
        a.start()
        self.spin(lambda: a.session.n >= 3)
        self.assertEqual(a.panel.args[0].text, "EKRAN OKUNAMADI")

    def test_live_reading_from_fake_screen(self):
        """Sahte ekran -> okuma -> öneri -> panel ve çerçeve"""
        c = self.taught()
        c.commit()
        cfg = vision.load_config(self.paths[0])
        source = ekran.Source(cfg, self.paths[1], FakeScreen(self.screen((700, 300))), suspects=ekran.Suspects(os.path.join(self.dir, "s")))
        a = self.open(source=lambda: source)
        with mock.patch.object(helper, "open_frames", lambda root: (mock.Mock(), "")):
            a.start()
        self.spin(lambda: a.panel.args and a.panel.args[0].kind in ("play", "discard"))
        self.assertTrue(a.session.found)
        self.assertEqual(a.status()["pencere"][0], "Bulundu")
        rects, color = a.session.frames.show.call_args[0]
        self.assertTrue(rects and color)

    def test_wizard_end_to_end(self):
        a = self.open()
        cal = self.cal()
        a.calibrate(calibration=cal, grab=lambda: (self.screen(AT), (0, 0)), delay=0)
        w = a.wizard
        w.win.geometry("+-5000+-5000")
        w.capture(w.after_capture)
        self.spin(lambda: w.step == 1)
        w.zoom_to((AT[0] + 145, AT[1] + 40))
        for r in boxes():                           # fareyle çizilmiş gibi
            p = w.picture
            start, end = p.to_view(*r[:2]), p.to_view(r[0] + r[2], r[1] + r[3])
            p._down(NS(x=start[0], y=start[1]))
            p._move(NS(x=end[0], y=end[1]))
            p._up(NS(x=end[0], y=end[1]))
        w.choose("Deste")
        w.fix([AT[0] + 15, AT[1] + 185, 44, 54])
        w.accept_positions()
        self.assertTrue(w.tracking)
        self.assertIn(vision.UNKNOWN, w.reading.slots)
        for i in (0, 1, 2, 3):
            w.ask_slot(i)
            w.teach(CARDS[i][0])
            self.assertEqual(w.note.cget("text"), "")
        w.ask_count()
        w.teach_count(19)
        self.assertEqual((w.reading.slots, w.reading.count), (CARDS, 19))
        w.show_check()
        self.assertEqual([ok for *_, ok in w.lines], [False, True, True, True])     # 3, 4, 6, 7 daha görülmedi
        w.save()
        self.assertIsNone(a.wizard)
        with open(self.paths[0], encoding="utf-8") as fp:
            self.assertEqual(len(json.load(fp)["anchors"]), 4)

    def test_wizard_cancel_keeps_files(self):
        a = self.open()
        cal = self.cal()
        a.calibrate(calibration=cal, grab=mock.Mock(side_effect=OSError("x")), delay=0)
        w = a.wizard
        w.win.geometry("+-5000+-5000")
        w.capture(w.after_capture)
        self.spin(lambda: "alınamadı" in w.note.cget("text"))
        w.cancel()
        self.assertIsNone(a.wizard)
        self.assertEqual(a.go.cget("state"), "normal")
        self.assertFalse(os.path.exists(self.paths[0]))


class WatcherTest(unittest.TestCase):
    def test_states(self):
        w = uygulama.Watcher(lambda: NS(capture=lambda: (1, 2)))
        w.start()
        self.addCleanup(w.stop)
        end = time.time() + 5
        while w.found is None and time.time() < end:
            time.sleep(0.01)
        self.assertTrue(w.found)
        w.set(False)
        time.sleep(0.1)
        self.assertIsNone(w.found)


if __name__ == "__main__":
    unittest.main()
