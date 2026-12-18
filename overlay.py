"""Öneri penceresi (Overlay) ve ekran üstü çerçeveler (Frames). İkisi de yalnızca gösterir, oyuna bir şey göndermez."""
import ctypes
import tkinter as tk

BG = "#1e1e1e"
COLORS = {"play": "#4cd964", "discard": "#ff6b5e", "deck": "#5ac8fa", "wait": "#ffcc00"}
CARD_COLORS = {"B": "#4a90ff", "R": "#ff5a4f", "Y": "#f2c230"}
CELL = (19, 15)


class Overlay:
    """Her zaman üstte duran küçük pencere (PLAN.md Seçenek A). Sürükleyerek taşınır."""

    def __init__(self, pos=(40, 40), table=True, root=None):
        self.root = r = root or tk.Tk()
        r.title("Okey Yardımcı")
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=BG)
        if root is None:            # verilen pencere yerinde kalsın
            r.geometry(f"+{pos[0]}+{pos[1]}")

        def label(size, fg, bold=False, **kw):
            return tk.Label(r, font=("Segoe UI", size, "bold" if bold else "normal"), bg=BG, fg=fg, padx=14, justify="left", **kw)

        self.lines = {"text": label(18, "white", True, pady=4), "why": label(9, "#cccccc", wraplength=360),
                      "chance": label(10, "#9be7a5"), "info": label(10, "#aaaaaa"),
                      "extra": label(10, "#5ac8fa", True, wraplength=360), "today": label(9, "#888888"),
                      "warning": label(10, "#ffcc00", True, wraplength=360)}
        self.table_on = table
        self.table = tk.Canvas(r, width=8 * CELL[0] + 2, height=3 * CELL[1] + 2, bg=BG, highlightthickness=0)
        self.shown = {}
        self.cards = None
        self._off = (0, 0)
        r.bind("<Button-1>", self._press)       # alt pencerelerdeki tıklamalar da buraya gelir
        r.bind("<B1-Motion>", self._drag)

    def _press(self, e):
        self._off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _drag(self, e):
        self.root.geometry(f"+{e.x_root - self._off[0]}+{e.y_root - self._off[1]}")

    def toggle_table(self):
        self.table_on = not self.table_on

    toggle_compact = toggle_table       # Panel ile aynı adlar

    def show(self, view, today="", mode=""):
        if mode and "Mod:" not in view.info:
            view.info = f"{view.info} | Mod: {mode}".lstrip(" |")
        texts = {k: getattr(view, k, "") for k in self.lines}
        texts["today"] = today
        if texts["warning"]:
            texts["warning"] = "⚠ " + texts["warning"]
        self.lines["text"].config(fg=COLORS.get(view.kind, "#dddddd"))
        table = self.table_on and getattr(view, "table", None)
        now = {**texts, "table": bool(table)}
        if {k: bool(v) for k, v in now.items()} != {k: bool(v) for k, v in self.shown.items()}:
            for w in (*self.lines.values(), self.table):        # görünen satırlar değişti: sırayla yeniden diz
                w.pack_forget()
            for k, w in self.lines.items():
                if k == "warning" and table:
                    self.table.pack(anchor="w", padx=14, pady=(2, 6))
                if texts[k]:
                    w.pack(anchor="w")
        for k, t in texts.items():
            if t != self.shown.get(k):
                self.lines[k].config(text=t)
        self.shown = now
        if table and table != self.cards:
            self._draw_table(*table)
            self.cards = table

    def _draw_table(self, field, gone):
        """3x8 kart tablosu: çıkan gri, sahadaki beyaz çerçeveli, destede kalan renkli."""
        c = self.table
        c.delete("all")
        for j, color in enumerate("BRY"):
            for n in range(1, 9):
                x, y = (n - 1) * CELL[0] + 1, j * CELL[1] + 1
                card = (n, color)
                c.create_rectangle(x + 1, y + 1, x + CELL[0] - 2, y + CELL[1] - 2, width=2 if card in field else 1,
                                   fill="#333333" if card in gone else CARD_COLORS[color],
                                   outline="white" if card in field else "#333333" if card in gone else CARD_COLORS[color])
                c.create_text(x + CELL[0] / 2, y + CELL[1] / 2, text=str(n), font=("Segoe UI", 8, "bold"),
                              fill="#666666" if card in gone else "#111111")


