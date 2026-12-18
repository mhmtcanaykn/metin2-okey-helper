"""Yüksüz hamle süresi (canlıdaki gibi tek süreç, tek iş parçacığı): hızlı motor farklı sims ile, saf Python DP 5/6/7 ile.
python sure.py  -> sure.log"""
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import psutil
import solver
import solver_fast
from benchmark import generate_decks

FULL = (1 << 24) - 1


def log(t):
    print(t, flush=True)
    with open(os.path.join(HERE, "sure.log"), "a", encoding="utf-8") as fp:
        fp.write(t + "\n")


states, ends = [], []       # oyunlardan gerçek durumlar (hamle 400 sims ile seçilir)
for g, d in enumerate(generate_decks(12, 99)):
    f, idx, tot = sum(1 << x for x in d[:5]), 5, 0
    while f and idx < 24:
        r = sum(1 << x for x in d[idx:])
        (states if 24 - idx > 5 else ends).append((f, r, tot, 24 - idx))
        if 24 - idx <= 5:
            break
        m, s = solver_fast.best_move_mask(f, r, 400, tot, 1200., 120., g * 100 + idx)
        f ^= m
        tot += s
        while f.bit_count() < 5 and idx < 24:
            f |= 1 << d[idx]
            idx += 1

log(f"== {time.strftime('%Y-%m-%d %H:%M')} yüksüz süre | {len(states)} durum | bilgisayarın o anki CPU yükü %{psutil.cpu_percent(3):.0f}")
for sims in (400, 3200, 6400, 12800, 25600, 50000):
    T = []
    for i, (f, r, tot, nr) in enumerate(states):
        t = time.perf_counter()
        solver_fast.best_move_mask(f, r, sims, tot, 1200., 120., i)
        T.append(1000 * (time.perf_counter() - t))
    log(f"hızlı motor s{sims:<6d} ort {sum(T)/len(T):6.0f} ms | en yavaş {max(T):6.0f} ms")
rng = random.Random(4)
for k in (5, 6, 7):
    T = []
    for f, r, tot, nr in [s for s in states + ends if s[3] == k][:6] or []:
        solver._GLOBAL_SCORE_MEMO.clear()
        solver._GLOBAL_UTIL_MEMO.clear()
        t = time.perf_counter()
        solver._best_move_mask(f, r, sims=0, current_score=tot, exact_k=k)
        T.append(1000 * (time.perf_counter() - t))
    if T:
        log(f"saf Python DP, destede {k} kart ({len(T)} durum): ort {sum(T)/len(T):6.0f} ms | en yavaş {max(T):6.0f} ms")
