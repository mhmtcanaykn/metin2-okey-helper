"""Okey Yardımcısı ana penceresi: başlat/durdur, durum, mod, ayarlar, kalibrasyon.

Program yalnızca ekranı okur ve öneri gösterir; oyuna tıklama/tuş GÖNDERMEZ. `keyboard` yalnızca kısayolları dinler.
Başlat: python uygulama.py  (paketli sürümde OkeyYardimcisi.exe)"""
import ctypes
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor

import yollar

yollar.prepare()        # paketli sürümde hızlı motorun yolu, solver yüklenmeden önce hazır olmalı

import customtkinter as ctk

import arayuz
import ayarlar
import helper
import kalibrasyon
import kayit
import sihirbaz
from arayuz import DIM, FONT, GAIN, LINE, PANEL, SOFT, TEXT, WARN

GREEN, RED, GREY = "#1f9d55", "#d64545", "#3a4150"
SWITCHES = (("cerceve", "Ekran üstü çerçeveler"), ("tablo", "Kalan kartlar tablosu"), ("istenen", "İstenen kartlar"),
            ("bitir", "\"Bitirebilirsin\" uyarısı"), ("kompakt", "Kompakt panel (F6)"))
KEYS = ("f6", "f7", "f9", "f10")
LOOK_EVERY = 4.0        # program dururken okey penceresi kaç saniyede bir aranır
WIDTH = 400


class Watcher(threading.Thread):
    """Program dururken okey penceresinin açık olup olmadığına ayrı iş parçacığında bakar. found: None = bilinmiyor"""

    def __init__(self, source=helper.open_source):
        super().__init__(daemon=True)
        self.source, self.found, self.active = source, None, True
        self.wake, self.fresh, self.done = threading.Event(), True, False

    def run(self):
        live = None
        while not self.done:
            if self.active:
                try:
                    if live is None or self.fresh:      # kalibrasyon değişmiş olabilir
                        self.fresh = False
                        live = self.source()
                    found = live.capture() is not None
                except Exception:
                    live, found = None, None
                if self.active:
                    self.found = found
            self.wake.wait(LOOK_EVERY)
            self.wake.clear()

    def set(self, active, fresh=False):
        self.active, self.fresh, self.found = active, self.fresh or fresh, None
        self.wake.set()

    def stop(self):
        self.done = True
        self.wake.set()


