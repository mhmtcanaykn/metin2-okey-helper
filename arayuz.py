"""Öneri paneli (CustomTkinter). Yalnızca gösterir: okuma, takip ve solver helper.py / oneri.py'dedir.

model() görünümü düz bir sözlüğe çevirir (penceresiz test edilebilir); Panel onu çizer.
Panel'de bir hata olursa aynı pencere eski sade görünüme (overlay.Overlay) döner, öneriler sürer."""
import tkinter as tk

import customtkinter as ctk

import overlay
from oneri import percent

KEY = "#0b0d12"         # pencerenin saydam köşeleri
PANEL, LINE, TEXT, SOFT, DIM = "#171a21", "#2a2f3a", "#e7e9ee", "#c9ced8", "#a3abb9"
GOLD, SILVER, GAIN, WARN, WISH = "#f2c94c", "#c3cad6", "#7ee2a8", "#ffcc33", "#35d07f"
CARDS = {"B": ("#2f6fd6", "#ffffff", "#86adea"), "R": ("#d64545", "#ffffff", "#e99292"), "Y": ("#e9b824", "#1b1b1b", "#f4d980")}
GONE = ("#232731", "#5c6575")
ACTIONS = {"play": ("OYNA", "#1f9d55", "#ffffff"), "discard": ("AT", "#d64545", "#ffffff"), "deck": ("DESTEYE TIKLA", "#b7791f", "#ffffff"),
           "wait": ("", "#3a4150", TEXT), "finish": ("BİTİR", "#5b6bd6", "#ffffff"), "info": ("", "#3a4150", TEXT)}
WIDTH = 276             # panelin iç genişliği
FONT = "Segoe UI"
TR = {"B": "M", "R": "K", "Y": "S"}
SETTINGS = {"tablo": True, "istenen": True, "bitir": True}


def text(card):
    return f"{card[0]}{TR[card[1]]}"


def model(view, today="", mode="", settings=SETTINGS):
    """View -> çizilecek değerler."""
    kind, label = view.kind, view.text
    reason, cards, gain = view.why, list(view.cards), f"+{view.gain}" if view.gain else ""
    finish = view.finish if settings.get("bitir", True) else ""
    if label.startswith("✓"):
        label = label.split(",")[0]
        reason = "Bekle, yeni kart okunuyor. Öneri gelince tıkla."
    elif label.startswith("KART GELİYOR"):
        label, reason = "KART GELİYOR", "Bekle, yeni kart okunuyor. Öneri gelince tıkla."
    elif label.startswith("BİTİR"):
        kind, label, reason = "finish", "BİTİR", "Oynanacak üçlü kalmadı."
    elif kind == "deck":
        reason = "Desteden yeni kart aç."
    elif kind in ("play", "discard"):
        label = ACTIONS[kind][0]
    if finish and kind in ("play", "discard", "deck"):
        rest = " ".join(map(text, sorted(cards)))
        reason = finish + (f" Devam edersen: {label} {rest} {gain}".rstrip() if cards else "")
        kind, label, cards, gain = "finish", "BİTİR", [], ""
    wishes = view.wishes if settings.get("istenen", True) and kind != "finish" else None
    rows = [(w.card, f"{' '.join(map(text, w.triple))} +{w.points}" if w.triple else "hazırlık",
             f"{percent(view.gold)}→{percent(w.gold)}", f"{percent(view.silver)}→{percent(w.silver)}")
            for w in (wishes.cards if wishes else []) if view.gold is not None]
    useful = ""
    if wishes:
        useful = f"Sıradaki {'kart' if wishes.draws == 1 else f'{wishes.draws} kart'} işe yarar: {percent(wishes.useful)}"
    return dict(kind=kind, label=label, cards=sorted(cards), gain=gain, reason=reason or view.info * (not view.table),
                gold=view.gold, silver=view.silver, score=view.score, deck=view.deck, mode=mode, today=today, extra=view.extra,
                warning=view.warning, rows=rows, useful=useful, show_wishes=settings.get("istenen", True) and view.table is not None,
                table=view.table if settings.get("tablo", True) else None, wanted=frozenset(r[0] for r in rows))


