"""Paralel 1000-oyunluk sabit-seed benchmark aracı (results.csv'ye kaydeder).

Kullanım:
  python benchmark.py                       # 1000 oyun, varsayılan sürüm (sims=120, exact_k=5)
  python benchmark.py 1000 360 6 live_v4    # 1000 oyun, sims=360, exact_k=6, etiket='live_v4'
  python benchmark.py --suite 1000          # Tüm sürümleri (baseline dahil) 1000 oyunda karşılaştır
"""
import csv
import datetime
import itertools
import math
import multiprocessing as mp
import os
import random
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import solver

CSV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.csv")
CSV_HEADER = [
    "date", "version", "n_games", "seed", "sims", "exact_k",
    "mean", "std", "pct_300_plus", "pct_400_plus", "avg_ms_per_move",
]


# --- Orijinal v0 baseline (karşılaştırma için dondurulmuş kopya) ---
_ORIG_ALL_TRIPLES = [
    (t, solver.score(t)) for t in itertools.combinations(solver.DECK, 3) if solver.score(t)
]
_ORIG_BY_CARD = {
    k: [(t, s) for t, s in _ORIG_ALL_TRIPLES if k in t] for k in solver.DECK
}


def _orig_potential(card, others, remaining):
    others_s, rem_s = set(others), set(remaining)
    val = 0.0
    for t, s in _ORIG_BY_CARD[card]:
        need = 0
        for x in t:
            if x == card or x in others_s:
                continue
            if x not in rem_s:
                break
            need += 1
        else:
            val += s / (1 + 3 * need)
    return val


def _orig_greedy(field, remaining, play_threshold=60):
    cs = solver.combos(field)
    if cs and (cs[0][0] >= play_threshold or not remaining or len(field) < solver.FIELD_SIZE):
        return ("play", cs[0][1])
    if not remaining:
        return ("discard", min(field)) if field else None
    worst = min(field, key=lambda k: _orig_potential(k, [x for x in field if x != k], remaining))
    return ("discard", worst)


def _orig_rollout(field, deck):
    total = 0
    while field:
        m = _orig_greedy(field, deck)
        if m is None:
            break
        if m[0] == "discard" and not deck and not solver.combos(field):
            break
        field, g = solver.apply(field, deck, m)
        total += g
    return total


def _orig_best_move(field, seen, sims, rng):
    field = list(field)
    remaining = [k for k in solver.DECK if k not in field and k not in seen]
    moves = solver.candidate_moves(field)
    if not moves:
        return None
    if len(moves) == 1:
        return moves[0]
    best, best_val = None, -1.0
    for m in moves:
        tot = 0
        for _ in range(sims):
            deck = remaining[:]
            rng.shuffle(deck)
            f, g = solver.apply(field, deck, m)
            tot += g + _orig_rollout(f, deck)
        avg = tot / sims
        if avg > best_val:
            best, best_val = m, avg
    return best


def _run_one_game(args):
    deck_idx, game_seed, mode, sims, exact_k = args
    rng = random.Random(game_seed)

    if mode == "v0_baseline":
        deck = [solver.DECK[i] for i in reversed(deck_idx)]
        field = [deck.pop() for _ in range(solver.FIELD_SIZE)]
        seen, total, moves = [], 0, 0
        t0 = time.perf_counter()
        while field:
            m = _orig_best_move(field, seen, sims=sims, rng=rng)
            moves += 1
            if m is None or (m[0] == "discard" and not deck and not solver.combos(field)):
                break
            seen += m[1] if m[0] == "play" else [m[1]]
            field, g = solver.apply(field, deck, m)
            total += g
        return total, moves, time.perf_counter() - t0

    # Yeni bitmask çözücü
    f = (
        (1 << deck_idx[0]) | (1 << deck_idx[1]) | (1 << deck_idx[2])
        | (1 << deck_idx[3]) | (1 << deck_idx[4])
    )
    r = ((1 << 24) - 1) ^ f
    idx = solver.FIELD_SIZE
    total = 0
    moves = 0
    score_memo = {}
    util_memo = {}
    use_gold = (mode != "score_only")

    t0 = time.perf_counter()
    while f:
        cs = total if use_gold else None
        m = solver._best_move_mask(
            f, r, sims=sims, rng=rng, current_score=cs, exact_k=exact_k,
            score_memo=score_memo, util_memo=util_memo,
        )
        moves += 1
        if m is None:
            break
        is_play, mm, s = m
        if is_play:
            total += s
            f ^= mm
            need = solver.FIELD_SIZE - f.bit_count()
            while need > 0 and idx < 24:
                b = 1 << deck_idx[idx]
                f |= b
                r ^= b
                idx += 1
                need -= 1
        else:
            f ^= mm
            if idx < 24:
                b = 1 << deck_idx[idx]
                f |= b
                r ^= b
                idx += 1
    return total, moves, time.perf_counter() - t0


