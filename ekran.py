"""Canlı ekran kaynağı: vision.LiveVision + kartların o anki ekran konumu + şüpheli okumaların görüntüsünü saklama."""
import glob
import os
import time

import cv2

import vision

SUSPECTS = os.path.join(vision.HERE, "supheli")
LOW, HIGH = 0.80, 0.92      # bu aralıktaki sayı skoru "emin değil" sayılır
LIMIT = 200                 # klasörde en fazla görüntü
AGAIN_S = 60                # aynı şüpheli okuma en sık bu kadar saniyede bir kaydedilir


# Puan kutusunun ortası, 1. slotun sol-üstüne göre [x, y, genişlik, yükseklik]. config.json'da "score" varsa o kullanılır.
SCORE_BOX = [204, 215, 32, 13]
SCORE_MATCH, SCORE_MARGIN = 0.75, 0.05


def read_score(img, cfg, digits):
    """Oyunun kendi puanı | None (emin değilse). Puanlar hep 10'un katıdır; tutmayan okuma reddedilir."""
    if not digits:
        return None
    x, y = cfg["slots"][0][:2]
    a, b, w, h = [round(v * cfg.get("scale", 1.0)) for v in SCORE_BOX]
    rect = cfg.get("score") or [x + a, y + b, w, h]
    if rect[0] < 0 or rect[1] < 0 or rect[0] + rect[2] > img.shape[1] or rect[1] + rect[3] > img.shape[0]:
        return None
    glyphs = vision.digit_glyphs(vision.crop(img, rect))
    if not 1 <= len(glyphs) <= 3:
        return None
    value = 0
    for g in glyphs:
        best = {}
        for d, t in digits:
            best[d] = max(best.get(d, -1.0), float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0, 0]))
        rank = sorted(((s, d) for d, s in best.items()), reverse=True)
        if rank[0][0] < SCORE_MATCH or (len(rank) > 1 and rank[0][0] - rank[1][0] < SCORE_MARGIN):
            return None
        value = value * 10 + rank[0][1]
    return value if value % 10 == 0 and value <= 800 and (len(glyphs) == 1) == (value == 0) else None


class Suspects:
    """Emin olunmayan slot/sayaç görüntülerini saklar; sonradan şablon eklemek için."""

    def __init__(self, directory=SUSPECTS, clock=time.monotonic):
        self.dir, self.clock = directory, clock
        self.previous = set()
        self.saved = {}         # (yer, okunan) -> son kayıt zamanı

    def find(self, reading, cfg, has_digits):
        """[(yer, okunan, skor, dikdörtgen)]"""
        out = []
        for i, (card, score, rect) in enumerate(zip(reading.slots, reading.scores, cfg["slots"]), 1):
            if card == vision.UNKNOWN:
                out.append((f"slot{i}", "taninmadi", score, rect))
            elif card and LOW <= score <= HIGH:
                out.append((f"slot{i}", vision.card_text(card), score, rect))
        if reading.count is None and has_digits and cfg.get("counter"):
            out.append(("sayac", "okunamadi", 0.0, cfg["counter"]))
        return out

    def check(self, img, reading, cfg, has_digits=True):
        """Art arda iki okumada aynı kalan (animasyon olmayan) şüphelileri kaydeder."""
        found = self.find(reading, cfg, has_digits)
        now = self.clock()
        for where, value, score, rect in found:
            key = (where, value)
            if key in self.previous and now - self.saved.get(key, -AGAIN_S) >= AGAIN_S:
                self.saved[key] = now
                os.makedirs(self.dir, exist_ok=True)
                name = f"{time.strftime('%Y%m%d-%H%M%S')}_{where}_{score:.2f}_{value}.png"
                vision.imwrite(os.path.join(self.dir, name), vision.crop(img, rect, vision.PAD))
                self._trim()
        self.previous = {f[:2] for f in found}

    def _trim(self):
        files = sorted(glob.glob(os.path.join(glob.escape(self.dir), "*_slot*.png"))
                       + glob.glob(os.path.join(glob.escape(self.dir), "*_sayac*.png")), key=os.path.basename)
        for p in files[:-LIMIT]:
            os.remove(p)


class Source(vision.LiveVision):
    def __init__(self, *args, suspects=None, **kw):
        super().__init__(*args, **kw)
        self.suspects = suspects or Suspects()

    def read(self):
        got = self.capture()
        if got is None:
            return vision.Reading([None] * len(self.base["slots"]), found=False)
        img, self.vision.cfg = got
        reading = self.vision.read(img)
        try:
            reading.score = read_score(img, self.vision.cfg, self.vision.digits)
        except Exception:       # puan yalnızca denetim için; kart okumasını durdurmasın
            reading.score = None
        try:
            self.suspects.check(img, reading, self.vision.cfg, bool(self.vision.digits))
        except Exception:       # yalnızca hata ayıklama kaydı; okumayı durdurmasın
            pass
        return reading

    def layout(self):
        """Kartların ve destenin şu anki ekran konumları (config biçiminde) | None: pencere bulunamadı"""
        if self.locator is None:
            return self.base
        return self._config_at(self.pos) if self.pos is not None else None