def compact_line(m):
    parts = [] if m["gold"] is None else [f"Altın {percent(m['gold'])}", f"Gümüş+ {percent(m['silver'])}"]
    return " · ".join(parts + [f"Puan {m['score']}"])


class Panel:
    """Her zaman üstte, sürüklenebilir panel. show() hiçbir zaman hata yükseltmez."""

    def __init__(self, pos=(40, 40), settings=None, compact=False, master=None):
        ctk.set_appearance_mode("dark")
        self.settings = {**SETTINGS, **(settings or {})}
        self.compact, self.plain, self.error = compact, None, ""
        self.drawn, self.args = None, None
        self.values, self.packed, self.row_packed, self.table_drawn, self.view_now = {}, None, {}, None, None
        self.fonts = {}
        self.root = r = tk.Toplevel(master) if master else tk.Tk()
        r.title("Okey Yardımcı")
        r.overrideredirect(True)
        r.configure(bg=KEY)
        r.attributes("-topmost", True, "-transparentcolor", KEY)
        r.geometry(f"+{pos[0]}+{pos[1]}")
        r.bind("<Button-1>", self._press)
        r.bind("<B1-Motion>", self._drag)
        self._off = (0, 0)
        try:
            self._build()
        except Exception as e:
            self._fall_back(e)

    # --- pencere ---
    def _press(self, e):
        self._off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _drag(self, e):
        self.root.geometry(f"+{e.x_root - self._off[0]}+{e.y_root - self._off[1]}")

    def toggle_compact(self):
        self.compact, self.drawn = not self.compact, None
        if self.plain:
            self.plain.toggle_table()
        elif self.args:
            self.show(*self.args)

    def apply(self, **settings):
        """Ayarı çalışırken değiştirir."""
        self.settings.update(settings)
        self.drawn = None
        if self.args:
            self.show(*self.args)

    def _fall_back(self, e):
        self.error = f"Panel hatası, sade görünüm: {e!r}"
        for w in self.root.winfo_children():
            if not isinstance(w, tk.Toplevel):      # çerçeve penceresi kalsın
                w.destroy()
        for name in ("configure", "config"):        # CustomTkinter üst pencerenin bu işlevlerini değiştirir
            self.root.__dict__.pop(name, None)
        self.root.attributes("-transparentcolor", "")
        self.plain = overlay.Overlay(root=self.root)

    def show(self, view, today="", mode=""):
        self.args = (view, today, mode)
        if not self.plain:
            try:
                m = model(view, today, mode, self.settings)
                if m != self.drawn:
                    self._draw(m)
                    self.drawn = m
                return
            except Exception as e:
                self._fall_back(e)
        view.warning = view.warning or self.error
        try:
            self.plain.show(view, today, mode)
        except tk.TclError:         # pencere kapanıyor
            pass

    # --- çizim ---
    def _label(self, parent, size=13, color=TEXT, bold=False, **kw):
        kw.setdefault("height", 0)
        return ctk.CTkLabel(parent, text="", text_color=color, font=ctk.CTkFont(FONT, size, "bold" if bold else "normal"), **kw)

    def _chip(self, parent, w, h, size):
        return self._label(parent, size, bold=True, width=w, height=h, corner_radius=6, border_width=2)

    def _set(self, widget, **values):
        """Yalnızca değişeni uygular (CustomTkinter'da her configure yeniden çizim demek)."""
        old = self.values.setdefault(widget, {})
        new = {k: v for k, v in values.items() if old.get(k, self) != v}
        if new:
            widget.configure(**new)
            old.update(new)

    def _paint(self, chip, card):
        bg, fg, edge = CARDS[card[1]]
        self._set(chip, text=str(card[0]), fg_color=bg, text_color=fg, border_color=edge)

    def _build(self):
        box = lambda parent, **kw: ctk.CTkFrame(parent, fg_color="transparent", **kw)
        # normal görünüm
        self.full = ctk.CTkFrame(self.root, fg_color=PANEL, bg_color=KEY, border_color=LINE, border_width=1, corner_radius=14)
        self.body = body = box(self.full)
        body.pack(padx=16, pady=14)
        ctk.CTkFrame(body, width=WIDTH, height=1, fg_color=PANEL).pack()     # sabit genişlik
        self.head = head = box(body)
        self.badge = self._label(head, 20, bold=True, corner_radius=10, height=48)
        self.chips = [self._chip(head, 34, 48, 24) for _ in range(3)]
        self.gain = self._label(head, 18, GAIN, True)
        self.reason = self._label(body, 14, SOFT, wraplength=WIDTH, justify="left", anchor="nw", width=WIDTH, height=40)
        self.bars, self.meters = box(body), {}
        for i, (key, name, color) in enumerate((("gold", "Altın", GOLD), ("silver", "Gümüş+", SILVER))):
            n = self._label(self.bars, 13, color, True, width=58, anchor="w")
            n.configure(text=name)
            b = ctk.CTkProgressBar(self.bars, width=WIDTH - 58 - 48, height=8, corner_radius=4, fg_color=LINE, progress_color=color, border_width=0)
            p = self._label(self.bars, 13, bold=True, width=44, anchor="e")
            for c, w in enumerate((n, b, p)):
                w.grid(row=i, column=c, pady=2, padx=(0, 4 if c == 1 else 0))
            self.meters[key] = (b, p)
        self.rule = ctk.CTkFrame(body, width=WIDTH, height=1, fg_color=LINE)
        self.info = box(body)
        self.facts = [self._label(self.info, 13, DIM, width=WIDTH // 3, anchor=a) for a in ("w", "center", "e")]
        for w in self.facts:
            w.pack(side="left")
        self.wish = box(body)
        self.wish_title = self._label(self.wish, 12, DIM, width=WIDTH, anchor="w")
        self.wish_title.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 2))
        self.wish_rows = []
        for i in range(3):
            chip = self._chip(self.wish, 22, 26, 13)
            what = self._label(self.wish, 12, TEXT, True, width=116, anchor="w")
            odds = self._label(self.wish, 11, DIM, width=130, anchor="e", justify="right")
            for c, w in enumerate((chip, what, odds)):
                w.grid(row=i + 1, column=c, pady=1, padx=(0, 4 if c < 2 else 0))
            self.wish_rows.append((chip, what, odds))
        self.s = s = ctk.ScalingTracker.get_widget_scaling(self.root)
        self.table = tk.Canvas(body, width=round(WIDTH * s), height=round(76 * s), bg=PANEL, highlightthickness=0)
        self.extra = self._label(body, 13, "#7cc4ff", True, wraplength=WIDTH, justify="left", anchor="w")
        self.today = self._label(body, 12, DIM, wraplength=WIDTH, justify="left", anchor="w")
        self.warning = self._label(body, 13, WARN, True, wraplength=WIDTH, justify="left", anchor="w")
        # kompakt görünüm
        self.small = ctk.CTkFrame(self.root, fg_color=PANEL, bg_color=KEY, border_color=LINE, border_width=1, corner_radius=12)
        self.small_row = row = box(self.small)
        row.pack(padx=14, pady=10, anchor="w")
        self.small_badge = self._label(row, 18, bold=True, corner_radius=8, height=36)
        self.small_chips = [self._chip(row, 26, 36, 18) for _ in range(3)]
        self.small_gain = self._label(row, 16, GAIN, True)
        self.small_info = self._label(row, 13, DIM)
        self.small_note = self._label(self.small, 12, WARN, True, wraplength=420, justify="left", anchor="w")

    def _draw(self, m):
        big = not self.compact
        _, bg, fg = ACTIONS[m["kind"]]
        badge, chips, gain = (self.badge, self.chips, self.gain) if big else (self.small_badge, self.small_chips, self.small_gain)
        long = len(m["label"]) > 13
        size = 15 if long else 20 if big else 18
        font = self.fonts.setdefault(size, ctk.CTkFont(FONT, size, "bold"))
        self._set(badge, text=m["label"], fg_color=bg, text_color=fg, wraplength=WIDTH - 24 if long else 0, font=font)
        shape = (len(m["cards"]), bool(m["gain"]))
        fresh = self.row_packed.get(big) != shape       # satırdaki parça sayısı değişti: yeniden diz
        self.row_packed[big] = shape
        if fresh:
            for w in (badge, *chips, gain):
                w.pack_forget()
            badge.pack(side="left", padx=(0, 8), ipadx=2)
        for chip, card in zip(chips, m["cards"]):
            self._paint(chip, card)
            if fresh:
                chip.pack(side="left", padx=(0, 6))
        if m["gain"]:
            self._set(gain, text=m["gain"])
            if fresh:
                gain.pack(side="right" if big else "left", padx=(0, 0 if big else 8))
        (self._draw_full if big else self._draw_small)(m)
        if self.view_now != big:
            (self.small if big else self.full).pack_forget()
            (self.full if big else self.small).pack()
            self.view_now = big

    def _draw_small(self, m):
        self._set(self.small_info, text=compact_line(m))
        self.small_info.pack_forget()      # hep satırın sonunda
        self.small_info.pack(side="left")
        note = m["warning"] or m["extra"] or (m["reason"] if m["kind"] == "finish" else "")
        self.small_note.pack_forget()
        if note:
            self._set(self.small_note, text=note, text_color=WARN if m["warning"] else SOFT)
            self.small_note.pack(padx=14, pady=(0, 10), anchor="w")

    def _draw_full(self, m):
        self._set(self.reason, text=m["reason"])
        for key, (bar, pct) in self.meters.items():
            p = m[key]
            if self.values.setdefault(bar, {}).get("p", -1) != p:
                bar.set(p or 0)
                bar.configure(progress_color=(GOLD if key == "gold" else SILVER) if p else LINE)    # %0'da nokta kalmasın
                self.values[bar]["p"] = p
            self._set(pct, text="–" if p is None else percent(p))
        for w, t in zip(self.facts, (f"Puan {m['score']}", f"Deste {'–' if m['deck'] is None else m['deck']}", f"Mod {m['mode'] or '–'}")):
            self._set(w, text=t)
        self._set(self.wish_title, text="İstenen kartlar" + (f" · {m['useful']}" if m["useful"] else ""))
        for i, (chip, what, odds) in enumerate(self.wish_rows):
            if i < len(m["rows"]):
                card, triple, gold, silver = m["rows"][i]
                self._paint(chip, card)
                self._set(what, text=triple)
                self._set(odds, text=f"A {gold}  G {silver}")
            else:
                self._set(chip, text="", fg_color=PANEL, border_color=PANEL)
                self._set(what, text="")
                self._set(odds, text="")
        if m["table"] and (m["table"], m["wanted"]) != self.table_drawn:
            self.table_drawn = (m["table"], m["wanted"])
            self._draw_table(m["table"], m["wanted"])
        self._set(self.extra, text=m["extra"])
        self._set(self.today, text=m["today"])
        self._set(self.warning, text="⚠ " + m["warning"])
        game = m["table"] is not None or m["show_wishes"]
        parts = ((self.head, 0, True), (self.reason, 10, m["reason"] or game), (self.bars, 10, game), (self.rule, 10, game), (self.info, 8, game),
                 (self.wish, 10, m["show_wishes"]), (self.table, 10, m["table"]), (self.extra, 8, m["extra"]),
                 (self.today, 10, m["today"]), (self.warning, 8, m["warning"]))
        want = [bool(on) for _, _, on in parts]
        if want != self.packed:
            for w, _, _ in parts:
                w.pack_forget()
            for w, gap, on in parts:
                if on:
                    w.pack(anchor="w", fill="x" if w in (self.head, self.info) else "none", pady=(gap, 0))
            self.packed = want

    def _draw_table(self, table, wanted):
        """3x8 kalan kart tablosu: çıkan soluk, sahadaki beyaz çerçeveli, istenen yeşil çerçeveli."""
        field, gone = table
        c, s = self.table, self.s
        c.delete("all")
        w, h, gap = (WIDTH - 7 * 4) / 8, 22, 4
        for j, color in enumerate("BRY"):
            for n in range(1, 9):
                card = (n, color)
                bg, fg = GONE if card in gone else CARDS[color][:2]
                ring = "#ffffff" if card in field else WISH if card in wanted else ""
                x, y = (n - 1) * (w + gap), j * (h + gap) + 1
                c.create_rectangle(*(round(v * s) for v in (x + 1, y + 1, x + w - 2, y + h - 2)), fill=bg, outline=ring or bg, width=round(2 * s) + (ring == WISH))
                c.create_text(round((x + w / 2) * s), round((y + h / 2) * s), text=str(n), fill=fg, font=(FONT, -round(12 * s), "bold"))