def generate_decks(n_games, seed=42):
    rng = random.Random(seed)
    decks = []
    for _ in range(n_games):
        d = list(range(24))
        rng.shuffle(d)
        decks.append(d)
    return decks


def run_benchmark(version, n_games=1000, seed=42, mode="new", sims=120, exact_k=5, log_csv=True):
    decks = generate_decks(n_games, seed=seed)
    tasks = [(decks[i], seed * 100000 + i, mode, sims, exact_k) for i in range(n_games)]

    workers = max(1, (os.cpu_count() or 4) // 2 - 1)
    t_wall = time.perf_counter()
    results = []
    chunk = max(1, n_games // (workers * 6))
    with mp.Pool(processes=workers) as pool:
        for res in pool.imap_unordered(_run_one_game, tasks, chunksize=chunk):
            results.append(res)
    wall_s = time.perf_counter() - t_wall

    scores = [x[0] for x in results]
    total_moves = sum(x[1] for x in results)
    total_cpu_s = sum(x[2] for x in results)

    mean = statistics.mean(scores)
    std = statistics.stdev(scores) if len(scores) > 1 else 0.0
    p300 = sum(s >= 300 for s in scores) / n_games * 100.0
    p400 = sum(s >= 400 for s in scores) / n_games * 100.0
    avg_ms = (total_cpu_s / max(1, total_moves)) * 1000.0

    print(
        f"[{version:22s}] {n_games:4d} oyun ({wall_s:5.1f}s duvar) | "
        f"ort: {mean:6.2f} ± {std:5.2f} | "
        f"300+: {p300:5.1f}% | 400+: {p400:5.1f}% | "
        f"{avg_ms:6.1f} ms/hamle",
        flush=True,
    )

    if log_csv:
        file_exists = os.path.exists(CSV_PATH)
        with open(CSV_PATH, "a", newline="", encoding="utf-8") as fp:
            w = csv.writer(fp)
            if not file_exists:
                w.writerow(CSV_HEADER)
            w.writerow([
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                version, n_games, seed, sims, exact_k,
                f"{mean:.2f}", f"{std:.2f}", f"{p300:.1f}", f"{p400:.1f}", f"{avg_ms:.2f}",
            ])
    return mean, std, p300, p400, avg_ms


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--suite":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
        run_benchmark("v0_baseline_s30", n_games=n, seed=42, mode="v0_baseline", sims=30, exact_k=0)
        run_benchmark("v1_cem_rollout_only", n_games=n, seed=42, mode="new", sims=0, exact_k=0)
        run_benchmark("v2_cem_plus_dp6", n_games=n, seed=42, mode="new", sims=0, exact_k=6)
        run_benchmark("v3_crn_mc120_dp5", n_games=n, seed=42, mode="new", sims=120, exact_k=5)
        run_benchmark("v4_live_mc240_dp6", n_games=n, seed=42, mode="new", sims=240, exact_k=6)
    else:
        n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
        sims = int(sys.argv[2]) if len(sys.argv) > 2 else 120
        exact_k = int(sys.argv[3]) if len(sys.argv) > 3 else 5
        ver = sys.argv[4] if len(sys.argv) > 4 else f"solver_s{sims}_k{exact_k}"
        run_benchmark(ver, n_games=n, seed=42, mode="new", sims=sims, exact_k=exact_k)
