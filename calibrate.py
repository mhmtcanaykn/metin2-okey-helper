"""Kalibrasyon: ekran konumları (config.json) + kart/rakam görüntüleri (templates/). Oyuna tıklama/tuş GÖNDERMEZ.

python calibrate.py            : konumları işaretle, sonra kartları etiketle
python calibrate.py --kartlar  : konumlar hazır, yalnızca (eksik) kartları etiketle
"""
import ctypes
import json
import os
import queue
import sys
from ctypes import wintypes

import vision
from vision import CONFIG, UNKNOWN, card_text, parse_label

N_SLOTS = 5
events = queue.Queue()


def mouse_pos():
    p = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def beep():
    import winsound
    winsound.Beep(1000, 120)


def wait_key():
    while not events.empty():       # önceki adımdan kalan basışları at
        events.get_nowait()
    while True:
        try:
            return events.get(timeout=0.2)      # zaman aşımı: Ctrl+C çalışsın
        except queue.Empty:
            pass


def ask_point(text):
    print(f"  {text} -> F8", flush=True)
    while True:
        key, pos = wait_key()
        if key == "f8":
            beep()
            print(f"     {pos}")
            return pos
        print("     (önce konumları bitir; iptal için Ctrl+C)")


def make_rect(a, b, min_size=6):
    """İki karşı köşe -> [x, y, w, h]; çok küçükse None."""
    x, y, w, h = min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1])
    return [x, y, w, h] if w >= min_size and h >= min_size else None


def uniform_slots(rects):
    """Elle işaretlenen slotları ortanca boyuta getirir (merkezleri korur): şablonlar slotlar arası ortak."""
    w = sorted(r[2] for r in rects)[len(rects) // 2]
    h = sorted(r[3] for r in rects)[len(rects) // 2]
    return [[round(x + rw / 2 - w / 2), round(y + rh / 2 - h / 2), w, h] for x, y, rw, rh in rects]


def ask_rect(name):
    while True:
        r = make_rect(ask_point(f"{name}: SOL-ÜST köşe"), ask_point(f"{name}: SAĞ-ALT köşe"))
        if r:
            return r
        print("  Alan çok küçük, tekrar işaretle.")


def mark_positions():
    print("\n1) KONUMLAR: fareyi söylenen noktaya götür, TIKLAMADAN F8'e bas.")
    cfg = {"slots": uniform_slots([ask_rect(f"Slot {i}") for i in range(1, N_SLOTS + 1)])}
    cfg["deck"] = list(ask_point("Destenin ortası"))
    print("  Sayaçta yalnızca rakamları çevrele (iki haneliyken; kenarlarda biraz boşluk bırak).")
    cfg["counter"] = ask_rect("Kalan kart sayacı")
    cfg["match_threshold"] = vision.MATCH_THRESHOLD
    # Pencere taşınınca bulunabilsin diye masanın köşe süslemelerini kaydet.
    screen = vision.Screen()
    cfg["anchors"] = vision.save_anchors(screen.grab(screen.bounds), vision.shifted(cfg, -screen.bounds[0], -screen.bounds[1]))
    ok = len(cfg["anchors"]) >= 2
    print("  Pencere takibi:", "hazır" if ok else "KURULAMADI, konumlar sabit kalacak (pencereyi taşıma)")
    with open(CONFIG, "w", encoding="utf-8") as fp:
        json.dump(cfg, fp, indent=2)
    print("  Kaydedildi: config.json")


def label_round(v, img, ask=input):
    """Tek ekran görüntüsünü etiketletir. ask: soru -> cevap (testte sahte girdi)."""
    r = v.read(img)
    print("\nOkunan:", "  ".join(
        f"[{i}] " + ("boş" if c is None else "?" if c == UNKNOWN else card_text(c)) for i, c in enumerate(r.slots, 1)),
        "| sayaç:", "?" if r.count is None else r.count)
    todo = [i for i, c in enumerate(r.slots) if c == UNKNOWN]
    fix = ask("Yanlış okunan slot numaraları (yoksa Enter): ")
    wrong = {int(ch) - 1 for ch in fix if ch in "12345"}
    todo += [i for i in wrong if i not in todo]
    for i in sorted(todo):
        now = v.read_slot(img, v.cfg["slots"][i])[0]
        if i not in wrong and now != UNKNOWN:
            print(f"  Slot {i + 1}: {'boş' if now is None else card_text(now)} (az önce öğrenilenle tanındı)")
            continue
        while True:
            t = ask(f"  Slot {i + 1}: kartta hangi sayı var? (ör. 3; renk yanlışsa 3K; boş slot=0; atla=Enter): ").strip()
            if not t:
                break
            if t == "0":
                v.learn_empty(img, v.cfg["slots"][i])
                break
            label = parse_label(t)
            if label:
                v.learn_card(img, v.cfg["slots"][i], *label)
                break
            print("  Anlaşılmadı. Sayı 1-8 + renk: M/B mavi, K/R kırmızı, S/Y sarı.")
    if v.cfg.get("counter"):
        q = ("  Sayaçta kaç yazıyor? (atla=Enter): " if r.count is None
             else f"  Sayaç {r.count} mi? (evet=Enter, değilse doğrusu): ")
        t = ask(q).strip()
        if t.isdigit() and int(t) <= 24 and not v.learn_count(img, int(t)):
            print("  Sayaç rakamlara ayrılamadı. Hep böyleyse sayaç alanını daha dar işaretle; "
                  "sayaçsız da çalışır, yalnızca kontrol yapılmaz.")


def label_cards():
    live = vision.LiveVision()
    v = live.vision
    print("\n2) KARTLAR: sahada kartlar açıkken F8; okur ve bilmediklerini sorar. Bitirmek için F10.")
    print("   Yalnızca 8 sayı öğretilir, renk otomatik okunur. Kartların önünde pencere/fare olmasın.")
    print("   Bir kez de boş slot varken F8'e bas: 'boş' yazmıyorsa o slota 0 cevabını ver.")
    while True:
        missing = sorted(set(range(1, 9)) - v.known_numbers())
        digits = sorted(set(range(10)) - {d for d, _ in v.digits})
        print(f"\nEksik kart sayısı: {missing or 'yok'} | eksik sayaç rakamı: {digits or 'yok'}"
              "\nF8 = oku, F10 = bitir", flush=True)
        key, _ = wait_key()
        if key == "f10":
            return
        got = live.capture()     # soru sormadan önce yakala
        if got is None:
            print("Okey penceresi bulunamadı. Önünü aç, bir saniye sonra tekrar F8.")
            continue
        img, v.cfg = got
        beep()
        label_round(v, img)


def main():
    import keyboard     # yalnızca F8/F10 dinlemek için
    vision.set_dpi_aware()
    for k in ("f8", "f10"):
        keyboard.add_hotkey(k, lambda k=k: events.put((k, mouse_pos())))
    have = os.path.exists(CONFIG)
    if "--kartlar" in sys.argv:
        if not have:
            sys.exit("config.json yok: önce python calibrate.py")
    elif not have or input("config.json var. Konumlar yeniden işaretlensin mi? (e/h): ").strip().lower() == "e":
        mark_positions()
    label_cards()
    print("Bitti. Kontrol: python vision.py   |   Başlat: python helper.py")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nİptal edildi.")
