"""Aşama 3: parametreli B1 racing Monte Carlo + 1000 oyunluk eşleştirilmiş benchmark.

Simülasyon skorları ham saklanır, fayda (utility) sonradan uygulanır. Böylece "400 ulaşılabilir mi"
kuralı aynı simülasyonlardan karar verebilir. rule=None iken stage2/run_stage2.py b1_race ile aynı kararı verir.
Her oyunun skoru arastirma/runs/<sürüm>.json'a yazılır (eşleştirilmiş karşılaştırma için).
"""
import csv, datetime, json, math, multiprocessing as mp, os, random, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import solver
import cpu
from benchmark import generate_decks

CSV_PATH = os.path.join(HERE, "results.csv")
_FM = {}


def policy(params):
    if params is None:
        return solver._FAST_ROLLOUT_MOVE
    key = tuple(params)
    if key not in _FM:
        _FM[key] = solver._compile_rollout_policy(key)
    return _FM[key]


def candidates(f):
    b = [1 << i for i in range(24) if f >> i & 1]
    nf = len(b); out = []
    for i in range(nf - 2):
        for j in range(i + 1, nf - 1):
            for k in range(j + 1, nf):
                m3 = b[i] | b[j] | b[k]
                s = solver._TRIPLE_SCORE.get(m3)
                if s:
                    if s == 100:
                        col = ((m3 & -m3).bit_length() - 1) % 3
                        N = solver._NUM_MASK
                        if ((f ^ m3) & (N[6] | N[7] | N[8] | 1 << (12 + col) | 1 << (9 + col))) == 0:
                            return [(True, m3, 100)], nf
                    out.append((True, m3, s))
    return out + [(False, x, 0) for x in b], nf


def weights(cur, scores, cfg):
    """(wg, ws): 400 bonusu ve 300 bonusu."""
    rule = cfg.get("rule")
    if not rule:
        return cfg["wg"], cfg["ws"]
    if cur >= 300:                         # gümüş garanti: altın için risk al
        return rule["wg_safe"], 0.0
    p4 = max(sum(x >= 400 for x in v) / len(v) for v in scores)
    if p4 < rule["p_min"]:                 # 400 pratikte ulaşılamaz: gümüşü garantile
        return 0.0, rule["ws_silver"]
    return rule["wg_reach"], rule["ws_reach"]


def pick(f, r, cur, rng, cfg, fm, sm, um):
    nr = r.bit_count()
    if nr <= cfg["exact_k"]:
        return solver._exact_best_move_mask(f, r, sm, current_score=cur, util_memo=um)[0]
    sims = cfg["sims"]
    if sims <= 0:
        return fm(f, r, nr)
    moves, nf = candidates(f)
    if len(moves) == 1:
        return moves[0]
    rb = [1 << i for i in range(24) if r >> i & 1]
    s1 = max(25, sims // 3); s2 = max(0, sims - s1)
    roll = solver._rollout_mask
    sc = [[] for _ in moves]
    end = min(8 - nf, nr)

    def batch(cands, n):
        for _ in range(n):
            rng.shuffle(rb)
            draw = 0
            for i in range(end):
                draw |= rb[i]
            b0 = rb[0]
            for mi in cands:
                is_play, mm, s = moves[mi]
                if is_play:
                    sc[mi].append(cur + s + roll(f ^ mm | draw, r ^ draw, rb, end, fm))
                else:
                    sc[mi].append(cur + roll(f ^ mm | b0, r ^ b0, rb, 1, fm))

    alli = range(len(moves))
    batch(alli, s1)
    wg, ws = weights(cur, sc, cfg)
    util = lambda t: t + (wg + ws if t >= 400 else ws if t >= 300 else 0.0)
    U = [[util(t) for t in v] for v in sc]
    means = [sum(v) / s1 for v in U]
    best = max(alli, key=lambda i: means[i])
    cont = [best]
    for i in alli:
        if i == best:
            continue
        d = [a - b for a, b in zip(U[best], U[i])]
        md = sum(d) / s1
        se = math.sqrt(sum((x - md) ** 2 for x in d) / (s1 - 1) / s1)
        if md <= 2.3 * se + 1e-6:
            cont.append(i)
    if len(cont) > 1 and s2:
        batch(cont, s2)
        best = max(cont, key=lambda i: sum(map(util, sc[i])) / len(sc[i]))
    return moves[best]


def play(args):
    d, gseed, cfg = args
    cpu.turn()
    rng = random.Random(gseed); fm = policy(cfg.get("params"))
    f = 0
    for i in range(5):
        f |= 1 << d[i]
    r = ((1 << 24) - 1) ^ f
    idx, tot, n, tsum, tmax = 5, 0, 0, 0.0, 0.0
    sm, um = {}, {}
    while f:
        t0 = time.perf_counter()
        m = pick(f, r, tot, rng, cfg, fm, sm, um)
        dt = time.perf_counter() - t0
        n += 1; tsum += dt; tmax = max(tmax, dt)
        if m is None:
            break
        f ^= m[1]; tot += m[2]
        while f.bit_count() < 5 and idx < 24:
            b = 1 << d[idx]; f |= b; r ^= b; idx += 1
    return tot, n, tsum, tmax


def run(version, cfg, n_games=1000, seed=42, log=True, workers=None):
    decks = generate_decks(n_games, seed)
    tasks = [(decks[i], seed * 100000 + i, cfg) for i in range(n_games)]
    t0 = time.perf_counter()
    with cpu.pool(workers) as pool:
        res = pool.map(play, tasks, chunksize=5)
    s = [x[0] for x in res]
    mean, std = statistics.mean(s), statistics.stdev(s)
    p3 = 100 * sum(x >= 300 for x in s) / n_games; p4 = 100 * sum(x >= 400 for x in s) / n_games
    ms = 1000 * sum(x[2] for x in res) / sum(x[1] for x in res); mx = 1000 * max(x[3] for x in res)
    print(f"[{version}] n={n_games} seed={seed} {time.perf_counter()-t0:.0f}s | ort {mean:.2f}±{std:.1f} | 300+ {p3:.1f} | "
          f"400+ {p4:.1f} | ort {ms:.0f} ms, en yavas {mx:.0f} ms", flush=True)
    if log:
        os.makedirs(os.path.join(HERE, "runs"), exist_ok=True)
        with open(os.path.join(HERE, "runs", f"{version}__seed{seed}.json"), "w") as fp:
            json.dump({"cfg": cfg, "seed": seed, "scores": s, "avg_ms": ms, "max_ms": mx}, fp)
        with open(CSV_PATH, "a", newline="", encoding="utf-8") as fp:
            csv.writer(fp).writerow([datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), version, n_games, seed,
                cfg["sims"], cfg["exact_k"], f"{mean:.2f}", f"{std:.2f}", f"{p3:.1f}", f"{p4:.1f}", f"{ms:.2f}"])
    return s
