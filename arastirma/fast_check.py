"""fast.py (numba) ile solver.py'nin aynı kararları verdiğini rastgele durumlarda doğrular."""
import random
import time

import numpy as np

import fast
import mc
import solver

rng = random.Random(5)


def state(nr, nf=5):
    c = rng.sample(range(24), nf + nr)
    return sum(1 << x for x in c[:nf]), sum(1 << x for x in c[nf:])


t0 = time.time()
fast.policy_move(fast.P0, 31, 32, 1)
bad = n = 0
for _ in range(20000):
    nr = rng.randint(0, 19)
    f, r = state(nr, rng.randint(1, 5) if nr == 0 else 5)
    a = solver._FAST_ROLLOUT_MOVE(f, r, nr)
    b = fast.policy_move(fast.P0, f, r, nr)
    n += 1
    bad += (a[1:] if a else (0, 0)) != tuple(b)
print(f"politika: {n} durum, {bad} fark ({time.time()-t0:.0f}s)", flush=True)

hk = np.zeros(1 << fast.HB, np.int64)
hv = np.zeros(1 << fast.HB)
bad = n = 0
for q in range(300):
    nr = rng.randint(1, 5)
    f, r = state(nr)
    cur = rng.choice([0, 100, 150, 200, 240, 280, 310, 350, 380, 400])
    hk[:] = 0
    m, v = solver._exact_best_move_mask(f, r, {}, current_score=cur, util_memo={})
    v2, m2, s2 = fast.dp_best(f, r, cur, 10000.0, 1000.0, hk, hv)
    n += 1
    if abs(v - v2) > 1e-6 or (m[1], m[2]) != (m2, s2):
        bad += 1
        if bad < 4:
            print("DP fark", f, r, cur, m, v, m2, s2, v2)
print(f"DP: {n} durum, {bad} fark")

decks = np.array(mc.generate_decks(1000, 42))
py = [mc.play((d.tolist(), 0, {"sims": 0, "exact_k": 5}))[0] for d in decks]
nb = fast.games(fast.P0, decks, 0, 5, 0., 0., 10000., 1000., 1, 1)
print("sims=0 dp5 oyun puanlari ayni:", (np.array(py) == nb).mean(), np.mean(py), nb.mean())
fast.games(fast.P0, decks[:2], 30, 5, 1200., 120., 10000., 1000., 1, 1)
t0 = time.time()
s = fast.games(fast.P0, decks[:40], 400, 5, 1200., 120., 10000., 1000., 1, 1)
print(f"s400: oyun basina {(time.time()-t0)/40*1000:.0f} ms (tek cekirdek), ort {s.mean():.0f}")