FRAME_GAP = 6           # kart ile çerçeve arası boşluk (px): vision.py'nin baktığı alana girmesin
FRAME_WIDTH = 3
DECK_SIZE = (44, 54)    # destenin yaklaşık boyutu (config'te yalnızca ortası var)
FRAME_COLORS = {"play": "#00e53c", "discard": "#ff2a1f", "deck": "#ffd800"}
KEY = "#010203"         # saydam sayılan renk


def outline(rect):
    """Kartın dışındaki çerçevenin (dış kenar) dikdörtgeni; kalınlığı içeri doğru FRAME_WIDTH."""
    d = FRAME_GAP + FRAME_WIDTH
    x, y, w, h = rect
    return [x - d, y - d, w + 2 * d, h + 2 * d]


def marks(view, slots, layout):
    """Çizilecek çerçeveler: ([ekran dikdörtgeni], renk). layout: o anki konumlarla config, pencere yoksa None."""
    color = FRAME_COLORS.get(view.kind)
    if not layout or not color:
        return [], None
    if view.kind == "deck":
        if not layout.get("deck"):
            return [], None
        (x, y), (w, h) = layout["deck"][:2], DECK_SIZE
        return [[x - w // 2, y - h // 2, w, h]], color
    return [layout["slots"][i] for i, c in enumerate(slots) if c in view.cards], color


class Frames:
    """Şeffaf, tıklamayı geçiren, her zaman üstte pencere (PLAN.md Seçenek B)."""
    STYLE = 0x80000 | 0x20 | 0x8000000 | 0x80       # LAYERED | TRANSPARENT | NOACTIVATE | TOOLWINDOW

    def __init__(self, root):
        self.top = t = tk.Toplevel(root, bg=KEY)
        t.overrideredirect(True)
        t.geometry("1x1+-5000+-5000")
        t.attributes("-topmost", True, "-transparentcolor", KEY)
        self.canvas = tk.Canvas(t, bg=KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.state = None
        t.update_idletasks()
        self._click_through()

    def style(self):
        return ctypes.windll.user32.GetWindowLongW(int(self.top.wm_frame(), 16), -20)

    def _click_through(self):
        """Stil uygulanamazsa pencereyi kapatıp hata verir: tıklamayı engelleyen bir çerçeve hiç olmasın."""
        if self.style() & self.STYLE != self.STYLE:
            ctypes.windll.user32.SetWindowLongW(int(self.top.wm_frame(), 16), -20, self.style() | self.STYLE)
            if self.style() & self.STYLE != self.STYLE:
                self.top.destroy()
                raise OSError("çerçeve penceresi tıklamayı geçirecek şekilde ayarlanamadı")

    def show(self, rects, color):
        if (rects, color) == self.state:
            return
        self.canvas.delete("all")
        if rects:
            boxes = [outline(r) for r in rects]
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
            self.top.geometry(f"{x1 - x0}x{y1 - y0}+{x0}+{y0}")
            for x, y, w, h in boxes:
                for a, b, c, d in ((0, 0, w, FRAME_WIDTH), (0, h - FRAME_WIDTH, w, h), (0, 0, FRAME_WIDTH, h), (w - FRAME_WIDTH, 0, w, h)):
                    self.canvas.create_rectangle(x - x0 + a, y - y0 + b, x - x0 + c, y - y0 + d, fill=color, width=0)
        self.top.update_idletasks()
        self._click_through()
        self.state = (rects, color)
