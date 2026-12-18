"""Hızlı motorla eşleştirilmiş deneyler (aynı desteler). Seçim desteleri seed 42/7'den ayrıdır.
Kullanım: from exp import run, table  |  python exp.py <grup>"""
import json, os, sys, time
import numpy as np
import cpu, fast

BASE = dict(sims=400, k=5, wg=1200., ws=120., dg=10000., ds=1000., p=None)


def decks(n, seed):
    rng = np.random.default_rng(seed)
    return np.argsort(rng.random((n, 24)), axis=1).astype(np.int64)


def run(D, **kw):
    c = dict(BASE, **kw)
    p = fast.P0 if c["p"] is None else np.asarray(c["p"], float)
    t = time.time()
    s = fast.games(p, D, c["sims"], c["k"], c["wg"], c["ws"], c["dg"], c["ds"], 1)
    return s, time.time() - t


def line(name, s, base, dt):
    g, b = (s >= 400) * 100., (base >= 400) * 100.
    g3, b3 = (s >= 300) * 100., (base >= 300) * 100.
    se = lambda x: x.std() / len(x) ** .5
    print(f"{name:34s} ort {s.mean():6.2f} | 300+ {g3.mean():5.2f} ({(g3-b3).mean():+.2f}±{se(g3-b3):.2f}) | "
          f"400+ {g.mean():5.2f} ({(g-b).mean():+.2f}±{se(g-b):.2f}) | {dt:.0f}s", flush=True)


def table(cfgs, n=20000, seed=777001):
    D = decks(n, seed); base = None
    for name, kw in cfgs:
        s, dt = run(D, **kw)
        base = s if base is None else base
        line(name, s, base, dt)


GROUPS = {
    "ana": [("s400 dp5 w1200/120", {}), ("s120", dict(sims=120)), ("dp6", dict(k=6)), ("dp7", dict(k=7)), ("w600/80", dict(wg=600., ws=80.)),
            ("w3000/120", dict(wg=3000., ws=120.)), ("w1200/0", dict(ws=0.)), ("w1200/400", dict(ws=400.)), ("w0/0", dict(wg=0., ws=0.)),
            ("s1600", dict(sims=1600))],
    "sims": [("s120", dict(sims=120)), ("s400", {}), ("s800", dict(sims=800)), ("s1600", dict(sims=1600)), ("s4000", dict(sims=4000))],
    "k": [("dp5", {}), ("dp6", dict(k=6)), ("dp7", dict(k=7))],
    "w": [("w1200/120", {}), ("w600/80", dict(wg=600., ws=80.)), ("w2400/120", dict(wg=2400., ws=120.)),
          ("w5000/120", dict(wg=5000., ws=120.)), ("w1200/0", dict(ws=0.)), ("w1200/400", dict(ws=400.)), ("w0/0", dict(wg=0., ws=0.))],
}
if __name__ == "__main__":
    run(decks(30, 1), sims=30)      # derleme
    for g in sys.argv[2:] or [sys.argv[1]]:
        print("==", g, flush=True); table(GROUPS[g], n=int(os.environ.get("N", 20000)))
    cpu.governor().finish()