class App:
    """pools, watch, keys, source ve settings_path testte değiştirilir."""

    def __init__(self, pools=None, watch=True, keys=True, settings_path=None, source=helper.open_source):
        self.path = settings_path or ayarlar.PATH
        self.settings = ayarlar.load(self.path)
        self.source = source
        self.session = self.wizard = self.panel = None
        self.demo = False
        ctk.set_appearance_mode("dark")
        self.root = r = ctk.CTk(fg_color=PANEL)
        r.title("Okey Yardımcısı")
        r.resizable(False, False)
        x, y = ayarlar.visible(self.settings["ana_konum"], (120, 120))
        r.geometry(f"+{x}+{y}")
        r.protocol("WM_DELETE_WINDOW", self.quit)
        self.last_error = ""
        r.report_callback_exception = self._error
        self._build()
        # Hesap ayrı süreçlerde: pencere donmaz. İkincisi yalnızca oyun sonu analizi için, ilk kullanımda açılır.
        self.pool, self.analysis = pools or (ProcessPoolExecutor(1), ProcessPoolExecutor(1))
        self.version = self.pool.submit(kayit.solver_version)
        self.watcher = Watcher(source) if watch else None
        if self.watcher:
            self.watcher.start()
        self.keys_ok = self._listen() if keys else None
        self.calibration = kalibrasyon.status()
        self.refresh()

    # --- pencere ---
    def _label(self, parent, size=14, color=TEXT, bold=False, **kw):
        return ctk.CTkLabel(parent, font=ctk.CTkFont(FONT, size, "bold" if bold else "normal"), text_color=color, **{"text": "", **kw})

    def _button(self, parent, name, command, color=GREY, **kw):
        return ctk.CTkButton(parent, text=name, command=command, fg_color=color, hover_color=LINE, font=ctk.CTkFont(FONT, 14, "bold"), **kw)

    def _build(self):
        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(padx=20, pady=16)
        self._label(body, 22, bold=True, text="Okey Yardımcısı").pack(anchor="w")
        self._label(body, 13, DIM, text="Yalnızca ekranı okur; tıklamayı sen yaparsın.").pack(anchor="w")
        box = ctk.CTkFrame(body, fg_color="#1e222b", corner_radius=10)
        box.pack(fill="x", pady=12)
        self.rows = {}
        for i, (key, name) in enumerate((("pencere", "Okey penceresi"), ("kalibrasyon", "Kalibrasyon"), ("solver", "Solver"), ("kisayol", "Kısayollar"))):
            pady = (8 if not i else 2, 8 if i == 3 else 2)
            self._label(box, 14, SOFT, text=name, width=110, anchor="w").grid(row=i, column=0, padx=(14, 4), pady=pady, sticky="nw")
            self.rows[key] = v = self._label(box, 14, bold=True, width=WIDTH - 145, anchor="w", justify="left", wraplength=WIDTH - 150)
            v.grid(row=i, column=1, sticky="w", pady=pady)
        self.go = self._button(body, "Başlat", self.toggle, GREEN, height=44, width=WIDTH)
        self.go.pack(fill="x")
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", pady=8)
        half = (WIDTH - 8) // 2
        self.cal_button = self._button(row, "Kalibrasyon", self.calibrate, width=half)
        self.cal_button.pack(side="left")
        self.demo_button = self._button(row, "Deneme oyunu", lambda: self.start(demo=True), width=half)
        self.demo_button.pack(side="right")
        self.new_button = self._button(body, "Yeni oyun / sıfırla (F9)", lambda: self.press("f9"), width=WIDTH, state="disabled")
        self.new_button.pack(fill="x")
        self._label(body, 14, SOFT, text="Mod (F7)").pack(anchor="w", pady=(12, 2))
        names = [m[0] for m in helper.MODES]
        self.mode = ctk.CTkSegmentedButton(body, values=names, command=self.set_mode, width=WIDTH, dynamic_resizing=False, font=ctk.CTkFont(FONT, 14, "bold"))
        self.settings["mod"] %= len(names)
        self.mode.set(names[self.settings["mod"]])
        self.mode.pack(fill="x")
        self._label(body, 14, SOFT, text="Ayarlar").pack(anchor="w", pady=(12, 2))
        self.switches = {}
        for key, name in SWITCHES:
            s = ctk.CTkSwitch(body, text=name, command=lambda k=key: self.set_option(k), font=ctk.CTkFont(FONT, 14), text_color=TEXT, progress_color=GREEN)
            (s.select if self.settings[key] else s.deselect)()
            s.pack(anchor="w", pady=2)
            self.switches[key] = s
        self.message = self._label(body, 13, WARN, True, wraplength=WIDTH, justify="left")
        self.message.pack(anchor="w", pady=(8, 0))

    def _listen(self):
        try:
            import keyboard
            for k in KEYS:
                keyboard.add_hotkey(k, lambda k=k: self.press(k))
            return True
        except Exception:       # kısayolsuz da çalışır, düğmeler var
            return False

    def _error(self, kind, value, trace):
        """Beklenmeyen hata: program sürer, ayrıntı hata.txt'ye yazılır (paketli sürümde konsol yok)."""
        detail = "".join(traceback.format_exception(kind, value, trace))
        if detail == self.last_error:
            return
        self.last_error = detail
        try:
            with open(os.path.join(yollar.DATA, "hata.txt"), "a", encoding="utf-8") as fp:
                fp.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{detail}\n")
            self.message.configure(text=f"Beklenmeyen hata, ayrıntı hata.txt'de: {value!r}")
        except Exception:
            pass

    def press(self, key):
        """Kısayol dinleyicisinin iş parçacığından da gelir: yalnızca kuyruğa yazar."""
        s = self.session
        if s:
            s.press(key)

    # --- durum satırları ---
    def status(self):
        """{satır: (metin, renk)}"""
        state, detail = self.calibration
        running = self.session is not None
        found = self.session.found if running else self.watcher.found if self.watcher else None
        if running and self.demo:
            window = ("Deneme oyunu oynanıyor", SOFT)
        elif state == "yok":
            window = ("Önce kalibrasyon yap", WARN)
        else:
            window = ("Aranıyor…", SOFT) if found is None else ("Bulundu", GAIN) if found else ("Bulunamadı", WARN)
        if not self.version.done():
            solver = ("Hazırlanıyor (ilk açılışta uzun sürer)", SOFT)
        elif self.version.exception():
            solver = (f"Hata: {self.version.exception()!r}", WARN)
        else:
            v = self.version.result()
            solver = (v, GAIN) if v.startswith(f"s{helper.solver.FAST_SIMS} ") else (f"{v} (yavaş hesap)", WARN)
        keys = {None: ("Kapalı", SOFT), True: ("F6 kompakt · F7 mod\nF9 yeni oyun · F10 durdur", SOFT),
                False: ("Çalışmıyor, düğmeleri kullan", WARN)}[self.keys_ok]
        return {"pencere": window, "kalibrasyon": (detail, GAIN if state == "tamam" else WARN), "solver": solver, "kisayol": keys}

    def refresh(self):
        for key, (value, color) in self.status().items():
            if (self.rows[key].cget("text"), self.rows[key].cget("text_color")) != (value, color):
                self.rows[key].configure(text=value, text_color=color)
        self.job = self.root.after(500, self.refresh)

    def _buttons(self, go=True, other=True, new=False):
        for b, on in ((self.go, go), (self.cal_button, other), (self.demo_button, other), (self.new_button, new)):
            b.configure(state="normal" if on else "disabled")

    # --- çalıştırma ---
    def toggle(self):
        self.session.stop("durduruldu") if self.session else self.start()

    def start(self, demo=False):
        if self.session or self.wizard:
            return
        self.message.configure(text="")
        if self.watcher:
            self.watcher.set(False)
        panel = None
        s = self.settings
        try:
            source = helper.DemoGame() if demo else self.source()
            panel = arayuz.Panel(ayarlar.visible(s["panel_konum"]), {k: s[k] for k in arayuz.SETTINGS}, s["kompakt"], master=self.root)
            log = helper.make_log(demo, self.analysis.submit, self.version)
            frames, error = helper.open_frames(panel.root) if s["cerceve"] and not demo else (None, "")
            session = helper.Session(panel, source, self.pool.submit, log, demo, frames, s["mod"], on_mode=self._mode_changed, on_stop=self._stopped)
            session.frame_error = error
        except Exception as e:
            if panel:
                panel.root.destroy()
            if self.watcher:
                self.watcher.set(True)
            self.message.configure(text=str(e) if isinstance(e, RuntimeError) else f"Başlatılamadı: {e!r}")
            return
        self.demo, self.panel, self.session = demo, panel, session
        self.go.configure(text="Durdur", fg_color=RED)
        self._buttons(other=False, new=True)
        session.loop()

    def _stopped(self):
        self.settings["panel_konum"] = [self.panel.root.winfo_x(), self.panel.root.winfo_y()]
        self.settings["kompakt"] = self.panel.compact       # F6 ile değişmiş olabilir
        (self.switches["kompakt"].select if self.panel.compact else self.switches["kompakt"].deselect)()
        self.save()
        self.session = None
        self.panel.root.destroy()
        self.go.configure(text="Başlat", fg_color=GREEN)
        self._buttons()
        if self.watcher:
            self.watcher.set(True)

    def save(self):
        ayarlar.save(self.settings, self.path)

    # --- ayarlar ---
    def set_mode(self, name):
        target = [m[0] for m in helper.MODES].index(name)
        if self.session:
            for _ in range((target - self.session.eng.mode) % len(helper.MODES)):
                self.press("f7")
        self.settings["mod"] = target
        self.save()

    def _mode_changed(self, i):
        self.settings["mod"] = i
        self.mode.set(helper.MODES[i][0])
        self.save()

    def set_option(self, key):
        self.settings[key] = on = bool(self.switches[key].get())
        if self.session and key == "kompakt":
            if self.panel.compact != on:
                self.panel.toggle_compact()
        elif self.session and key == "cerceve":
            if self.session.frames:
                self.session.frames.top.destroy()
            self.session.frames, self.session.frame_error = helper.open_frames(self.panel.root) if on and not self.demo else (None, "")
        elif self.session:
            self.panel.apply(**{key: on})
        self.save()

    # --- kalibrasyon ---
    def calibrate(self, **kw):
        if self.session or self.wizard:
            return
        if self.watcher:
            self.watcher.set(False)
        self.message.configure(text="")
        self._buttons(go=False, other=False)
        self.wizard = sihirbaz.Wizard(self.root, self._calibrated, hide=(self.root,), **kw)

    def _calibrated(self, saved):
        self.wizard = None
        self._buttons()
        self.calibration = kalibrasyon.status()
        self.message.configure(text="Kalibrasyon kaydedildi." if saved else "")
        if self.watcher:
            self.watcher.set(True, fresh=True)

    # --- çıkış ---
    def quit(self):
        self.settings["ana_konum"] = [self.root.winfo_x(), self.root.winfo_y()]
        if self.session:
            self.session.stop("çıkış")
        if self.wizard:
            self.wizard.on_done = None
            self.wizard.close()
        self.save()
        if self.watcher:
            self.watcher.stop()
        if self.keys_ok:
            import keyboard
            keyboard.unhook_all()
        self.root.after_cancel(self.job)
        self.root.destroy()

    def close_pools(self):
        for p in (self.pool, self.analysis):        # son oyunun analizi ve kaydı bitsin
            p.shutdown(wait=True)


