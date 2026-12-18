"""Kalibrasyonun penceresiz kısmı (sihirbaz.py bunu kullanır). Oyuna hiçbir şey göndermez.

Çalışma geçici bir klasörde yapılır; commit() çağrılana kadar config.json ve templates/ değişmez,
commit() de eskilerini önce yedekler."""
import json
import os
import shutil
import tempfile
import time

import ekran
import vision
import yollar

CONFIG, TEMPLATES = vision.CONFIG, vision.TEMPLATES
BACKUPS = os.path.join(yollar.DATA, "yedek", "kalibrasyon")
# Ölçek 1'de, 1. kartın sol-üstüne göre yerler
SPAN = 235                  # 1. ve 5. kartın sol kenarları arası
DECK, COUNTER = (25, 199), (72, 216, 19, 12)
NAMES = ["Kart 1", "Kart 2", "Kart 3", "Kart 4", "Kart 5", "Sayaç", "Puan", "Deste"]


def status(config=CONFIG, templates=TEMPLATES):
    """(durum, açıklama); durum: 'tamam' | 'eksik' | 'yok'"""
    try:
        v = vision.Vision(vision.load_config(config), templates)
        if len(v.cfg["slots"]) != 5:
            raise ValueError
    except FileNotFoundError:
        return "yok", "Yapılmamış"
    except Exception:
        return "yok", "Bozuk, yeniden yap"
    cards = sorted(set(range(1, 9)) - v.known_numbers())
    digits = sorted(set(range(10)) - {d for d, _ in v.digits})
    if cards:
        return "eksik", f"Eksik kart: {', '.join(map(str, cards))}"
    if digits:
        return "eksik", f"Eksik sayaç rakamı: {', '.join(map(str, digits))}"
    return "tamam", "Tamam"


