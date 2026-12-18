"""Gece taraması: aynı destelerde eşleştirilmiş ayar karşılaştırması, 1000 oyunluk parçalarla (yarıda kesilirse kaldığı yerden sürer).
Her ayar için oyun destede 7 kart kalana kadar bir kez oynanır; kalanı dp5, dp6 ve dp7 ile ayrı ayrı bitirilir.

python tara.py kos <parça sayısı> <bitiş HH:MM> ad:sims:wg:ws ...    (parçalar sırayla, her parçada tüm ayarlar)
python tara.py rapor <temel ad:dp> [ad ...]                          (kayıtlı parçalardan tablo)
python tara.py dogrula                                               (fast.game ile birebir aynı mı)
Desteler: exp.decks(20000, 777001). Sonuçlar runs/tara/*.npy [oyun, (dp5, dp6, dp7)], özet tara.log."""
import glob
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numba import njit

import cpu
import exp
import fast
from solver_fast import FULL, P0, mc_move, policy_move, popc

OUT = os.path.join(fast.HERE, "runs", "tara")
CHUNK, SPLIT = 1000, 7


@njit(nogil=True)
def play(p, deck, f, idx, tot, st, sims, k, wg, ws, dg, ds, hk, hv, stop):
    """Durumdan devam eder; destede <= stop kart kalınca durur (stop=-1: sonuna kadar). fast.game ile aynı mantık."""
    r = 0
    for i in range(idx, 24):
        r |= 1 << deck[i]
    clean = False
    while f:
        nr = 24 - idx
        if nr <= stop:
            break
        if 0 < nr <= k:
            if not clean:
                hk[:] = 0
                clean = True
            _, m, s = fast.dpx(f, r, tot, dg, ds, hk, hv, True)
        elif nr == 0:
            m, s = policy_move(p, f, r, nr)
        else:
            m, s = mc_move(p, f, r, tot, sims, wg, ws, st)
        if m == 0:
            break
        f ^= m
        tot += s
        while popc(f) < 5 and idx < 24:
            b = 1 << deck[idx]
            f |= b
            r ^= b
            idx += 1
    return f, idx, tot


@njit(nogil=True)
def block(decks, a, b, sims, wg, ws, seed, out):
    hk = np.zeros(1 << fast.HB, np.int64)
    hv = np.zeros(1 << fast.HB, np.float64)
    for i in range(a, b):
        st = np.array([seed * 1000003 + i], np.uint64)
        f = 0
        for j in range(5):
            f |= 1 << decks[i, j]
        f, idx, tot = play(P0, decks[i], f, 5, 0, st, sims, 0, wg, ws, 10000., 1000., hk, hv, SPLIT)
        for q in range(3):
            out[i, q] = play(P0, decks[i], f, idx, tot, st.copy(), sims, 5 + q, wg, ws, 10000., 1000., hk, hv, -1)[2]


def run(D, sims, wg, ws, seed):
    g, N = cpu.governor(), len(D)
    out = np.zeros((N, 3), np.int64)
    blocks = iter([(a, min(a + 4, N)) for a in range(0, N, 4)])
    lock = threading.Lock()

    def work(n):
        while True:
            while n >= g.allowed.value:
                time.sleep(0.5)
            with lock:
                b = next(blocks, None)
            if b is None:
                return
            block(D, b[0], b[1], sims, wg, ws, seed, out)

    with ThreadPoolExecutor(g.start) as ex:
        for f in [ex.submit(work, n) for n in range(g.start)]:
            f.result()
    return out


def log(text):
    print(text, flush=True)
    with open(os.path.join(fast.HERE, "tara.log"), "a", encoding="utf-8") as fp:
        fp.write(text + "\n")


def load(name):
    parts = {int(p[-7:-4]): np.load(p) for p in glob.glob(os.path.join(OUT, f"{name}_[0-9][0-9][0-9].npy"))}
    return parts


def compare(name, dp, base, bdp):
    """(oyun, ort, 300+, fark, hata, 400+, fark, hata) ortak parçalarda"""
    a, b = load(name), load(base)
    keys = sorted(a.keys() & b.keys())
    if not keys:
        return None
    x, y = (np.concatenate([s[k][:, d - 5] for k in keys]) for s, d in ((a, dp), (b, bdp)))
    row = [len(x), x.mean()]
    for t in (300, 400):
        d = 100. * (x >= t) - 100. * (y >= t)
        row += [100 * (x >= t).mean(), d.mean(), d.std() / len(d) ** .5]
    return row


def report(base, names):
    base, bdp = base.split(":")
    log(f"== {time.strftime('%Y-%m-%d %H:%M')} temel: {base} dp{bdp}")
    for name in names or sorted({os.path.basename(p)[:-8] for p in glob.glob(os.path.join(OUT, "*.npy"))}):
        for dp in (5, 6, 7):
            r = compare(name, dp, base, int(bdp))
            if r:
                log(f"{name:20s} dp{dp} n={r[0]:5d} | ort {r[1]:6.2f} | 300+ {r[2]:5.2f} ({r[3]:+.2f}±{r[4]:.2f}) | 400+ {r[5]:5.2f} ({r[6]:+.2f}±{r[7]:.2f})")


def main():
    os.makedirs(OUT, exist_ok=True)
    if sys.argv[1] == "rapor":
        return report(sys.argv[2], sys.argv[3:])
    if sys.argv[1] == "dogrula":
        D = exp.decks(60, 5)
        for sims, wg, ws in ((60, 1200., 120.), (400, 1200., 400.)):
            mine = run(D, sims, wg, ws, 3)
            for q in range(3):
                other = fast.games(P0, D, sims, 5 + q, wg, ws, 10000., 1000., 3)
                print("aynı" if (mine[:, q] == other).all() else "FARKLI", sims, "dp", 5 + q, mine[:, q].mean())
        return
    chunks, stop = int(sys.argv[2]), sys.argv[3]
    D = exp.decks(20000, 777001)
    cfgs = [c.split(":") for c in sys.argv[4:]]
    for c in range(chunks):
        for name, sims, wg, ws in cfgs:
            path = os.path.join(OUT, f"{name}_{c:03d}.npy")
            if os.path.exists(path):
                continue
            if time.strftime("%H:%M") >= stop:
                log(f"durdu: saat {stop} (parça {c}, {name})")
                return cpu.governor().finish()
            t = time.time()
            s = run(D[c * CHUNK:(c + 1) * CHUNK], int(sims), float(wg), float(ws), 1 + c)
            np.save(path, s)
            print(f"{time.strftime('%H:%M')} {name} parça {c + 1}/{chunks} {time.time() - t:.0f}s 400+ {100 * (s >= 400).mean(0)}", flush=True)
    cpu.governor().finish()


if __name__ == "__main__":
    main()
