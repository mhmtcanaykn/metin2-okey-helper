"""solver.py motorunun numba sürümü: rollout politikası ve racing Monte Carlo.

solver.best_move numba kuruluysa bunu kullanır. Aynı kararları verdiği arastirma/fast_check.py ile doğrulanır.
İlk çalıştırmada derlenir, sonra __pycache__ önbelleğinden yüklenir. Son oyun DP'si solver.py'dedir.
Kartlar 0-23 indeks, kümeler 24 bit maske (int64).
"""
import numpy as np
from numba import njit

import solver

P0 = np.array(solver._ROLLOUT_PARAMS, dtype=np.float64)
FULL = (1 << 24) - 1

TS = np.zeros((24, 24, 24), np.int64)       # i<j<k üçlü puanı
TK = np.zeros((24, 24, 24), np.int64)       # 1 aynı sayı, 2 aynı renk dizi, 3 karışık dizi
for _m, _s in solver._TRIPLE_SCORE.items():
    _c = [i for i in range(24) if _m >> i & 1]
    TS[tuple(_c)] = _s
    TK[tuple(_c)] = solver._TRIPLE_KIND[_m]
PCN = np.zeros((24, 24), np.int64)
PC = np.zeros((24, 24, 4, 3), np.int64)     # çift -> (üçüncü kart biti, puan, aynı renk mi)
for _m, _l in solver._PAIR_COMPS.items():
    _a, _b = [i for i in range(24) if _m >> i & 1]
    PCN[_a, _b] = len(_l)
    for _q, (_t, _s, _u) in enumerate(_l):
        PC[_a, _b, _q] = (_t, _s, int(_u))
CPN = np.array([len(x) for x in solver._CARD_PREM], np.int64)
CP = np.zeros((24, 4, 3), np.int64)
for _i, _l in enumerate(solver._CARD_PREM):
    for _q, (_o, _s, _u) in enumerate(_l):
        CP[_i, _q] = (_o, _s, int(_u))
BCP = np.array(solver._BEST_COLOR_PLAN, np.int64)
HL = np.array([solver._HL0, solver._HL1, solver._HL2], np.int64)
HH = np.array([solver._HH0, solver._HH1, solver._HH2], np.int64)
HLS = np.array(solver._HLS, np.int64)
HHS = np.array(solver._HHS, np.int64)
NM = np.array(solver._NUM_MASK, np.int64)
REQ = np.full((24, 2), -1, np.int64)
for _b, _rq in solver._LOW_12_SUITED_REQS.items():
    for _q, _v in enumerate(_rq):
        REQ[_b.bit_length() - 1, _q] = _v


@njit(inline="always", cache=True)
def popc(x):
    x = x - ((x >> 1) & 0x555555)
    x = (x & 0x333333) + ((x >> 2) & 0x333333)
    x = (x + (x >> 4)) & 0x0F0F0F
    return (x * 0x010101 >> 16) & 0xFF


@njit(inline="always", cache=True)
def unpack(m, out):
    n = 0
    while m:
        b = m & -m
        out[n] = popc(b - 1)
        n += 1
        m ^= b
    return n


