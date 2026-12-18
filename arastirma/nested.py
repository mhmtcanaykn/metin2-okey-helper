"""İç içe Monte Carlo: dış racing MC'nin rollout'larında hamleyi küçük bir iç MC seçer (NRPA/rollout-of-rollout).
İç MC destenin sırasını bilmez: kalan kartları kendisi yeniden karar (hile yok)."""
import sys, time
import numpy as np
from numba import njit, prange
import fast
from fast import FULL, TS, bonus, dp_best, gen_moves, policy_move_w, popc, rollout, shuffle, unpack, HB


@njit
def inner_move(p, f, r, cur, n, wg, ws, st, W, d, mm, ms, tot):
    """Tüm adaylara n ortak simülasyon, en iyi ortalama."""
    nm = gen_moves(f, W, mm, ms)
    if nm == 1:
        return mm[0], ms[0]
    nr = unpack(r, d)
    end = min(8 - popc(f), nr)
    for i in range(nm):
        tot[i] = 0.0
    for _ in range(n):
        shuffle(d, nr, st)
        dm = 0
        for q in range(end):
            dm |= 1 << d[q]
        for i in range(nm):
            if ms[i]:
                x = cur + ms[i] + rollout(p, (f ^ mm[i]) | dm, r ^ dm, d, nr, end, W)
            else:
                x = cur + rollout(p, (f ^ mm[i]) | (1 << d[0]), r ^ (1 << d[0]), d, nr, 1, W)
            tot[i] += bonus(x, wg, ws)
    b = 0
    for i in range(1, nm):
        if tot[i] > tot[b]:
            b = i
    return mm[b], ms[b]


@njit
def rollout2(p, f, r, cur, deck, nd, idx, n, wg, ws, st, W, d, mm, ms, tot):
    """İç MC politikasıyla oyunu bitirir; toplam puan."""
    while f:
        nr = nd - idx
        if nr <= 1:
            m, s = policy_move_w(p, f, r, nr, W)
        else:
            m, s = inner_move(p, f, r, cur, n, wg, ws, st, W, d, mm, ms, tot)
        if m == 0:
            break
        f ^= m
        cur += s
        while popc(f) < 5 and idx < nd:
            b = 1 << deck[idx]
            f |= b
            r ^= b
            idx += 1
    return cur


@njit
def nested_move(p, f, r, cur, s1, s2, n, wg, ws, st, pre):
    """Önce ucuz MC ile (pre sim) zayıf adayları ele, kalanlara s1 iç içe sim, yakın olanlara s2 daha."""
    W = np.empty(64, np.int64); d = np.empty(24, np.int64); e = np.empty(24, np.int64)
    mm = np.empty(16, np.int64); ms = np.empty(16, np.int64); m2 = np.empty(16, np.int64); k2 = np.empty(16, np.int64)
    t2 = np.empty(16)
    nm = gen_moves(f, W, mm, ms)
    if nm == 1:
        return mm[0], ms[0]
    nr = unpack(r, e)
    end = min(8 - popc(f), nr)
    N = max(pre, s1 + s2)
    U = np.zeros((nm, N))
    alive = np.ones(nm, np.bool_)
    for phase in range(3):
        a, b = (0, pre) if phase == 0 else ((0, s1) if phase == 1 else (s1, s1 + s2))
        for t in range(a, b):
            shuffle(e, nr, st)
            dm = 0
            for q in range(end):
                dm |= 1 << e[q]
            for i in range(nm):
                if not alive[i]:
                    continue
                f2, r2, ix = ((f ^ mm[i]) | dm, r ^ dm, end) if ms[i] else ((f ^ mm[i]) | (1 << e[0]), r ^ (1 << e[0]), 1)
                if phase == 0:
                    x = cur + ms[i] + rollout(p, f2, r2, e, nr, ix, W)
                else:
                    x = rollout2(p, f2, r2, cur + ms[i], e, nr, ix, n, wg, ws, st, W, d, m2, k2, t2)
                U[i, t] = bonus(x, wg, ws)
        best = -1
        bv = -1e18
        for i in range(nm):
            if alive[i]:
                v = U[i, :b].mean()
                if v > bv:
                    best, bv = i, v
        if phase < 2:
            z = 3.5 if phase == 0 else 2.0
            left = 0
            for i in range(nm):
                if alive[i] and i != best:
                    df = U[best, :b] - U[i, :b]
                    alive[i] = df.mean() <= z * df.std() / np.sqrt(b) + 1e-6
                    left += alive[i]
            if left == 0:
                break
    return mm[best], ms[best]


@njit
def game(p, deck, s1, s2, n, pre, k, wg, ws, seed, hk, hv):
    st = np.array([seed], np.uint64)
    f = 0
    for i in range(5):
        f |= 1 << deck[i]
    r = FULL ^ f
    idx = 5; tot = 0; clean = False
    while f:
        nr = 24 - idx
        if nr == 0:
            m, s = fast.policy_move(p, f, r, 0)
        elif nr <= k:
            if not clean:
                hk[:] = 0; clean = True
            _, m, s = dp_best(f, r, tot, 10000., 1000., hk, hv)
        else:
            m, s = nested_move(p, f, r, tot, s1, s2, n, wg, ws, st, pre)
        if m == 0:
            break
        f ^= m; tot += s
        while popc(f) < 5 and idx < 24:
            b = 1 << deck[idx]
            f |= b; r ^= b; idx += 1
    return tot


@njit(parallel=True)
def games(p, decks, s1, s2, n, pre, k, wg, ws, seed, T):
    N = len(decks); out = np.empty(N, np.int64)
    for t in prange(T):
        hk = np.zeros(1 << HB, np.int64); hv = np.zeros(1 << HB)
        for i in range(t, N, T):
            out[i] = game(p, decks[i], s1, s2, n, pre, k, wg, ws, seed * 1000003 + i, hk, hv)
    return out


if __name__ == "__main__":
    import exp
    n_games = int(sys.argv[1])
    D = exp.decks(20000, 777001)[:n_games]      # exp.py ana ile aynı desteler
    games(fast.P0, D[:2], 4, 4, 2, 30, 5, 1200., 120., 1, 2)
    base, dt = exp.run(D); exp.line("s400 (temel)", base, base, dt)
    for a in sys.argv[2:]:
        s1, s2, n = map(int, a.split(","))
        t = time.time()
        s = games(fast.P0, D, s1, s2, n, 400, 5, 1200., 120., 1, exp.THREADS)
        exp.line(f"ic ice {a}", s, base, time.time() - t)
