"""Adım adım görselli kalibrasyon penceresi. Yalnızca ekran görüntüsü alır; oyuna tıklama/tuş GÖNDERMEZ.

Hesap ve dosya işleri kalibrasyon.py'dedir; "Kaydet"e basılana kadar mevcut kalibrasyon değişmez."""
import tkinter as tk
from tkinter import messagebox

import cv2
import customtkinter as ctk
from PIL import Image, ImageTk

import kalibrasyon
import vision
from arayuz import CARDS, DIM, FONT, GAIN, LINE, PANEL, SOFT, TEXT, WARN, WISH, text

VIEW = (860, 440)           # ekran görüntüsünün gösterildiği alan
STEPS = ("Hazırlık", "Konumlar", "Kartlar", "Kontrol")
GREEN, GREY, ASK = "#1f9d55", "#3a4150", "#b7791f"


def grab_desktop():
    """(görüntü, sol-üst köşesinin ekran koordinatı)"""
    screen = vision.Screen()
    return screen.grab(screen.bounds), tuple(screen.bounds[:2])


def photo(img, scale=1.0, master=None):
    h, w = img.shape[:2]
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    img = cv2.resize(img, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_NEAREST)
    return ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), master=master)


class Picture(tk.Canvas):
    """Ekran görüntüsünün bir bölümünü gösterir; fareyle dikdörtgen çizdirir ya da nokta seçtirir."""

    def __init__(self, parent):
        super().__init__(parent, width=VIEW[0], height=VIEW[1], bg="#0f1116", highlightthickness=0, cursor="crosshair")
        self.img, self.box, self.scale, self.offset = None, None, 1.0, (0, 0)
        self.on_point = self.on_rect = None
        self.start = None
        self.bind("<Button-1>", self._down)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._up)

    def display(self, img, box=None, rects=(), chosen=None):
        """box: gösterilecek bölge [x, y, w, h] (None: hepsi); rects: [(ad, dikdörtgen)]"""
        H, W = img.shape[:2]
        x, y, w, h = box or (0, 0, W, H)
        x, y = max(0, min(x, W - 10)), max(0, min(y, H - 10))
        w, h = min(w, W - x), min(h, H - y)
        self.img, self.box = img, (x, y, w, h)
        self.scale = min(VIEW[0] / w, VIEW[1] / h)
        self.offset = ((VIEW[0] - w * self.scale) / 2, (VIEW[1] - h * self.scale) / 2)
        self.delete("all")
        self.photo = photo(img[y:y + h, x:x + w], self.scale, self)
        self.create_image(*self.offset, image=self.photo, anchor="nw")
        for name, r in rects:
            color = WARN if name == chosen else WISH
            a, b = self.to_view(r[0], r[1])
            c, d = self.to_view(r[0] + r[2], r[1] + r[3])
            self.create_rectangle(a, b, c, d, outline=color, width=2)
            self.create_text(a, b - 9, text=name, fill=color, anchor="w", font=(FONT, -13, "bold"))

    def to_view(self, x, y):
        return (x - self.box[0]) * self.scale + self.offset[0], (y - self.box[1]) * self.scale + self.offset[1]

    def to_image(self, x, y):
        a = round((x - self.offset[0]) / self.scale + self.box[0])
        b = round((y - self.offset[1]) / self.scale + self.box[1])
        return (min(max(a, self.box[0]), self.box[0] + self.box[2]), min(max(b, self.box[1]), self.box[1] + self.box[3]))

    def _down(self, e):
        self.start = (e.x, e.y)

    def _move(self, e):
        if self.start and self.on_rect:
            self.delete("secim")
            self.create_rectangle(*self.start, e.x, e.y, outline=WARN, width=2, tags="secim")

    def _up(self, e):
        start, self.start = self.start, None
        self.delete("secim")
        if not start or self.box is None:
            return
        a, b = self.to_image(*start), self.to_image(e.x, e.y)
        if self.on_rect:
            r = [min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1])]
            if r[2] >= 4 and r[3] >= 4:
                self.on_rect(r)
        elif self.on_point:
            self.on_point(b)


