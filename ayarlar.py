"""Ayarlar ve pencere konumları (ayarlar.json). Dosya bozuksa varsayılanlar kullanılır, program durmaz."""
import ctypes
import json
import os

import yollar

PATH = os.path.join(yollar.DATA, "ayarlar.json")
DEFAULTS = {"cerceve": True, "tablo": True, "istenen": True, "bitir": True, "kompakt": False, "mod": 0,
            "panel_konum": [40, 40], "ana_konum": None}


def _valid(key, value):
    default = DEFAULTS[key]
    if key.endswith("konum"):
        return value is None and default is None or (isinstance(value, list) and len(value) == 2 and all(type(v) is int for v in value))
    return type(value) is type(default)


def load(path=PATH):
    out = {k: list(v) if isinstance(v, list) else v for k, v in DEFAULTS.items()}
    try:
        with open(path, encoding="utf-8") as fp:
            saved = json.load(fp)
        out.update({k: v for k, v in saved.items() if k in DEFAULTS and _valid(k, v)})
    except (OSError, ValueError, AttributeError):
        pass
    return out


def save(values, path=PATH):
    """Yazılamazsa sessizce geçer: ayar kaydı oyunu etkilemesin."""
    try:
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as fp:
            json.dump({k: values[k] for k in DEFAULTS if k in values}, fp, ensure_ascii=False, indent=1)
        os.replace(temp, path)
    except OSError:
        pass


def desktop_bounds():
    """Tüm monitörleri kapsayan dikdörtgen: (x, y, genişlik, yükseklik)"""
    m = ctypes.windll.user32.GetSystemMetrics
    return m(76), m(77), m(78), m(79)


def visible(pos, default=(40, 40), bounds=None, margin=60):
    """Konum artık ekranda değilse (monitör çıkarılmış) varsayılanı verir."""
    if not pos:
        return list(default)
    x, y, w, h = bounds or desktop_bounds()
    return list(pos) if x <= pos[0] <= x + w - margin and y <= pos[1] <= y + h - margin else list(default)
