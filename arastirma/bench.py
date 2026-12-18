"""python bench.py <politika:old|sigmoid|hinge> <kural:w1200|w600|reach> <sims> <exact_k> [n] [seed] [workers]"""
import json, os, sys
import cpu, mc
RULE = dict(p_min=.03, wg_safe=3000., ws_silver=600., wg_reach=1200., ws_reach=120.)

if __name__ == "__main__":
    pol, rule, sims, k = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    n = int(sys.argv[5]) if len(sys.argv) > 5 else 1000
    seed = int(sys.argv[6]) if len(sys.argv) > 6 else 42
    w = int(sys.argv[7]) if len(sys.argv) > 7 else None
    cfg = dict(sims=sims, exact_k=k)
    if pol != "old":
        cfg["params"] = json.load(open(os.path.join(mc.HERE, f"cem_{pol}.json")))["params"]
    cfg.update({"w1200": dict(wg=1200., ws=120.), "w600": dict(wg=600., ws=80.), "reach": dict(rule=RULE)}[rule])
    mc.run(f"s3_{pol}_{rule}_s{sims}_dp{k}", cfg, n, seed, workers=w)
    cpu.governor().finish()      # uzun testten sonra 5 dk ara