def single_instance():
    """Program zaten açıksa False (iki kopya aynı oyunu iki kez kaydetmesin)."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    single_instance.handle = k.CreateMutexW(None, False, "OkeyYardimcisi_tek")
    return ctypes.get_last_error() != 183


def self_test(path):
    """--sinama <dosya>: pencereleri ekran dışında açıp bir deneme oyunu oynar, sonucu dosyaya yazar."""
    ayarlar.visible = lambda *a, **k: [-5000, -5000]
    started = time.time()
    app = App(watch=False, keys=False, settings_path=path + ".ayar")
    out = {"moves": 0, "last": "", "engine": 0.0}
    parts = []
    for name, check in (("ekran", lambda: app.source().capture() and "okey açık" or "okey kapalı"), ("kısayol", lambda: __import__("keyboard") and "var"),
                        ("sihirbaz", lambda: sihirbaz.Wizard(app.root).close() or "açılıyor")):
        try:
            parts.append(f"{name} {check()}")
        except Exception as e:
            parts.append(f"{name} HATA {e!r}")

    def look():
        if app.version.done() and not out["engine"]:
            out["engine"] = time.time() - started
            app.start(demo=True)
        if app.session and app.panel.args:
            view = app.panel.args[0]
            out["moves"] += view.kind in ("play", "discard") and view.text != out["last"]
            out["last"] = view.text
        if time.time() - started > 150 or out["last"].startswith(("OYUN BİTTİ", "BİTİR")):
            lines = [f"solver: {app.status()['solver'][0]}", f"hazırlık sn: {out['engine']:.1f}", f"öneri: {out['moves']}", f"son: {out['last']}",
                     f"kalibrasyon: {app.calibration}", f"veri: {yollar.DATA}", f"parçalar: {parts}", f"hata: {app.panel and app.panel.error} {app.last_error}"]
            with open(path, "w", encoding="utf-8") as fp:
                fp.write("\n".join(lines))
            app.quit()
        else:
            app.root.after(50, look)

    app.root.after(50, look)
    app.root.mainloop()
    app.close_pools()


def main():
    import vision
    vision.set_dpi_aware()
    if "--sinama" in sys.argv:
        return self_test(os.path.abspath(sys.argv[-1]))
    if not single_instance():
        ctypes.windll.user32.MessageBoxW(None, "Okey Yardımcısı zaten açık.", "Okey Yardımcısı", 0x40)
        return
    app = App()
    app.root.mainloop()
    app.close_pools()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