@njit(cache=True)
def score_after(p, W, nk, keep, r, nr, is_play, imm, tot):
    """solver._compile_rollout_policy.score_after ile aynı; c[:nk] = elde kalan kartlar (artan). c = W[8:]"""
    t = tot - 3 if is_play else tot - 1
    val = p[3] * (t // 3) + (p[4] if t % 3 == 0 else (p[5] if t % 3 == 1 else 0.0))
    if is_play:
        val += imm + p[0] + p[1] * nr + p[2] * (nr * nr) * 0.05 + (p[22] * (5 - nr) if nr <= 4 else 0.0)
    if nk == 0:
        return val
    avail = keep | r
    lo = avail & 4095
    hi = avail >> 12
    plan = 0
    for q in range(3):
        plan += BCP[HL[q, lo] | HH[q, hi]]
    val += (p[23] + p[25] * (nr / 19.0)) * plan + p[24] * (HLS[lo] + HHS[hi])
    f1 = nr / (nr + abs(p[6]) + 0.5)
    f2 = (nr * nr) / (nr * nr + (abs(p[7]) + 1.0) * 15.0)
    if nk >= 3:
        b2 = b1 = b3 = 0
        for i in range(nk - 2):
            for j in range(i + 1, nk - 1):
                for k in range(j + 1, nk):
                    s = TS[W[8 + i], W[8 + j], W[8 + k]]
                    if s:
                        kd = TK[W[8 + i], W[8 + j], W[8 + k]]
                        if kd == 2:
                            b2 = max(b2, s)
                        elif kd == 1:
                            b1 = max(b1, s)
                        else:
                            b3 = max(b3, s)
        val += p[8] * b2 + p[9] * b1 + p[10] * b3
    su = se = best = paired = high = nout = 0
    for i in range(nk - 1):
        for j in range(i + 1, nk):
            a, b = W[8 + i], W[8 + j]
            for q in range(PCN[a, b]):
                third = PC[a, b, q, 0]
                if r & third:
                    s = PC[a, b, q, 1]
                    paired |= (1 << a) | (1 << b)
                    if PC[a, b, q, 2]:
                        su += s
                        if s >= 70:
                            high += 1
                    else:
                        se += s
                    best = max(best, s)
                    for z in range(nout):
                        if W[16 + z] == third:
                            W[40 + z] = max(W[40 + z], s)
                            break
                    else:
                        W[16 + nout] = third
                        W[40 + nout] = s
                        nout += 1
    if nout:
        o = 0
        for z in range(nout):
            o += W[40 + z]
        val += f1 * (p[11] * best + p[12] * su + p[13] * se + o * (p[14] * 10.0 / max(1, nr)) + p[27] * high)
    bm = sm = 0.0
    for w in range(1, 7):
        h1 = (keep & NM[w]) != 0
        h2 = (keep & NM[w + 1]) != 0
        h3 = (keep & NM[w + 2]) != 0
        if h1 + h2 + h3 == 2:
            miss = NM[w] if not h1 else (NM[w + 1] if not h2 else NM[w + 2])
            mc = popc(r & miss)
            if mc:
                v = w * 10 * (0.6 + 0.2 * mc)
                sm += v
                bm = max(bm, v)
    if sm:
        val += f1 * (p[15] * bm + p[16] * sm)
    s2u = s2e = dead = dead12 = ranks = unp = 0
    for i in range(nk):
        x = W[8 + i]
        ranks += x // 3 + 1
        if not paired >> x & 1:
            unp += 1
        if x < 6:
            ok = False
            for q in range(2):
                if REQ[x, q] >= 0 and (avail & REQ[x, q]) == REQ[x, q]:
                    ok = True
            if not ok:
                dead12 += 1
        bu = be = 0
        for q in range(CPN[x]):
            if (avail & CP[x, q, 0]) == CP[x, q, 0]:
                if CP[x, q, 2]:
                    bu = max(bu, CP[x, q, 1])
                else:
                    be = max(be, CP[x, q, 1])
        if bu == 0 and be == 0:
            dead += 1
        s2u += bu
        s2e += be
    val += f2 * (p[17] * s2u + p[18] * s2e + p[20] * ranks)
    val += p[19] * dead + p[21] * unp + p[26] * dead12
    return val


@njit(cache=True)
def policy_move_w(p, f, r, nr, W):
    """(maske, puan); maske 0 = hamle yok."""
    n = unpack(f, W)
    bm = bs = 0
    if nr == 0:
        for i in range(n - 2):
            for j in range(i + 1, n - 1):
                for k in range(j + 1, n):
                    s = TS[W[i], W[j], W[k]]
                    if s > bs:
                        bs = s
                        bm = (1 << W[i]) | (1 << W[j]) | (1 << W[k])
        return bm, bs
    bq = -1e18
    for i in range(n - 2):
        for j in range(i + 1, n - 1):
            for k in range(j + 1, n):
                s = TS[W[i], W[j], W[k]]
                if s:
                    nd = 0
                    for q in range(n):
                        if q != i and q != j and q != k:
                            W[8 + nd] = W[q]
                            nd += 1
                    m = (1 << W[i]) | (1 << W[j]) | (1 << W[k])
                    v = score_after(p, W, nd, f ^ m, r, nr, True, s, n + nr)
                    if v > bq:
                        bq, bm, bs = v, m, s
    for i in range(n):
        nd = 0
        for q in range(n):
            if q != i:
                W[8 + nd] = W[q]
                nd += 1
        v = score_after(p, W, nd, f ^ (1 << W[i]), r, nr, False, 0, n + nr)
        if v > bq:
            bq, bm, bs = v, 1 << W[i], 0
    return bm, bs


@njit(cache=True)
def policy_move(p, f, r, nr):
    return policy_move_w(p, f, r, nr, np.empty(64, np.int64))


@njit(cache=True)
def rollout(p, f, r, deck, nd, idx, W):
    """deck[idx:nd] sırasıyla oyunu politikayla bitirir; kazanılan puan."""
    tot = 0
    while f:
        m, s = policy_move_w(p, f, r, nd - idx, W)
        if m == 0:
            break
        f ^= m
        tot += s
        while popc(f) < 5 and idx < nd:
            b = 1 << deck[idx]
            f |= b
            r ^= b
            idx += 1
    return tot


# --- rastgele sayı: splitmix64, durum = 1 elemanlı uint64 dizi ---
@njit(inline="always", cache=True)
def rnd(st, n):
    st[0] += np.uint64(0x9E3779B97F4A7C15)
    z = st[0]
    z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    z = z ^ (z >> np.uint64(31))
    return np.int64((z >> np.uint64(33)) % np.uint64(n))


@njit(inline="always", cache=True)
def shuffle(a, n, st):
    for i in range(n - 1, 0, -1):
        j = rnd(st, i + 1)
        a[i], a[j] = a[j], a[i]


@njit(inline="always", cache=True)
def bonus(t, wg, ws):
    return t + (wg + ws if t >= 400 else (ws if t >= 300 else 0.0))


@njit(cache=True)
def gen_moves(f, c, mm, ms):
    """Adaylar; kesin baskın 100'lük üçlü varsa tek aday."""
    n = unpack(f, c)
    k0 = 0
    for i in range(n - 2):
        for j in range(i + 1, n - 1):
            for k in range(j + 1, n):
                s = TS[c[i], c[j], c[k]]
                if s:
                    m = (1 << c[i]) | (1 << c[j]) | (1 << c[k])
                    if s == 100:
                        col = c[i] % 3
                        if ((f ^ m) & (NM[6] | NM[7] | NM[8] | (1 << (12 + col)) | (1 << (9 + col)))) == 0:
                            mm[0] = m
                            ms[0] = s
                            return 1
                    mm[k0] = m
                    ms[k0] = s
                    k0 += 1
    for i in range(n):
        mm[k0] = 1 << c[i]
        ms[k0] = 0
        k0 += 1
    return k0


@njit(cache=True)
def mc_move(p, f, r, cur, sims, wg, ws, st):
    """Racing Monte Carlo: (maske, puan)"""
    c = np.empty(5, np.int64)
    mm = np.empty(16, np.int64)
    ms = np.empty(16, np.int64)
    nm = gen_moves(f, c, mm, ms)
    if nm == 1:
        return mm[0], ms[0]
    W = np.empty(64, np.int64)
    d = np.empty(24, np.int64)
    nr = unpack(r, d)
    nf = popc(f)
    end = min(8 - nf, nr)
    s1 = max(25, sims // 3)
    U = np.empty((nm, s1), np.float64)
    tot = np.zeros(nm)
    alive = np.ones(nm, np.bool_)
    n_done = 0
    for t in range(max(s1, sims)):
        if t == s1:
            b = 0
            for i in range(nm):
                if tot[i] > tot[b]:
                    b = i
            live = 1
            for i in range(nm):
                if i != b:
                    md = (tot[b] - tot[i]) / s1
                    var = 0.0
                    for q in range(s1):
                        var += (U[b, q] - U[i, q] - md) ** 2
                    alive[i] = md <= 2.3 * np.sqrt(var / (s1 - 1) / s1) + 1e-6
                    live += alive[i]
            if live == 1:
                return mm[b], ms[b]
        shuffle(d, nr, st)
        dm = 0
        for q in range(end):
            dm |= 1 << d[q]
        for i in range(nm):
            if alive[i]:
                if ms[i]:
                    x = cur + ms[i] + rollout(p, (f ^ mm[i]) | dm, r ^ dm, d, nr, end, W)
                else:
                    x = cur + rollout(p, (f ^ mm[i]) | (1 << d[0]), r ^ (1 << d[0]), d, nr, 1, W)
                u = bonus(x, wg, ws)
                tot[i] += u
                if t < s1:
                    U[i, t] = u
        n_done += 1
    b = -1
    for i in range(nm):
        if alive[i] and (b < 0 or tot[i] > tot[b]):
            b = i
    return mm[b], ms[b]


def best_move_mask(f, r, sims, cur, wg, ws, seed):
    """Monte Carlo ile tek hamle: (maske, puan). Destede kart varken çağrılır. cur=None: ortalama puanı maksimize et."""
    if cur is None:
        cur, wg, ws = 0, 0.0, 0.0
    return mc_move(P0, f, r, cur, sims, wg, ws, np.array([seed], np.uint64))


@njit(cache=True)
def _outcomes(p, f, r, cur, n, st):
    W = np.empty(64, np.int64)
    d = np.empty(24, np.int64)
    nr = unpack(r, d)
    k = min(5 - popc(f), nr)
    total, gold, silver = 0.0, 0, 0
    for _ in range(n):
        shuffle(d, nr, st)
        dm = 0
        for q in range(k):
            dm |= 1 << d[q]
        x = cur + rollout(p, f | dm, r ^ dm, d, nr, k, W)
        total += x
        gold += x >= 400
        silver += x >= 300
    return total / n, gold / n, silver / n


def outcomes(f, r, cur, n, seed):
    """Hamleden sonra sahada kalan f, deste r: n rastgele devamda (ortalama puan, 400+ oranı, 300+ oranı)."""
    return _outcomes(P0, f, r, cur, n, np.array([seed], np.uint64))
