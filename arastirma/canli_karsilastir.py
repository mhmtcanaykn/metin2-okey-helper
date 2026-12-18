"""Kayıtlı gerçek oyunları aynı kart sırasıyla simülasyonda yeniden oynatır; canlı önerilerle karşılaştırır. (yalnızca okur)
python arastirma/canli_karsilastir.py [tekrar sayısı]"""
import glob
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
import cpu
import fast
import oracle
import solver
import solver_fast

cpu.low_priority()
REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 100
W = (solver.W_GOLD, solver.W_SILVER)
LET = {"M": "B", "K": "R", "S": "Y"}
TR = {v: k for k, v in LET.items()}
card = lambda s: (int(s[0]), LET[s[1]])
name = lambda c: f"{c[0]}{TR[c[1]]}"
FULL = (1 << 24) - 1


def move_text(m):
    if m is None:
        return "BITIR"
    if m[0] == "play":
        return f"OYNA {' '.join(map(name, sorted(m[1])))} (+{solver.score(m[1])})"
    return f"AT {name(m[1])}"


def sim_moves(field, seen, cur, n=40):
    """Simülasyon motorunun (s400) n farklı tohumla seçtiği hamleler: {metin: adet}"""
    f, s = solver._cards_to_mask(field), solver._cards_to_mask(seen)
    r = FULL ^ f ^ s
    out = {}
    if r.bit_count() <= solver.EXACT_K:
        return {move_text(solver.best_move(field, seen, current_score=cur)): n}
    for i in range(n):
        m, pts = solver_fast.best_move_mask(f, r, 400, cur, *W, 1000 + i)
        cs = solver._mask_to_cards(m)
        t = move_text(("play", cs) if pts else ("discard", cs[0]))
        out[t] = out.get(t, 0) + 1
    return out


def replay(order, seed):
    """Canlı solver.py ile tam oyun."""
    rng, f, idx, seen, tot = random.Random(seed), list(order[:5]), 5, [], 0
    while f:
        m = solver.best_move(f, seen, current_score=tot, rng=rng)
        if m is None:
            break
        gone = m[1] if m[0] == "play" else [m[1]]
        tot += solver.score(gone) if m[0] == "play" else 0
        f = [c for c in f if c not in gone]
        seen += gone
        while len(f) < 5 and idx < 24:
            f.append(order[idx])
            idx += 1
    return tot


def main():
    rows, decks = [], []
    for path in sorted(glob.glob(os.path.join(ROOT, "oyun_kayitlari", "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        order = [card(c) for g in d["cekilis_sirasi"] for c in g.split()]
        missing = [c for c in solver.DECK if c not in order]
        print(f"\n### {os.path.basename(path)}  kayıtlı puan {d['puan']}  görülmeyen kart: {' '.join(map(name, missing)) or 'yok'}")
        if len(set(order)) != len(order) or len(order[:5]) < 5 or len(missing) > 1 or len(d["cekilis_sirasi"][0].split()) != 5:
            print("sıra yeniden kurulamıyor, atlandı")
            continue
        order += missing                # yalnızca en son açılan kart eksikse yeri belli
        seen, obeyed, agree, total, low = [], 0, 0.0, 0, []
        for t in d["turlar"]:
            if t["oneriler"]:
                o = t["oneriler"][0]
                field = [card(c) for c in o["saha"].split()]
                assert 24 - len(seen) - len(field) - o["deste"] in (0, 1), "deste tutmuyor"
                sim = sim_moves(field, seen, o["puan"])
                share = sim.get(o["oneri"], 0) / sum(sim.values())
                total += 1
                agree += share
                obeyed += o["oneri"] in t["yapilan"]
                if share < 1:
                    low.append(f"   {o['saha']} puan {o['puan']}: canlı {o['oneri']} | simülasyon {sim}")
            for a in t["yapilan"]:
                seen += [card(c) for c in a.split("(")[0].split()[1:]]
        print(f"öneri {total}; uyulan {obeyed}; canlı önerinin simülasyonda seçilme oranı ort. %{100*agree/total:.0f}")
        print(*low, sep="\n")
        idx = [solver._CARD_TO_IDX[c] for c in order]
        decks.append(idx)
        rows.append((os.path.basename(path)[11:19], d["puan"], [replay(order, s) for s in range(3)], oracle.solve_deck(idx)[0]))
    D = np.repeat(np.array(decks, np.int64), REPS, 0)
    out = np.empty(len(D), np.int64)
    order = np.arange(len(D))
    jobs = [order[i:i + 5] for i in range(0, len(D), 5)]
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda j: fast.game_block(fast.P0, D, int(j[0]), int(j[-1]) + 1, 400, 5, *W, 10000., 1000., 77, out), jobs))
    out = out.reshape(len(decks), REPS)
    print("\noyun      kayıtlı  solver.py ile 3 tekrar      simülasyon ort. (%10-%90)   300+   400+   en yüksek")
    for (n, p, three, best), s in zip(rows, out):
        print(f"{n}  {p:5d}    {str(three):24s}  {s.mean():5.0f}  ({np.percentile(s,10):.0f}-{np.percentile(s,90):.0f})"
              f"           %{100*(s>=300).mean():3.0f}   %{100*(s>=400).mean():3.0f}   {best}")
    np.save(os.path.join(HERE, "runs", "canli_desteler.npy"), out)


if __name__ == "__main__":
    main()