class Wizard:
    """on_done(kaydedildi mi) pencere kapanınca çağrılır. grab ve delay testte değiştirilir."""

    def __init__(self, master, on_done=None, calibration=None, grab=grab_desktop, delay=3, hide=()):
        self.master, self.on_done, self.grab, self.delay, self.hide = master, on_done, grab, delay, hide
        self.cal = calibration or kalibrasyon.Calibration()
        self.step, self.saved, self.closed = 0, False, False
        self.marked = False         # konumlar elle değişti, çapalar henüz kaydedilmedi
        self.zoom, self.marks, self.fixing = None, [], None
        self.reading, self.slot = None, None
        self.tracking = False
        self.win = w = ctk.CTkToplevel(master)
        w.title("Okey Yardımcısı · Kalibrasyon")
        w.configure(fg_color=PANEL)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.cancel)
        self.title = self.label(w, 20, TEXT, True)
        self.title.pack(anchor="w", padx=20, pady=(16, 0))
        self.help = self.label(w, 14, SOFT, wraplength=VIEW[0], justify="left")
        self.help.pack(anchor="w", padx=20, pady=(4, 10))
        self.content = ctk.CTkFrame(w, fg_color="transparent", width=VIEW[0], height=10)
        self.content.pack(padx=20)
        self.note = self.label(w, 13, WARN, True, wraplength=VIEW[0], justify="left")
        self.note.pack(anchor="w", padx=20, pady=(8, 0))
        self.foot = ctk.CTkFrame(w, fg_color="transparent")
        self.foot.pack(fill="x", padx=20, pady=16)
        self.show_prepare()

    # --- parçalar ---
    def label(self, parent, size=13, color=TEXT, bold=False, **kw):
        return ctk.CTkLabel(parent, text=kw.pop("text", ""), text_color=color, font=ctk.CTkFont(FONT, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, name, command, color=GREY, width=60, **kw):
        return ctk.CTkButton(parent, text=name, command=command, fg_color=color, hover_color=LINE, width=width,
                             font=ctk.CTkFont(FONT, 14, "bold"), **kw)

    def page(self, step, help, *buttons, note=""):
        """Sayfayı boşaltır; buttons: (ad, işlev, renk) sağdan sola."""
        self.step = step
        self.title.configure(text=f"{step + 1}/{len(STEPS)}  {STEPS[step]}")
        self.help.configure(text=help)
        self.note.configure(text=note)
        for w in (*self.content.winfo_children(), *self.foot.winfo_children()):
            w.destroy()
        self.button(self.foot, "Vazgeç", self.cancel).pack(side="left")
        for name, command, color in buttons:
            self.button(self.foot, name, command, color).pack(side="right", padx=(8, 0))

    def add_picture(self):
        self.picture = Picture(self.content)
        self.picture.pack()
        return self.picture

    # --- 1: hazırlık ---
    def show_prepare(self, note=""):
        self.page(0, "1. Oyunu pencere modunda aç ve Okey penceresini aç.\n"
                     "2. Desteye tıkla; 5 kart açık dursun.\n"
                     "3. Okey penceresinin önünde başka pencere olmasın.\n\n"
                     f"Düğmeye basınca bu pencere gizlenir. {self.delay} saniye içinde fareyi kartların üstünden çek; "
                     "program ekranın tek bir görüntüsünü alır.",
                  ("Ekran görüntüsü al", lambda: self.capture(self.after_capture), GREEN), note=note)

    def capture(self, then):
        """Pencereleri gizler, bekler, görüntüyü alır, geri gösterir ve then() çağırır."""
        windows = [self.win, *self.hide]
        for w in windows:
            w.withdraw()

        def shoot():
            error = ""
            try:
                self.cal.use_image(*self.grab())
            except Exception as e:
                error = f"Ekran görüntüsü alınamadı: {e!r}"
            for w in windows:
                w.deiconify()
            self.win.lift()
            self.show_prepare(error) if error else then()

        self.win.after(round(self.delay * 1000) + 150, shoot)

    def after_capture(self):
        if self.cal.locate() and self.cal.fits():
            self.marked, self.tracking = False, True
            self.show_positions()
        else:
            self.show_find()

    # --- 2: konumlar ---
    def show_find(self, note=""):
        self.marks, self.zoom, self.fixing = [], None, None
        self.page(1, "Aşağıda ekranının görüntüsü var. Okey penceresinde ortadaki (3.) kartın üstüne tıkla; orası büyütülecek.",
                  ("Yeni görüntü al", lambda: self.capture(self.after_capture), GREY), note=note)
        self.add_picture().display(self.cal.img)
        self.picture.on_point = self.zoom_to

    def zoom_to(self, point):
        H, W = self.cal.img.shape[:2]
        w, h = min(W, 480), min(H, 245)
        self.zoom = [min(max(point[0] - w // 2, 0), W - w), min(max(point[1] - h // 2, 0), H - h), w, h]
        self.ask_card(0)

    def ask_card(self, i, note=""):
        self.page(1, ("SOLDAKİ ilk kartı" if i == 0 else "SAĞDAKİ son (5.) kartı")
                  + " çevrele: farenin sol tuşunu kartın sol-üst köşesinde basılı tut, sağ-alt köşesine sürükle. Kartın dış kenarı da içinde olsun.",
                  ("Uzaklaştır", lambda: self.resize_zoom(1.4, i), GREY), ("Yakınlaştır", lambda: self.resize_zoom(0.7, i), GREY),
                  ("Baştan seç", self.show_find, GREY), note=note)
        self.add_picture().display(self.cal.img, self.zoom, [("İlk kart", r) for r in self.marks[:i]])
        self.picture.on_rect = self.got_card

    def resize_zoom(self, factor, i):
        H, W = self.cal.img.shape[:2]
        x, y, w, h = self.zoom
        w2, h2 = min(W, max(120, round(w * factor))), min(H, max(61, round(h * factor)))
        self.zoom = [min(max(x + (w - w2) // 2, 0), W - w2), min(max(y + (h - h2) // 2, 0), H - h2), w2, h2]
        self.ask_card(i)

    def got_card(self, rect):
        self.marks.append(rect)
        if len(self.marks) == 1:
            return self.ask_card(1)
        try:
            self.cal.mark(*self.marks)
        except ValueError as e:
            self.marks = []
            return self.ask_card(0, str(e))
        if not self.cal.fits():
            return self.show_find("Okey penceresinin tamamı görünmüyor. Pencereyi ekranın içine al ve yeni görüntü al.")
        self.marked, self.tracking = True, False
        self.show_positions()

    def region(self):
        """Bütün kutuları içine alan, biraz paylı bölge"""
        rects = [r for _, r in self.cal.boxes()]
        x0, y0 = min(r[0] for r in rects) - 25, min(r[1] for r in rects) - 25
        return [x0, y0, max(r[0] + r[2] for r in rects) + 25 - x0, max(r[1] + r[3] for r in rects) + 25 - y0]

    def show_positions(self, note=""):
        self.fixing = None
        self.page(1, ("Okey penceresi kendiliğinden bulundu. " if self.tracking and not self.marked else "")
                  + "Yeşil kutular kartların, sayaçtaki ve puandaki rakamların (çevresinde az boşlukla) ve destenin üstünde olmalı. "
                  "Kaymış olan varsa aşağıdan adını seç ve doğru yeri çevrele.",
                  ("Devam", self.accept_positions, GREEN), ("Baştan işaretle", self.show_find, GREY), note=note)
        self.add_picture().on_rect = self.fix
        row = ctk.CTkFrame(self.content, fg_color="transparent")
        row.pack(pady=(8, 0))
        self.label(row, 13, DIM, text="Düzelt: ").pack(side="left")
        for name, _ in self.cal.boxes():
            self.button(row, name, lambda n=name: self.choose(n)).pack(side="left", padx=3)
        self.redraw()

    def redraw(self):
        self.picture.display(self.cal.img, self.region(), self.cal.boxes(), self.fixing)

    def choose(self, name):
        self.fixing = name
        self.note.configure(text=f"{name}: doğru yeri fareyle çevrele.")
        self.redraw()

    def fix(self, rect):
        if not self.fixing:
            self.note.configure(text="Önce aşağıdan düzeltilecek yerin adını seç.")
            return
        self.cal.adjust(self.fixing, rect)
        self.marked, self.fixing = True, None
        self.note.configure(text="")
        self.redraw()

    def accept_positions(self):
        if self.marked:
            self.tracking = self.cal.save_anchors()
            self.marked = False
        self.show_cards()

    # --- 3: kartlar ---
    def show_cards(self, note=""):
        self.reading = r = self.cal.read()
        cards, digits = self.cal.missing()
        self.page(2, "Her kartın altında programın okuduğu yazıyor. '?' olan ya da yanlış okunan kartın düğmesine bas, sonra doğrusunu seç. "
                  "Eksikler bitene kadar oyunda yeni kart açıp 'Yeni görüntü al'a bas. 8 sayının birer kez görülmesi yeter; renk kendiliğinden okunur.",
                  ("Devam", self.show_check, GREY if cards else GREEN),
                  ("Yeni görüntü al", lambda: self.capture(self.after_new_cards), GREEN if cards else GREY), note=note)
        row = ctk.CTkFrame(self.content, fg_color="transparent")
        row.pack()
        img, cfg = self.cal.img, self.cal.local
        self.photos = []
        for i, (card, rect) in enumerate(zip(r.slots, cfg["slots"])):
            known = card not in (None, vision.UNKNOWN)
            box = self._card_box(row, i, f"Kart {i + 1}", vision.crop(img, rect), 110 / rect[3])
            self.button(box, "Boş" if card is None else text(card) if known else "?", lambda i=i: self.ask_slot(i),
                        CARDS[card[1]][0] if known else GREY if card is None else ASK, 90,
                        text_color=CARDS[card[1]][1] if known else "#ffffff").pack(padx=10, pady=(0, 10))
        rect = cfg.get("counter")
        if rect:
            box = self._card_box(row, 5, "Sayaç", vision.crop(img, rect, 2), 60 / rect[3])
            self.button(box, "?" if r.count is None else str(r.count), self.ask_count, ASK if r.count is None else GREY, 90).pack(side="bottom", padx=10, pady=(0, 10))
        self.choices = ctk.CTkFrame(self.content, fg_color="transparent", height=10)
        self.choices.pack(pady=(12, 0))
        self.label(self.content, 14, SOFT if cards or digits else GAIN, True,
                   text=f"Eksik kart sayısı: {', '.join(map(str, cards)) or 'yok'}     "
                        f"Eksik sayaç rakamı: {', '.join(map(str, digits)) or 'yok'}{' (zorunlu değil)' if digits else ''}").pack(pady=(10, 0))

    def _card_box(self, parent, column, name, img, scale):
        box = ctk.CTkFrame(parent, fg_color=LINE, corner_radius=10)
        box.grid(row=0, column=column, padx=6, sticky="ns")
        self.label(box, 13, DIM, text=name).pack(pady=(6, 0))
        self.photos.append(photo(img, scale, self.win))
        tk.Label(box, image=self.photos[-1], bg=LINE, bd=0).pack(padx=14, pady=(2, 6), expand=True)
        return box

    def after_new_cards(self):
        if self.tracking and not (self.cal.locate() and self.cal.fits()):
            return self.show_prepare("Okey penceresi bu görüntüde bulunamadı; önü açık ve tamamı ekranda olsun.")
        self.show_cards()

    def _choices(self, title, items, columns=13):
        for w in self.choices.winfo_children():
            w.destroy()
        self.label(self.choices, 14, TEXT, True, text=title).grid(row=0, column=0, columnspan=columns, pady=(0, 6))
        for n, (name, command, color) in enumerate(items):
            self.button(self.choices, name, command, color, 46).grid(row=1 + n // columns, column=n % columns, padx=3, pady=3)

    def ask_slot(self, i):
        self.slot = i
        items = [(str(n), lambda n=n: self.teach(n), GREY) for n in range(1, 9)] + [("Yer boş", lambda: self.teach(None), GREY)]
        card = self.reading.slots[i]
        if card not in (None, vision.UNKNOWN):
            items += [(f"Rengi {name}", lambda c=c: self.teach(card[0], c), CARDS[c][0])
                      for c, name in (("B", "mavi"), ("R", "kırmızı"), ("Y", "sarı")) if c != card[1]]
        self._choices(f"Kart {i + 1}: doğrusu hangisi?", items)

    def teach(self, number, color=None):
        self.cal.teach_card(self.slot, number, color)
        read = self.cal.read().slots[self.slot]
        ok = read is None if number is None else read not in (None, vision.UNKNOWN) and read[0] == number and color in (None, read[1])
        self.show_cards("" if ok else f"Kart {self.slot + 1} öğretildi ama hâlâ doğru okunmuyor. Kutusu kaymış ya da önünde bir şey olabilir.")

    def ask_count(self):
        self._choices("Sayaçta kaç yazıyor?", [(str(n), lambda n=n: self.teach_count(n), GREY) for n in range(25)])

    def teach_count(self, value):
        ok = self.cal.teach_count(value)
        self.show_cards("" if ok else "Sayaç rakamlara ayrılamadı. Son adımdaki 'Konumlara dön' ile sayacı daha dar çevreleyebilirsin. "
                                      "Sayaçsız da çalışır, yalnızca kart sayısı denetimi yapılmaz.")

    # --- 4: kontrol ---
    def show_check(self):
        r = self.reading = self.cal.read()
        cards, digits = self.cal.missing()
        names = ["boş" if c is None else "?" if c == vision.UNKNOWN else text(c) for c in r.slots]
        unread = [str(i) for i, n in enumerate(names, 1) if n == "?"]
        self.lines = lines = [
            ("Kartlar", f"eksik sayı: {', '.join(map(str, cards))}" if cards else "8 sayının hepsi öğretildi", not cards),
            ("Bu görüntü", f"okunamayan yer: {', '.join(unread)}" if unread else "okunan: " + "  ".join(names), not unread),
            ("Sayaç", ("okunamadı" if r.count is None else str(r.count)) + (f" · eksik rakam: {', '.join(map(str, digits))}" if digits else ""), r.count is not None),
            ("Pencere takibi", "hazır, Okey penceresini taşıyabilirsin" if self.tracking else "kurulamadı, Okey penceresini taşıma", self.tracking)]
        self.page(3, "Kutuların üstünde yazanlar ekrandakilerle aynıysa kaydet. Eski kalibrasyon önce yedeklenir.",
                  ("Kaydet", self.save, GREEN), ("Kartlara dön", self.show_cards, GREY), ("Konumlara dön", self.show_positions, GREY),
                  note="Eksik sayılı kartlar okunamaz. Şimdi kaydedip sonra tamamlayabilirsin." if cards else "")
        labels = dict(zip(kalibrasyon.NAMES, names + ["?" if r.count is None else str(r.count), "Puan", "Deste"]))
        self.add_picture().display(self.cal.img, self.region(), [(labels[n], rect) for n, rect in self.cal.boxes()])
        table = ctk.CTkFrame(self.content, fg_color="transparent")
        table.pack(anchor="w", pady=(8, 0))
        for i, (name, value, ok) in enumerate(lines):
            self.label(table, 14, GAIN if ok else WARN, True, text=("✓ " if ok else "! ") + name, width=150, anchor="w").grid(row=i, column=0, sticky="w")
            self.label(table, 14, SOFT, text=value, anchor="w").grid(row=i, column=1, sticky="w")

    def save(self):
        try:
            self.cal.commit()
        except OSError as e:
            self.note.configure(text=f"Kaydedilemedi: {e}")
            return
        self.saved = True
        self.close()

    def cancel(self):
        if self.step >= 2 and not messagebox.askyesno("Kalibrasyon", "Kaydetmeden çıkılsın mı? Eski kalibrasyon olduğu gibi kalır.", parent=self.win):
            return
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.cal.close()
        self.win.destroy()
        if self.on_done:
            self.on_done(self.saved)
