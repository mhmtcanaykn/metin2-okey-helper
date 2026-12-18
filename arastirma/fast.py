"""Deney motoru: solver_fast.py (politika + Monte Carlo) + derlenmiş son oyun DP'si + tam oyunlar.
solver.py ile aynı kararları verdiği fast_check.py ile doğrulanır. Özyinelemeli DP önbelleğe alınamaz
(ikinci açılışta LLVM hatası), bu yüzden her açılışta derlenir ve canlı programda kullanılmaz."""
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import cpu
from solver_fast import (FULL, NM, P0, TS, bonus, gen_moves, mc_move, policy_move, policy_move_w, popc, rnd,
                         rollout, shuffle, unpack)

# --- son oyun DP'si: açık adresli karma tablo (anahtar f,r,puan) ---
HB = 20


@njit
def best_single(f):
    c = np.empty(8, np.int64)
    n = unpack(f, c)
    b = 0
    for i in range(n - 2):
        for j in range(i + 1, n - 1):
            for k in range(j + 1, n):
                b = max(b, TS[c[i], c[j], c[k]])
    return b


@njit("Tuple((float64,int64,int64))(int64,int64,int64,float64,float64,int64[:],float64[:],boolean)")     # cache=True OLMAZ: özyinelemeli önbellek ikinci açılışta çöküyor
def dpx(f, r, cur, wg, ws, hk, hv, root):
    """(beklenen fayda, maske, puan). cur<0: eşik yok, yalnızca gelecekteki puan. Maske yalnızca root=True iken anlamlı."""
    slot = -1
    h = key = 0
    if not root:
        if cur >= 0:
            ub = (popc(f) + popc(r)) // 3 * 100
            if cur >= 400:
                return wg + ws + cur + dpx(f, r, -1, wg, ws, hk, hv, False)[0], 0, 0
            if cur + ub < 300:
                return cur + dpx(f, r, -1, wg, ws, hk, hv, False)[0], 0, 0
            if cur >= 300 and cur + ub < 400:
                return ws + cur + dpx(f, r, -1, wg, ws, hk, hv, False)[0], 0, 0
        if r == 0:
            s = best_single(f)
            return (bonus(cur + s, wg, ws) if cur >= 0 else float(s)), 0, 0
        key = (((cur // 10 + 2) << 48) | (f << 24) | r) if cur >= 0 else ((1 << 48) | (f << 24) | r)
        h = (key * 0x9E3779B97F4A7C1) >> 20 & ((1 << HB) - 1)
        for q in range(64):
            z = (h + q) & ((1 << HB) - 1)
            if hk[z] == key:
                return hv[z], 0, 0
            if hk[z] == 0:
                slot = z
                break
    c = np.empty(8, np.int64)
    d = np.empty(24, np.int64)
    n = unpack(f, c)
    nr = unpack(r, d)
    best, bm, bs = -1.0, 0, 0
    for i in range(n - 2):
        for j in range(i + 1, n - 1):
            for k in range(j + 1, n):
                s = TS[c[i], c[j], c[k]]
                if s:
                    m = (1 << c[i]) | (1 << c[j]) | (1 << c[k])
                    g = f ^ m
                    nc = cur + s if cur >= 0 else -1
                    need = 8 - n
                    tot = 0.0
                    cnt = 0
                    if nr <= need:
                        tot = dpx(g | r, 0, nc, wg, ws, hk, hv, False)[0]
                        cnt = 1
                    elif need == 3:
                        for x in range(nr - 2):
                            for y in range(x + 1, nr - 1):
                                for z in range(y + 1, nr):
                                    w = (1 << d[x]) | (1 << d[y]) | (1 << d[z])
                                    tot += dpx(g | w, r ^ w, nc, wg, ws, hk, hv, False)[0]
                                    cnt += 1
                    elif need == 2:
                        for x in range(nr - 1):
                            for y in range(x + 1, nr):
                                w = (1 << d[x]) | (1 << d[y])
                                tot += dpx(g | w, r ^ w, nc, wg, ws, hk, hv, False)[0]
                                cnt += 1
                    else:
                        for x in range(nr):
                            tot += dpx(g | (1 << d[x]), r ^ (1 << d[x]), nc, wg, ws, hk, hv, False)[0]
                            cnt += 1
                    v = tot / cnt + (s if cur < 0 else 0)
                    if v > best:
                        best, bm, bs = v, m, s
    for i in range(n):
        g = f ^ (1 << c[i])
        tot = 0.0
        for x in range(nr):
            tot += dpx(g | (1 << d[x]), r ^ (1 << d[x]), cur, wg, ws, hk, hv, False)[0]
        v = tot / nr
        if v > best:
            best, bm, bs = v, 1 << c[i], 0
    if slot >= 0:       # özyineleme tabloyu doldurmuş olabilir: boş yeri yeniden ara
        for q in range(64):
            z = (h + q) & ((1 << HB) - 1)
            if hk[z] == 0:
                hk[z] = key
                hv[z] = best
                break
    return best, bm, bs


def dp_best(f, r, cur, wg, ws, hk, hv):
    return dpx(f, r, cur, wg, ws, hk, hv, True)


dp_best = njit(dp_best)


@njit
def game(p, deck, sims, k, wg, ws, dg, ds, seed, hk, hv):
    """Tam oyun puanı. sims=0: yalnızca politika. k: DP sınırı (-1 kapalı). dg/ds: DP bonusları."""
    st = np.array([seed], np.uint64)
    f = 0
    for i in range(5):
        f |= 1 << deck[i]
    r = FULL ^ f
    idx = 5
    tot = 0
    clean = False
    while f:
        nr = 24 - idx
        if nr <= k and nr > 0:
            if not clean:
                hk[:] = 0
                clean = True
            _, m, s = dp_best(f, r, tot, dg, ds, hk, hv)
        elif nr == 0 or sims == 0:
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
    return tot


@njit(nogil=True)
def game_block(p, decks, a, b, sims, k, wg, ws, dg, ds, seed, out):
    """a..b-1 oyunlarını oynar. Tohum oyun numarasına bağlı: sonuç işçi sayısından bağımsız."""
    size = (1 << HB) if k > 0 else 1
    hk = np.zeros(size, np.int64)
    hv = np.zeros(size, np.float64)
    for i in range(a, b):
        out[i] = game(p, decks[i], sims, k, wg, ws, dg, ds, seed * 1000003 + i, hk, hv)


def games(p, decks, sims, k, wg, ws, dg, ds, seed, workers=None):
    """Her oyunun puanı. CPU sınırı cpu.Governor ile korunur (en fazla çekirdeklerin yarısı)."""
    g, N = cpu.governor(workers), len(decks)
    out = np.empty(N, np.int64)
    blocks = iter([(a, min(a + 5, N)) for a in range(0, N, 5)])
    lock = threading.Lock()

    def work(n):
        while True:
            while n >= g.allowed.value:
                time.sleep(0.5)
            with lock:
                b = next(blocks, None)
            if b is None:
                return
            game_block(p, decks, b[0], b[1], sims, k, wg, ws, dg, ds, seed, out)

    with ThreadPoolExecutor(g.start) as ex:
        for f in [ex.submit(work, n) for n in range(g.start)]:
            f.result()
    return out
