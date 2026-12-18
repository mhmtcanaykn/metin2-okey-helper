"""CEM, Monte Carlo AÇIKKEN: rollout parametreleri MC'li oyunun altın sonucuna göre aranır.
Her turda tüm adaylar aynı destelerde (CRN); seçim ayrı doğrulama destelerinde. Seed 42/7 kullanılmaz.
python cem_mc.py [bitis_saati HH:MM]  -> cem_mc.json"""
import json, os, sys, time
import numpy as np
import cpu, exp, fast

SIMS, N, POP, ELITE, NVAL = 120, 2500, 32, 8, 20000
STD0 = np.array([4, .5, .15, 4, 3, 1.5, .8, 2, .12, .12, .12, .12, .06, .06, .12, .12, .04, .06, .04, 3, .5, 1, 1, .15, .08, .12, 2, 3])


def obj(s):
    """Altın oranı + az miktarda yumuşak sinyal (gürültüyü azaltır) + küçük gümüş payı."""
    return (100 * (s >= 400) + 60 / (1 + np.exp(-(s - 395) / 15)) + 10 * (s >= 300)).mean()


if __name__ == "__main__":
    stop = sys.argv[1] if len(sys.argv) > 1 else "16:30"
    rng = np.random.default_rng(99)
    seeds = [json.load(open(f"cem_{n}.json"))["params"] for n in ("sigmoid", "hinge")]
    mean, std = fast.P0.copy(), STD0 * 0.7
    exp.run(exp.decks(30, 1), sims=30)
    V = exp.decks(NVAL, 555001)
    base, _ = exp.run(V, sims=SIMS)
    best_j, best_p, stale = obj(base), fast.P0.copy(), 0
    exp.line("baslangic", base, base, 0)
    for g in range(1, 100):
        t = time.time()
        D = exp.decks(N, 600000 + g)
        C = [mean + std * rng.standard_normal(28) for _ in range(POP - 2)] + [mean.copy(), best_p.copy()]
        if g == 1:
            C[:2] = [np.array(x) for x in seeds]
        J = np.array([obj(exp.run(D, sims=SIMS, p=c)[0]) for c in C])
        E = np.array(C)[np.argsort(-J)[:ELITE]]
        mean = .4 * mean + .6 * E.mean(0)
        std = np.maximum(.05 * STD0, .5 * std + .5 * E.std(0))
        print(f"tur {g} {time.time()-t:.0f}s egitim en iyi {J.max():.2f} ortanca {np.median(J):.2f} mevcut-en-iyi {J[-1]:.2f} std {(std/STD0).mean():.2f}", flush=True)
        if g % 2 == 0:
            s, dt = exp.run(V, sims=SIMS, p=mean)
            exp.line(f"  dogrulama (ortalama) J={obj(s):.2f}/{best_j:.2f}", s, base, dt)
            stale += 1
            if obj(s) > best_j:
                stale = 0 if obj(s) > best_j + .1 else stale
                best_j, best_p = obj(s), mean.copy()
                json.dump({"params": best_p.tolist(), "J": best_j, "J0": obj(base), "gen": g, "sims": SIMS}, open("cem_mc.json", "w"))
            if stale >= 4:
                print("durdu: yakinsadi"); break
        if time.strftime("%H:%M") >= stop:
            print("durdu: saat"); break
    cpu.governor().finish()
