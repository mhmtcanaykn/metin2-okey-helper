"""Aday ayarların son doğrulaması (hızlı motor, results.csv'ye yazar). Aynı desteler: bench.py ile aynı üreteç.
python verify.py ad,sims,k [ad,sims,k ...]   -> seed 42 (1000) ve seed 7 (2000)"""
import csv, os, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import cpu, exp
from benchmark import generate_decks

cfgs = [a.split(",") for a in sys.argv[1:]]
exp.run(exp.decks(30, 1), sims=30)
for n, seed in ((1000, 42), (2000, 7)):
    D = np.array(generate_decks(n, seed), dtype=np.int64)
    assert (np.sort(D, 1) == np.arange(24)).all()
    print("== seed", seed, flush=True)
    base = None
    for name, sims, k in cfgs:
        path = os.path.join(HERE, "runs", f"{name}_{seed}.npy")
        done = os.path.exists(path)     # bitmiş olanı yeniden koşma
        s, dt = (np.load(path), 0) if done else exp.run(D, sims=int(sims), k=int(k))
        base = s if base is None else base
        exp.line(name, s, base, dt)
        if done:
            continue
        with open(os.path.join(HERE, "results.csv"), "a", newline="") as fp:
            csv.writer(fp).writerow([time.strftime("%Y-%m-%d %H:%M:%S"), name, n, seed, sims, k, round(s.mean(), 2),
                                     round(s.std(), 2), round((s >= 300).mean() * 100, 1), round((s >= 400).mean() * 100, 1), ""])
        np.save(path, s)
cpu.governor().finish()
