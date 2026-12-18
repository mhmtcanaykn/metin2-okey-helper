"""Ekran görüntüsü -> 5 slottaki kartlar + destede kalan kart sayısı. Yalnızca OKUR.

Kart = renk + sayı, ayrı ayrı okunur:
  renk : kart ortasının HSV ortalaması (koyu rakam pikselleri hariç) -> mavi / sarı / kırmızı
  sayı : kart ortasındaki rakam bölgesi, parlaklık (V) kanalında 8 şablonla eşleme (renkten bağımsız)
Kart ortası renksizse slot boştur. Şablonlar (templates/): sayi_3_1.png, bos_1.png, renk_R_1.png, rakam_7_1.png
Pencerenin yeri çapa görüntüleriyle (capa_1.png ...) bulunur; taşınırsa tüm konumlar birlikte kayar.

python vision.py            : ekranı bir kez okur, skorları yazar, gördüğünü vision_debug.png'ye kaydeder
python vision.py resim.png  : aynısını kayıtlı tam ekran görüntüsüyle yapar
"""
import ctypes
import glob
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

import yollar

HERE = yollar.DATA
CONFIG = os.path.join(HERE, "config.json")
TEMPLATES = os.path.join(HERE, "templates")
UNKNOWN = "?"            # slotta bir şey var ama tanınmadı
MATCH_THRESHOLD = 0.88   # sayı şablonu benzerliği (wiki kartlarında doğru >= 0.98, 3/8 karışması <= 0.79)
MARGIN = 0.04            # en iyi iki sayı bundan yakınsa "tanınmadı"
CENTER = (0.2, 0.2, 0.6, 0.6)               # kartın ortası (x, y, genişlik, yükseklik oranı)
HUES = {"R": 0.0, "Y": 26.0, "B": 100.0}    # OpenCV ton değeri (0-180); renk_*.png varsa oradan öğrenilir
HUE_TOLERANCE = 20.0
MIN_COLORED = 0.35       # orta bölgede en az bu oranda renkli piksel yoksa kart yok
EMPTY_RMS = 15.0         # boş slot şablonuna ortalama piksel farkı
DIGIT_THRESHOLD = 0.60
PAD = 6                  # slot çevresinde aranan pay (piksel): işaretleme kaymasını tolere eder

_LETTER = {"B": "B", "M": "B", "R": "R", "K": "R", "Y": "Y", "S": "Y"}
_TR = {"B": "M", "R": "K", "Y": "S"}


def set_dpi_aware():
    """Fare konumu ile ekran görüntüsü aynı piksel sistemini kullansın (Windows ölçekleme %125 vb.)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass


def parse_card(text):
    """'3R', '3k', 'K3' -> (3, 'R'); geçersizse None. B/M=mavi, R/K=kırmızı, Y/S=sarı."""
    t = text.strip().upper()
    m = re.fullmatch(r"([1-8])\s*([BMRKYS])", t) or re.fullmatch(r"([BMRKYS])\s*([1-8])", t)
    if not m:
        return None
    a, b = m.groups()
    return (int(a), _LETTER[b]) if a.isdigit() else (int(b), _LETTER[a])


def parse_label(text):
    """Etiket: '3' -> (3, None) (renk otomatik), '3R' -> (3, 'R'); geçersizse None."""
    t = text.strip()
    return (int(t), None) if re.fullmatch("[1-8]", t) else parse_card(t)


def card_text(card):
    return f"{card[0]}{_TR[card[1]]}"


def imread(path):     # cv2.imread Windows'ta Türkçe karakterli yolu açamaz
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def imwrite(path, img):
    cv2.imencode(".png", img)[1].tofile(path)


def load_config(path=CONFIG):
    with open(path, encoding="utf-8") as fp:
        return json.load(fp)


def crop(img, rect, pad=0):
    """Bölgeyi kırpar; görüntü dışına taşan pay kenar pikseliyle doldurulur."""
    x, y, w, h = rect
    H, W = img.shape[:2]
    ys = np.clip(np.arange(y - pad, y + h + pad), 0, H - 1)
    xs = np.clip(np.arange(x - pad, x + w + pad), 0, W - 1)
    return img[np.ix_(ys, xs)]


def center(rect):
    x, y, w, h = rect
    a, b, c, d = CENTER
    return [round(x + a * w), round(y + b * h), round(c * w), round(d * h)]


def mean_hue(img):
    """Renkli piksellerin dairesel ton ortalaması (0-180); renkli piksel azsa None."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float64)
    hsv = hsv[(hsv[:, 1] > 90) & (hsv[:, 2] > 70)]
    if len(hsv) < MIN_COLORED * img.shape[0] * img.shape[1]:
        return None
    # Kırmızı 0/180 sınırında olduğu için düz ortalama yanlış olur; açı olarak ortala.
    a = np.angle(np.sum(hsv[:, 1] * np.exp(1j * np.pi * hsv[:, 0] / 90)))
    return float(a * 90 / np.pi % 180)


