"""Metin2 Okey kesin Oracle çözücüsü (deste sırası biliniyorsa en yüksek puan).

Durum: (field_mask, idx) — sahadaki kart kümesi (<=5) ve destede çekilecek sıradaki
kart indeksi (5..24). Kesin DP / memoization ile her karıştırmanın matematiksel
üst sınırını (Clairvoyant tavanını) hesaplar.

Kullanım:
  python oracle.py           # 1000 oyun (seed=42), results.csv'ye 'oracle' yazar
  python oracle.py 200 42    # 200 oyun (seed=42)
"""
import csv
import datetime
import multiprocessing as mp
import os
import random
import statistics
import sys
import time

import solver

CSV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arastirma", "results.csv")
CSV_HEADER = [
    "date", "version", "n_games", "seed", "sims", "exact_k",
    "mean", "std", "pct_300_plus", "pct_400_plus", "avg_ms_per_move",
]

_TRIPLE_SCORE = solver._TRIPLE_SCORE


def solve_oracle_from(field_mask, deck_bits, idx0=0, memo=None):
    """Belirli bir gelecek kart sırası `deck_bits[idx0:]` için kesin maksimum ek puan.

    `memo` sözlüğü aynı deste sırasındaki farklı aday hamleler arasında paylaşılabilir
    (PIMC için ortak DP tablosu).
    """
    n_deck = len(deck_bits)
    if memo is None:
        memo = {}
    ts = _TRIPLE_SCORE

    def dfs(f, idx):
        key = (f << 5) | idx
        v = memo.get(key)
        if v is not None:
            return v
        if f == 0:
            return 0

        bits = []
        tmp = f
        while tmp:
            lsb = tmp & -tmp
            bits.append(lsb)
            tmp ^= lsb
        nb = len(bits)

        if idx == n_deck:
            best = 0
            if nb >= 3:
                for i in range(nb - 2):
                    bi = bits[i]
                    for j in range(i + 1, nb - 1):
                        bij = bi | bits[j]
                        for k in range(j + 1, nb):
                            s = ts.get(bij | bits[k])
                            if s and s > best:
                                best = s
            memo[key] = best
            return best

        best = 0
        # 1. Geçerli üçlü oyna, sahayı 5'e tamamla
        if nb >= 3:
            need = 8 - nb
            end = idx + need
            if end > n_deck:
                end = n_deck
            draw_mask = 0
            for t in range(idx, end):
                draw_mask |= deck_bits[t]
            for i in range(nb - 2):
                bi = bits[i]
                for j in range(i + 1, nb - 1):
                    bij = bi | bits[j]
                    for k in range(j + 1, nb):
                        m3 = bij | bits[k]
                        s = ts.get(m3)
                        if s:
                            val = s + dfs((f ^ m3) | draw_mask, end)
                            if val > best:
                                best = val

        # 2. Bir kart at, 1 kart çek
        nxt = deck_bits[idx]
        nidx = idx + 1
        for b in bits:
            val = dfs((f ^ b) | nxt, nidx)
            if val > best:
                best = val

        memo[key] = best
        return best

    return dfs(field_mask, idx0)


def solve_deck(deck_idx):
    """24 kartlık çekim sırası (`deck_idx[0..23]`) için kesin maksimum oyun puanı."""
    f0 = (
        (1 << deck_idx[0]) | (1 << deck_idx[1]) | (1 << deck_idx[2])
        | (1 << deck_idx[3]) | (1 << deck_idx[4])
    )
    deck_bits = [1 << deck_idx[i] for i in range(5, 24)]
    t0 = time.perf_counter()
    sc = solve_oracle_from(f0, deck_bits, 0)
    return sc, time.perf_counter() - t0


def generate_decks(n_games, seed=42):
    rng = random.Random(seed)
    decks = []
    for _ in range(n_games):
        d = list(range(24))
        rng.shuffle(d)
        decks.append(d)
    return decks


def run_oracle_benchmark(n_games=1000, seed=42, log_csv=True):
    decks = generate_decks(n_games, seed=seed)
    workers = max(1, (os.cpu_count() or 4) // 2 - 1)
    t_wall = time.perf_counter()
    chunk = max(1, n_games // (workers * 6))
    results = []
    with mp.Pool(processes=workers) as pool:
        for r in pool.imap_unordered(solve_deck, decks, chunksize=chunk):
            results.append(r)
    wall_s = time.perf_counter() - t_wall

    scores = [x[0] for x in results]
    total_cpu_s = sum(x[1] for x in results)

    mean = statistics.mean(scores)
    std = statistics.stdev(scores) if len(scores) > 1 else 0.0
    p300 = sum(s >= 300 for s in scores) / n_games * 100.0
    p400 = sum(s >= 400 for s in scores) / n_games * 100.0
    # Oracle tek seferde tüm oyunu çözer; oyun başına ortalama CPU süresi (ms)
    avg_ms_game = (total_cpu_s / n_games) * 1000.0

    print(
        f"[oracle                ] {n_games:4d} oyun ({wall_s:5.1f}s duvar) | "
        f"ort: {mean:6.2f} ± {std:5.2f} | "
        f"300+: {p300:5.1f}% | 400+: {p400:5.1f}% | "
        f"min={min(scores)} max={max(scores)} | {avg_ms_game:6.1f} ms/oyun",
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
                "oracle", n_games, seed, 0, 19,
                f"{mean:.2f}", f"{std:.2f}", f"{p300:.1f}", f"{p400:.1f}",
                f"{avg_ms_game:.2f}",
            ])
    return mean, std, p300, p400


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 42
    run_oracle_benchmark(n_games=n, seed=seed, log_csv=True)