class Calibration:
    def __init__(self, config=CONFIG, templates=TEMPLATES, backups=BACKUPS):
        self.config, self.templates, self.backups = config, templates, backups
        self._temp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self._temp.name, "templates")
        shutil.copytree(templates, self.dir) if os.path.isdir(templates) else os.makedirs(self.dir)
        try:
            self.cfg = vision.load_config(config)           # ekran koordinatında
        except (OSError, ValueError):
            self.cfg = None
        self.img, self.origin, self.vision = None, (0, 0), None

    def close(self):
        self._temp.cleanup()

    # --- ekran görüntüsü ---
    def use_image(self, img, origin=(0, 0)):
        """img: ekran görüntüsü, origin: sol-üst köşesinin ekran koordinatı"""
        self.img, self.origin = img, tuple(origin)

    @property
    def local(self):
        """Görüntü koordinatında config"""
        return vision.shifted(self.cfg, -self.origin[0], -self.origin[1])

    def locate(self):
        """Okey penceresini daha önceki (ya da hazır) kalibrasyonla bulur ve konumları oraya taşır. Bulunduysa True."""
        if not self.cfg or not self.cfg.get("anchors") or self.img is None:
            return False
        finder = vision.Locator(self.cfg["anchors"], self.dir)
        if len(finder.anchors) < 2:
            return False
        pos = finder.find(self.img)
        if pos is None:
            return False
        x, y = self.cfg["slots"][0][:2]
        self.cfg = vision.shifted(self.cfg, pos[0] + self.origin[0] - x, pos[1] + self.origin[1] - y)
        return True

    # --- konumlar (görüntü koordinatında) ---
    def mark(self, first, last):
        """1. ve 5. kartın dikdörtgeninden bütün konumları yerleştirir. Olmayacak işaretlerde ValueError."""
        if last[0] < first[0]:
            first, last = last, first
        w, h = round((first[2] + last[2]) / 2), round((first[3] + last[3]) / 2)
        cx = [r[0] + r[2] / 2 for r in (first, last)]
        cy = [r[1] + r[3] / 2 for r in (first, last)]
        span = cx[1] - cx[0]
        if span < 4 * w or abs(cy[1] - cy[0]) > h / 2 or not 0.5 < first[2] / last[2] < 2 or not 0.5 < first[3] / last[3] < 2:
            raise ValueError("İşaretlenen kartlar birbirine uymuyor. Soldaki ilk kartı ve sağdaki son kartı çevrele.")
        s = span / SPAN
        if abs(s - 1) <= 0.04:      # Metin2 arayüzü normalde sabit piksel boyutundadır: fark el kaymasıdır
            s = 1.0
        slots = [[round(cx[0] + span * i / 4 - w / 2), round(cy[0] + (cy[1] - cy[0]) * i / 4 - h / 2), w, h] for i in range(5)]
        x, y = slots[0][:2]
        old = (self.cfg or {}).get("scale", 1.0)
        if self.cfg and abs(s / old - 1) > 0.04:        # arayüz boyutu değişmiş: eski kart görüntüleri uymaz
            self._forget(("sayi", "bos", "renk"))
        local = {"slots": slots, "deck": [round(x + DECK[0] * s), round(y + DECK[1] * s)],
                 "counter": [round(x + COUNTER[0] * s), round(y + COUNTER[1] * s), round(COUNTER[2] * s), round(COUNTER[3] * s)],
                 "score": [round(x + v * s) if i == 0 else round(y + v * s) if i == 1 else round(v * s) for i, v in enumerate(ekran.SCORE_BOX)],
                 "match_threshold": vision.MATCH_THRESHOLD, "scale": round(s, 3)}
        self.cfg = vision.shifted(local, *self.origin)

    def adjust(self, name, rect):
        """Tek bir yeri düzeltir (görüntü koordinatında dikdörtgen)."""
        x, y, w, h = rect
        x, y = x + self.origin[0], y + self.origin[1]
        i = NAMES.index(name)
        if i < 5:
            sw, sh = self.cfg["slots"][i][2:]           # boyut ortak kalsın: kart görüntüleri bütün yerlerde kullanılır
            slots = [list(r) for r in self.cfg["slots"]]
            slots[i] = [round(x + w / 2 - sw / 2), round(y + h / 2 - sh / 2), sw, sh]
            self.cfg = dict(self.cfg, slots=slots)
        elif name == "Sayaç":
            self.cfg = dict(self.cfg, counter=[x, y, w, h])
        elif name == "Puan":
            self.cfg = dict(self.cfg, score=[x, y, w, h])
        else:
            self.cfg = dict(self.cfg, deck=[x + w // 2, y + h // 2])

    def boxes(self):
        """[(ad, görüntü koordinatında dikdörtgen)]"""
        c, s = self.local, self.cfg.get("scale", 1.0)
        out = list(zip(NAMES, c["slots"]))
        if c.get("counter"):
            out.append(("Sayaç", c["counter"]))
        if c.get("score"):
            out.append(("Puan", c["score"]))
        if c.get("deck"):
            w, h = round(44 * s), round(54 * s)
            out.append(("Deste", [c["deck"][0] - w // 2, c["deck"][1] - h // 2, w, h]))
        return out

    def fits(self):
        H, W = self.img.shape[:2]
        return all(vision.inside(r, [0, 0, W, H]) for _, r in self.boxes()[:6])

    def save_anchors(self):
        """Pencere taşınınca bulunabilsin diye masanın köşe süslemelerini kaydeder. Takip kurulduysa True."""
        self.cfg = dict(self.cfg, anchors=vision.save_anchors(self.img, self.local, self.dir))
        return len(self.cfg["anchors"]) >= 2

    # --- kartlar ve sayaç ---
    def read(self):
        self.vision = vision.Vision(self.local, self.dir)
        return self.vision.read(self.img)

    def teach_card(self, slot, number=None, color=None):
        """number=None: boş yer. color: yalnızca renk yanlış okunuyorsa ('B','R','Y')"""
        rect = self.local["slots"][slot]
        v = vision.Vision(self.local, self.dir)
        v.learn_empty(self.img, rect) if number is None else v.learn_card(self.img, rect, number, color)

    def teach_count(self, value):
        """Sayaç rakamlara ayrılamazsa False"""
        return vision.Vision(self.local, self.dir).learn_count(self.img, value)

    def missing(self):
        """(eksik kart sayıları, eksik sayaç rakamları)"""
        v = vision.Vision(self.local, self.dir)
        return sorted(set(range(1, 9)) - v.known_numbers()), sorted(set(range(10)) - {d for d, _ in v.digits})

    def _forget(self, kinds):
        for f in os.listdir(self.dir):
            if f.split("_")[0] in kinds:
                os.remove(os.path.join(self.dir, f))

    # --- kayıt ---
    def commit(self):
        """Eski kalibrasyonu yedekleyip yenisini yerine koyar. Yedek klasörünü (yoksa None) döndürür."""
        backup = None
        if os.path.exists(self.config):
            backup = os.path.join(self.backups, time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(backup, exist_ok=True)
            shutil.copy(self.config, backup)
            if os.path.isdir(self.templates):
                shutil.copytree(self.templates, os.path.join(backup, "templates"), dirs_exist_ok=True)
        os.makedirs(self.templates, exist_ok=True)
        new = set(os.listdir(self.dir))
        for f in new:
            shutil.copy(os.path.join(self.dir, f), os.path.join(self.templates, f))
        for f in set(os.listdir(self.templates)) - new:
            if f.endswith(".png"):
                os.remove(os.path.join(self.templates, f))
        temp = self.config + ".tmp"
        with open(temp, "w", encoding="utf-8") as fp:
            json.dump(self.cfg, fp, indent=2)
        os.replace(temp, self.config)
        return backup