def hue_distance(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def value_channel(img):
    return img.max(axis=2)


def digit_glyphs(img):
    """Sayaç görüntüsünü rakamlara böler; soldan sağa 32x24 ikili şekiller döndürür."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if g.std() < 8:
        return []
    g = cv2.resize(g, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    border = np.concatenate([b[0], b[-1], b[:, 0], b[:, -1]])
    if border.mean() > 127:     # arka plan açık renkse ters çevir: yazı beyaz olsun
        b = 255 - b
    n, lab, st, _ = cv2.connectedComponentsWithStats(b)
    boxes = sorted(tuple(int(q) for q in st[i][:4]) + (i,) for i in range(1, n)
                   if st[i][3] >= 0.35 * b.shape[0] and st[i][4] >= 0.01 * b.size)
    if boxes:
        tallest = max(x[3] for x in boxes)
        boxes = [x for x in boxes if x[3] >= 0.7 * tallest]
    out = []
    for x, y, w, h, i in boxes:
        m = np.where(lab[y:y + h, x:x + w] == i, 255, 0).astype(np.uint8)
        m = cv2.resize(m, (max(1, min(24, round(w * 32 / h))), 32), interpolation=cv2.INTER_AREA)
        c = np.zeros((32, 24), np.uint8)
        x0 = (24 - m.shape[1]) // 2
        c[:, x0:x0 + m.shape[1]] = m
        out.append(c)
    return out


@dataclass
class Reading:
    slots: list                 # her slot: (sayı, renk) | None (boş) | UNKNOWN
    count: int | None = None    # destede kalan kart; okunamadıysa None
    scores: list = field(default_factory=list)
    found: bool = True          # okey penceresi ekranda bulundu mu


class Vision:
    def __init__(self, config=None, templates=TEMPLATES):
        self.cfg = config or load_config()
        self.threshold = self.cfg.get("match_threshold", MATCH_THRESHOLD)
        self.dir = templates
        self.reload()

    def reload(self):
        self.numbers, self.empty, self.digits = [], [], []
        learned = {}
        for p in sorted(glob.glob(os.path.join(glob.escape(self.dir), "*.png"))):
            name = os.path.splitext(os.path.basename(p))[0].split("_")
            img = imread(p)
            if name[0] == "bos":
                self.empty.append(img)
            elif name[0] == "rakam":
                self.digits.append((int(name[1]), value_channel(img)))
            elif name[0] == "sayi":
                self.numbers.append((int(name[1]), value_channel(img)))
            elif name[0] == "renk":
                learned[name[1]] = mean_hue(img)    # aynı renkten birden çok varsa sonuncusu
        self.hues = {**HUES, **{c: h for c, h in learned.items() if h is not None}}

    def known_numbers(self):
        return {n for n, _ in self.numbers}

    def read_color(self, img, rect):
        """'B' | 'R' | 'Y' | None (renksiz ya da başka renk)"""
        h = mean_hue(crop(img, center(rect)))
        if h is None:
            return None
        d, c = min((hue_distance(h, ref), c) for c, ref in self.hues.items())
        return c if d <= HUE_TOLERANCE else None

    def read_number(self, img, rect):
        """(sayı | None, skor)"""
        search = value_channel(crop(img, center(rect), PAD))
        best = {}
        for n, tpl in self.numbers:
            if tpl.shape[0] <= search.shape[0] and tpl.shape[1] <= search.shape[1]:
                s = float(np.nan_to_num(cv2.matchTemplate(search, tpl, cv2.TM_CCOEFF_NORMED),
                                        nan=0, posinf=0, neginf=0).max())
                best[n] = max(best.get(n, 0.0), s)
        rank = sorted(((s, n) for n, s in best.items()), reverse=True)
        if not rank:
            return None, 0.0
        s, n = rank[0]
        sure = s >= self.threshold and (len(rank) == 1 or s - rank[1][0] >= MARGIN)
        return (n if sure else None), s

    def is_empty(self, img, rect):
        """Öğretilmiş boş slot görüntüsüne benziyor mu?"""
        search = crop(img, rect, PAD)
        for tpl in self.empty:
            if tpl.shape[0] <= search.shape[0] and tpl.shape[1] <= search.shape[1]:
                sq = cv2.matchTemplate(search, tpl, cv2.TM_SQDIFF).min()
                if np.sqrt(max(sq, 0) / tpl.size) < EMPTY_RMS:
                    return True
        return False

    def read_slot(self, img, rect):
        """(kart | None | UNKNOWN, sayı skoru)"""
        if self.is_empty(img, rect):
            return None, 0.0
        color = self.read_color(img, rect)
        if color is None:
            return None, 0.0
        n, s = self.read_number(img, rect)
        return ((n, color) if n else UNKNOWN), s

    def read_count(self, img):
        rect = self.cfg.get("counter")
        if not rect or not self.digits:
            return None
        glyphs = digit_glyphs(crop(img, rect))
        if not 1 <= len(glyphs) <= 2:
            return None
        n = 0
        for g in glyphs:
            s, d = max((float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0, 0]), d) for d, t in self.digits)
            if s < DIGIT_THRESHOLD:
                return None
            n = n * 10 + d
        return n if n <= 24 else None

    def read(self, img):
        res = [self.read_slot(img, r) for r in self.cfg["slots"]]
        return Reading([c for c, _ in res], self.read_count(img), [s for _, s in res])

    # --- kalibrasyon kayıtları ---
    def _save(self, prefix, img):
        os.makedirs(self.dir, exist_ok=True)
        used = [int(os.path.splitext(f)[0].rsplit("_", 1)[1]) for f in os.listdir(self.dir)
                if f.startswith(prefix + "_") and f.endswith(".png")]
        imwrite(os.path.join(self.dir, f"{prefix}_{max(used, default=0) + 1:02d}.png"), img)
        self.reload()

    def learn_card(self, img, rect, number, color=None):
        """Sayı şablonunu kaydeder; verilen renk okunandan farklıysa rengi de öğrenir."""
        if color and color != self.read_color(img, rect):
            self._save(f"renk_{color}", crop(img, center(rect)))
        self._save(f"sayi_{number}", crop(img, center(rect)))

    def learn_empty(self, img, rect):
        self._save("bos", crop(img, rect))

    def learn_count(self, img, value):
        """Sayaçtaki rakamları öğrenir; görüntü beklenen sayıda rakama bölünemezse False."""
        glyphs = digit_glyphs(crop(img, self.cfg["counter"]))
        if len(glyphs) != len(str(value)):
            return False
        for d, g in zip(str(value), glyphs):
            self._save(f"rakam_{d}", g)
        return True


# Masanın köşe süslemeleri: 1. slotun sol-üstüne göre [x, y, genişlik, yükseklik]. Kartlardan ve puandan etkilenmezler.
ANCHOR_BOXES = ([8, 70, 56, 44], [8, 116, 56, 42], [204, 70, 54, 36], [204, 126, 54, 32])
ANCHOR_THRESHOLD = 0.80     # en iyi çapa
ANCHOR_CONFIRM = 0.70       # onu aynı konumda doğrulayan ikinci çapa


def anchor_boxes(cfg):
    """Çapa dikdörtgenleri, arayüz ölçeğine göre ("scale" yoksa 1)."""
    s = cfg.get("scale", 1.0)
    return [[round(v * s) for v in box] for box in ANCHOR_BOXES]


def save_anchors(img, cfg, directory=TEMPLATES):
    """Çapaları img'den (cfg ile aynı koordinatta) kaydeder; config'e yazılacak listeyi döndürür."""
    os.makedirs(directory, exist_ok=True)
    x0, y0 = cfg["slots"][0][:2]
    out = []
    for k, (dx, dy, w, h) in enumerate(anchor_boxes(cfg), 1):
        x, y = x0 + dx, y0 + dy
        if x < 0 or y < 0 or x + w > img.shape[1] or y + h > img.shape[0]:
            continue
        patch = crop(img, [x, y, w, h])
        if cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).std() < 8:      # düz alan ayırt edici değil
            continue
        imwrite(os.path.join(directory, f"capa_{k}.png"), patch)
        out.append({"file": f"capa_{k}.png", "offset": [dx, dy]})
    return out


class Locator:
    """Okey penceresini çapalarla bulur. Konum = 1. slotun sol-üst köşesi."""

    def __init__(self, anchors, directory=TEMPLATES):
        self.anchors = []
        for a in anchors:
            p = os.path.join(directory, a["file"])
            if os.path.exists(p):
                self.anchors.append((cv2.cvtColor(imread(p), cv2.COLOR_BGR2GRAY), tuple(a["offset"])))

    def _near(self, gray, anchor, pos, r=2):
        """Çapanın beklenen yerin ±r piksel çevresindeki (skor, düzeltilmiş konum) değeri."""
        tpl, (dx, dy) = anchor
        h, w = tpl.shape
        x, y = pos[0] + dx - r, pos[1] + dy - r
        x0, y0 = max(x, 0), max(y, 0)
        part = gray[y0:max(y + h + 2 * r, 0), x0:max(x + w + 2 * r, 0)]
        if part.shape[0] < h or part.shape[1] < w:
            return 0.0, pos
        _, s, _, (mx, my) = cv2.minMaxLoc(self._match(part, tpl))
        return s, (x0 + mx - dx, y0 + my - dy)

    @staticmethod
    def _match(img, tpl):
        return np.nan_to_num(cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED), nan=0, posinf=0, neginf=0)

    def _confirmed(self, gray, pos):
        """İki çapa bu konumda (biri yüksek, biri onay eşiğinde) uyuşuyor mu? Konum | None"""
        hits = sorted((self._near(gray, a, pos) for a in self.anchors), reverse=True)
        if len(hits) >= 2 and hits[0][0] >= ANCHOR_THRESHOLD and hits[1][0] >= ANCHOR_CONFIRM:
            (_, p), (_, q) = hits[:2]
            if abs(p[0] - q[0]) <= 1 and abs(p[1] - q[1]) <= 1:
                return p
        return None

    def verify(self, img, pos):
        """Pencere hâlâ bu konumda mı? (hızlı, yalnızca yakın çevre)"""
        return self._confirmed(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), pos)

    def find(self, img):
        """Tüm görüntüde arar: konum | None"""
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        for tpl, (dx, dy) in self.anchors:
            if tpl.shape[0] > gray.shape[0] or tpl.shape[1] > gray.shape[1]:
                continue
            _, s, _, (x, y) = cv2.minMaxLoc(self._match(gray, tpl))
            if s >= ANCHOR_THRESHOLD:
                pos = self._confirmed(gray, (x - dx, y - dy))
                if pos:
                    return pos
        return None


class Screen:
    """Ekranın istenen dikdörtgenini yakalar (mutlak ekran koordinatı; çoklu monitörde negatif olabilir)."""

    def __init__(self):
        import mss
        self.sct = (getattr(mss, "MSS", None) or mss.mss)()
        m = self.sct.monitors[0]
        self.bounds = [m["left"], m["top"], m["width"], m["height"]]

    def grab(self, rect):
        x, y, w, h = rect
        return np.array(self.sct.grab({"left": x, "top": y, "width": w, "height": h}))[:, :, :3].copy()


def inside(rect, bounds):
    return (rect[0] >= bounds[0] and rect[1] >= bounds[1] and rect[0] + rect[2] <= bounds[0] + bounds[2]
            and rect[1] + rect[3] <= bounds[1] + bounds[3])


def shifted(cfg, dx, dy):
    """Tüm konumları kaydırılmış config kopyası."""
    mv = lambda r: [r[0] + dx, r[1] + dy, *r[2:]] if r else r
    return dict(cfg, slots=[mv(r) for r in cfg["slots"]], counter=mv(cfg.get("counter")), deck=mv(cfg.get("deck")),
                **({"score": mv(cfg["score"])} if cfg.get("score") else {}))


def needed_box(cfg, bounds, anchors=True):
    """Slotları, sayacı ve (varsa) çapaları içeren dikdörtgen, ekranla kırpılmış."""
    x0, y0 = cfg["slots"][0][:2]
    rects = [r for r in cfg["slots"] + [cfg.get("counter"), cfg.get("score")] if r]
    if anchors and cfg.get("anchors"):
        rects += [[x0 + dx, y0 + dy, w, h] for dx, dy, w, h in anchor_boxes(cfg)]
    a = max(min(r[0] for r in rects) - 2 * PAD, bounds[0])
    b = max(min(r[1] for r in rects) - 2 * PAD, bounds[1])
    c = min(max(r[0] + r[2] for r in rects) + 2 * PAD, bounds[0] + bounds[2])
    d = min(max(r[1] + r[3] for r in rects) + 2 * PAD, bounds[1] + bounds[3])
    return [a, b, c - a, d - b]


class LiveVision:
    """Okey penceresini bulur, ekranı yakalar ve okur: read() -> Reading (bulunamazsa found=False).

    config'de çapa yoksa ya da fixed=True ise kalibrasyondaki sabit konum kullanılır.
    """
    SEARCH_EVERY = 1.0      # tam ekran araması pahalı: en sık saniyede bir

    def __init__(self, cfg=None, templates=TEMPLATES, screen=None, fixed=False):
        self.base = cfg or load_config()
        self.screen = screen or Screen()
        self.vision = Vision(self.base, templates)
        self.locator = None
        if self.base.get("anchors") and not fixed:
            self.locator = Locator(self.base["anchors"], templates)
            if len(self.locator.anchors) < 2:
                self.locator = None
        self.home = tuple(self.base["slots"][0][:2])
        self.pos = self.home        # önce kalibrasyondaki yere bak
        self._next_search = 0.0

    def _config_at(self, pos):
        return shifted(self.base, pos[0] - self.home[0], pos[1] - self.home[1])

    def _grab_at(self, pos):
        """(görüntü, görüntü koordinatında config, sol-üst) | None: gereken alan ekran dışında"""
        cfg = self._config_at(pos)
        if not all(inside(r, self.screen.bounds) for r in cfg["slots"] + [cfg.get("counter")] if r):
            return None
        box = needed_box(cfg, self.screen.bounds)
        return self.screen.grab(box), shifted(cfg, -box[0], -box[1]), box[:2]

    def _verified(self, pos):
        got = self._grab_at(pos)
        if got is None:
            return None
        img, cfg, (ox, oy) = got
        p = self.locator.verify(img, tuple(cfg["slots"][0][:2]))
        if p is None:
            return None
        dx, dy = p[0] - cfg["slots"][0][0], p[1] - cfg["slots"][0][1]
        self.pos = (pos[0] + dx, pos[1] + dy)
        return img, shifted(cfg, dx, dy)

    def capture(self):
        """(görüntü, görüntü koordinatında config) | None: pencere bulunamadı"""
        if self.locator is None:
            got = self._grab_at(self.home)
            return got[:2] if got else None
        if self.pos is not None:
            got = self._verified(self.pos)
            if got:
                return got
            self.pos = None
        if time.monotonic() < self._next_search:
            return None
        self._next_search = time.monotonic() + self.SEARCH_EVERY
        p = self.locator.find(self.screen.grab(self.screen.bounds))
        return self._verified((p[0] + self.screen.bounds[0], p[1] + self.screen.bounds[1])) if p else None

    def read(self):
        got = self.capture()
        if got is None:
            return Reading([None] * len(self.base["slots"]), found=False)
        img, self.vision.cfg = got
        return self.vision.read(img)


def main():
    set_dpi_aware()
    if not os.path.exists(CONFIG):
        sys.exit("config.json yok: önce python calibrate.py")
    cfg = load_config()
    if len(sys.argv) > 1:
        img, v = imread(sys.argv[1]), Vision(cfg)
        if cfg.get("anchors"):
            pos = Locator(cfg["anchors"]).find(img)
            if pos is None:
                sys.exit("Okey penceresi bulunamadı")
            v.cfg = shifted(cfg, pos[0] - cfg["slots"][0][0], pos[1] - cfg["slots"][0][1])
    else:
        live = LiveVision(cfg)
        got = live.capture() or live.capture()
        if got is None:
            sys.exit("Okey penceresi bulunamadı (oyun penceresi açık ve önünde başka pencere yok mu?)")
        img, v = got[0], live.vision
        v.cfg = got[1]
        print("pencere konumu: kalibrasyona göre kayma", (live.pos[0] - live.home[0], live.pos[1] - live.home[1])
              if live.locator else "(sabit konum, çapa yok)")
    r = v.read(img)
    for i, (c, s) in enumerate(zip(r.slots, r.scores), 1):
        print(f"slot {i}: {'BOŞ' if c is None else 'TANINMADI' if c == UNKNOWN else card_text(c):10s} skor {s:.2f}")
    print("kalan kart:", r.count if r.count is not None else "okunamadı")
    img = img.copy()
    for rect in v.cfg["slots"] + [v.cfg.get("counter")]:
        if rect:
            x, y, w, h = rect
            cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 1)
    imwrite(os.path.join(HERE, "vision_debug.png"), img)
    print("görüntü: vision_debug.png (yeşil kutular kartların üstünde olmalı)")


if __name__ == "__main__":
    main()
