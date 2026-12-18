"""Altına göre CEM: solver.py parametrelerinden sıcak başlangıç, yumuşak hedef, sims=0, ortak desteler.
python cem_gold.py sigmoid|hinge   -> arastirma/cem_<hedef>.json"""
import json, math, multiprocessing as mp, os, random, sys, time
import numpy as np
import mc, solver
import cpu

OBJ = {"sigmoid": lambda s: 100.0 / (1.0 + math.exp(-(s - 395) / 15.0)),   # 390/400 arasına ortalı
       "hinge": lambda s: max(0.0, s - 350.0)}
CFG0 = {"sims": 0, "exact_k": -1}
PATIENCE, MAX_GEN, POP, ELITE, N_TRAIN, N_VAL = 8, 80, 60, 12, 2000, 6000


def scores(args):
    p, decks = args
    cfg = dict(CFG0, params=p)
    return [mc.play((d, 0, cfg))[0] for d in decks]


def decks_for(n, seed):
    rng = random.Random(seed)
    return [rng.sample(range(24), 24) for _ in range(n)]


def evaluate(pool, ps, decks):
    chunk = 250
    parts = [(p, decks[i:i + chunk]) for p in ps for i in range(0, len(decks), chunk)]
    out = pool.map(scores, parts, chunksize=1); k = len(parts) // len(ps)
    return [sum(out[i * k:(i + 1) * k], []) for i in range(len(ps))]


def desc(s):
    n = len(s); return f"ort {sum(s)/n:.2f} 300+ {sum(x>=300 for x in s)/n:.2%} 400+ {sum(x>=400 for x in s)/n:.2%}"


if __name__ == "__main__":
    name = sys.argv[1]; obj = OBJ[name]
    J = lambda s: sum(map(obj, s)) / len(s)
    p0 = list(solver._ROLLOUT_PARAMS)
    base_std = np.array([4, .5, .15, 4, 3, 1.5, .8, 2, .12, .12, .12, .12, .06, .06, .12, .12, .04, .06, .04,
                         3, .5, 1, 1, .15, .08, .12, 2, 3])
    mean, std = np.array(p0), base_std.copy()
    rng = np.random.default_rng(31 if name == "sigmoid" else 32)
    val = decks_for(N_VAL, 987654)          # seed 42 kullanılmaz: son test seti temiz kalsın
    with cpu.pool() as pool:
        v0 = evaluate(pool, [p0], val)[0]
        best_j, best_p, best_s, stale = J(v0), p0, v0, 0
        print(f"{name} baslangic J={best_j:.3f} {desc(v0)}", flush=True)
        for g in range(1, MAX_GEN + 1):
            t0 = time.perf_counter()
            tr = decks_for(N_TRAIN, 10_000 + g)  # tur içinde tüm adaylar aynı destelerde (CRN)
            C = [mean + std * rng.standard_normal(len(mean)) for _ in range(POP - 2)] + [mean.copy(), np.array(best_p)]
            js = [J(s) for s in evaluate(pool, [c.tolist() for c in C], tr)]
            o = sorted(range(POP), key=lambda i: -js[i])
            E = np.array([C[i] for i in o[:ELITE]])
            mean = .3 * mean + .7 * E.mean(0)
            std = np.maximum(.04 * base_std, .4 * std + .6 * E.std(0))
            vs = evaluate(pool, [mean.tolist(), C[o[0]].tolist()], val)
            i = max((0, 1), key=lambda i: J(vs[i])); j = J(vs[i])
            stale += 1
            if j > best_j + 1e-9:
                if j > best_j + .005 * abs(best_j): stale = 0      # anlamlı iyileşme sayacı sıfırlar
                best_j, best_p, best_s = j, [mean.tolist(), C[o[0]].tolist()][i], vs[i]
            print(f"tur {g:2d} {time.perf_counter()-t0:.0f}s egitim={js[o[0]]:.3f} dogrulama={j:.3f} en_iyi={best_j:.3f} "
                  f"durgun={stale} | {desc(vs[i])} | std/std0 {float((std/base_std).mean()):.2f}", flush=True)
            json.dump({"obj": name, "params": [round(x, 5) for x in best_p], "J": best_j, "J0": J(v0), "desc": desc(best_s), "gen": g},
                      open(os.path.join(mc.HERE, f"cem_{name}.json"), "w"), indent=1)
            if stale >= PATIENCE:
                print("durdu: yakinsadi"); break
