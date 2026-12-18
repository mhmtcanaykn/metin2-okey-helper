"""Hamle önerisi + beklenen final puan ve sandık şansı. Hamleyi solver.py seçer; buradaki sayılar onun
zaten oynattığı simülasyonlardan toplanır (ek hesap yok). Destede az kart kalınca değerler kesindir.

Monte Carlo şansları biraz temkinlidir: simülasyonda oyunun devamı hızlı politikayla oynanır, gerçekte daha iyi oynanır.
"""
import itertools
import random
from dataclasses import dataclass

import solver

FULL = (1 << 24) - 1
TRIPLES = [(frozenset(t), solver.score(t)) for t in itertools.combinations(solver.DECK, 3) if solver.score(t)]
FAST_SAMPLES = 4000 # aynısı, hızlı motorla (birkaç ms)
SAMPLES = 200       # çözücü simülasyon yapmadan karar verdiyse şanslar için oynatılan oyun sayısı (~0,1 sn)
TR = {"B": "M", "R": "K", "Y": "S"}


def percent(p):
    return "<%1" if 0 < p < 0.01 else ">%99" if 0.99 < p < 1 else f"%{100 * p:.0f}"


def names(cards):
    return " ".join(f"{n}{TR[c]}" for n, c in sorted(cards))


@dataclass
class Advice:
    move: tuple | None              # solver.best_move ile aynı biçim
    mean: float | None = None       # beklenen final puan
    gold: float | None = None       # 400+ olasılığı (0-1)
    silver: float | None = None     # 300+ olasılığı (altın dahil)
    why: str = ""                   # tek satırlık gerekçe
    exact: bool = False             # şanslar kesin hesap mı
    samples: int = 0                # değilse kaç simülasyondan


def _stats(totals):
    n = len(totals)
    return (sum(totals) / n, sum(t >= 400 for t in totals) / n, sum(t >= 300 for t in totals) / n) if n else (None,) * 3


def _draws(r, n):
    """r'den n kart çekmenin tüm yolları (maske)."""
    if n == 0:
        yield 0
        return
    while r:
        b = r & -r
        r ^= b
        for m in _draws(r, n - 1):
            yield b | m


def _exact(f, r, cur, memo):
    """Son oyun DP'sinin hamleleriyle kesin (ortalama, altın, gümüş)."""
    key = (f, r, cur)
    if key not in memo:
        m = solver._exact_best_move_mask(f, r, solver._GLOBAL_SCORE_MEMO, current_score=cur,
                                         util_memo=solver._GLOBAL_UTIL_MEMO)[0] if f else None
        memo[key] = _after(f, r, cur, m, memo) if m else (float(cur), float(cur >= 400), float(cur >= 300))
    return memo[key]


def _after(f, r, cur, move, memo):
    _, mm, s = move
    f ^= mm
    res = [_exact(f | d, r ^ d, cur + s, memo) for d in _draws(r, min(5 - f.bit_count(), r.bit_count()))]
    return tuple(sum(x) / len(res) for x in zip(*res))


def _sample(f, r, rng):
    """Hamleden sonraki saha f (eksik), deste r: kalan puan örnekleri."""
    bits = [1 << i for i in range(24) if r >> i & 1]
    out = []
    for _ in range(SAMPLES):
        rng.shuffle(bits)
        n = min(5 - f.bit_count(), len(bits))
        d = sum(bits[:n])
        out.append(solver._rollout_mask(f | d, r ^ d, bits, n))
    return out


def explain(field, seen, move):
    """Önerinin kısa, kural tabanlı gerekçesi: hangi üçlü hedefleniyor, kart neden gözden çıkarılıyor."""
    field, seen = set(field), set(seen)
    alive = [(t, s) for t, s in TRIPLES if not t & seen]
    if move[0] == "play":
        what, points = set(move[1]), solver.score(move[1])
        better = max(((s, names(t - field)) for t, s in alive if s > points and len(t & what) == 2), default=None)
        if better:
            return f"Şimdi +{points}; +{better[0]} için {better[1]} beklemek daha zayıf görünüyor"
        return f"+{points}: bu kartlarla daha yüksek üçlü kalmadı"
    card = move[1]
    keep = field - {card}
    mine = max((s for t, s in alive if card in t), default=0)
    reason = f"{names([card])} en az işe yarayan kart" if mine else f"{names([card])} ile yapılacak üçlü kalmadı"
    ready = max(((s, names(t)) for t, s in alive if t <= keep), default=None)
    if ready:
        return f"{reason}; {ready[1]} (+{ready[0]}) elde duruyor"
    near = max(((s, names(t & keep), names(t - keep)) for t, s in alive if len(t & keep) == 2 and card not in t), default=None)
    return f"{reason}; {near[1]} tutuluyor ({near[2]} gelirse +{near[0]})" if near else reason


def _pick(field, seen, score, rng, weights):
    """solver.best_move; weights=(altın, gümüş bonusu) verilirse onunla."""
    if weights is None:
        return solver.best_move(field, seen, current_score=score, rng=rng)
    f = solver._cards_to_mask(field)
    r = FULL ^ f ^ solver._cards_to_mask(seen)
    if not f:
        return None
    fast = getattr(solver, "fast_engine", None)
    engine = fast() if fast and r.bit_count() > solver.EXACT_K else None
    if engine:
        mm, s = engine.best_move_mask(f, r, solver.FAST_SIMS, score, *weights, (rng or random).getrandbits(64))
    else:
        m = solver._best_move_mask(f, r, sims=solver.LIVE_SIMS, rng=rng, current_score=score, exact_k=solver.EXACT_K,
                                   w_gold=weights[0], w_silver=weights[1])
        if m is None:
            return None
        _, mm, s = m
    cards = solver._mask_to_cards(mm)
    return ("play", cards) if s else ("discard", cards[0])


def advise(field, seen, score, weights=None, rng=None):
    """Hamle + beklentiler + gerekçe. weights=None: solver.best_move(field, seen, current_score=score) ile aynı hamle."""
    f = solver._cards_to_mask(field)
    r = FULL ^ f ^ solver._cards_to_mask(seen)
    runs = {}                       # sahada tutulan kartlar -> simülasyonların kalan puanları
    original = solver._rollout_mask

    def recording(f2, r2, deck, idx):
        t = original(f2, r2, deck, idx)
        runs.setdefault(f2 & f, []).append(t)
        return t

    solver._rollout_mask = recording
    try:
        move = _pick(field, seen, score, rng, weights)
    finally:
        solver._rollout_mask = original
    if move is None:
        return Advice(None, float(score), float(score >= 400), float(score >= 300))
    why = ""
    try:
        why = explain(field, seen, move)
        what = move[1] if move[0] == "play" else [move[1]]
        mm = solver._cards_to_mask(what)
        s = solver.score(what) if move[0] == "play" else 0
        if r.bit_count() <= solver.EXACT_K:
            return Advice(move, *_after(f, r, score, (s > 0, mm, s), {}), why, exact=True)
        fast = getattr(solver, "fast_engine", None)
        engine = fast() if fast else None
        if engine and hasattr(engine, "outcomes"):
            return Advice(move, *engine.outcomes(f ^ mm, r, score + s, FAST_SAMPLES, 1), why, samples=FAST_SAMPLES)
        rest = runs.get(f ^ mm) or _sample(f ^ mm, r, random.Random(0))
        return Advice(move, *_stats([score + s + t for t in rest]), why, samples=len(rest))
    except Exception:               # sayılar yalnızca bilgi; öneri her durumda gösterilsin
        return Advice(move, why=why)


# --- bitirebilirsin ---------------------------------------------------------------
NEVER = 0.0005          # simülasyonda bundan küçük şans "neredeyse imkânsız" sayılır
MIN_SAMPLES = 2000      # bundan az simülasyonla "imkânsız" denmez


def finish_hint(score, gold, silver, exact=False, samples=0):
    """Bir üst sandığa (300 ya da 400) ulaşma şansı kalmadıysa açıklaması, kaldıysa boş.
    score: oynanmış üçlülerin puanı. gold/silver: final puanın 400+/300+ olma olasılığı."""
    if score >= 400:
        return f"Altın garanti ({score}). Devam etmek sandığı değiştirmez."
    p = gold if score >= 300 else silver
    if p is None or p >= NEVER or not (exact or samples >= MIN_SAMPLES):
        return ""
    never = "artık mümkün değil" if exact else "neredeyse imkânsız"
    if score >= 300:
        return f"Gümüş garanti ({score}), 400 {never}. Devam etmek sandığı değiştirmez."
    return f"Gümüşe ulaşılamaz: 300 {never}. Bitirebilirsin."


# --- istenen kartlar ---------------------------------------------------------------
@dataclass
class Wish:
    card: tuple
    triple: tuple           # bu kartla tamamlanan en yüksek üçlü (yoksa boş)
    points: int
    gold: float             # kart gelirse şanslar
    silver: float


@dataclass
class Wishes:
    cards: list             # en çok fayda sağlayan en fazla 3 Wish
    useful: float           # gelecek draws kartın, elde hazır olandan iyi bir üçlü tamamlama olasılığı
    draws: int = 1


def _if_drawn(f, r, score, bit, n, memo, engine):
    """bit kartı gelirse (ortalama, altın, gümüş)"""
    f, r = f | bit, r ^ bit
    if r.bit_count() < solver.EXACT_K:
        res = [_exact(f | d, r ^ d, score, memo) for d in _draws(r, min(5 - f.bit_count(), r.bit_count()))]
        return tuple(sum(x) / len(res) for x in zip(*res))
    return engine.outcomes(f, r, score, n, 1)


def wishes(field, seen, score, move, weights=None, top=3):
    """Önerilen hamleden sonra desteden gelmesi en çok işe yarayacak kartlar. Hızlı motor yoksa ve deste uzunsa None."""
    what = list(move[1]) if move[0] == "play" else [move[1]]
    keep = [c for c in field if c not in what]
    f, r = solver._cards_to_mask(keep), FULL ^ solver._cards_to_mask(field) ^ solver._cards_to_mask(seen)
    if not r:
        return None
    score += solver.score(what) if move[0] == "play" else 0
    fast = getattr(solver, "fast_engine", None)
    engine = fast() if fast else None
    if r.bit_count() > solver.EXACT_K and not (engine and hasattr(engine, "outcomes")):
        return None
    wg, ws = weights or (solver.W_GOLD, solver.W_SILVER)
    memo = {}

    def value(x):
        return x[0] + wg * x[1] + ws * x[2]

    deck = [i for i in range(24) if r >> i & 1]
    res = {i: _if_drawn(f, r, score, 1 << i, 200, memo, engine) for i in deck}
    average = sum(map(value, res.values())) / len(res)
    best = sorted(deck, key=lambda i: -value(res[i]))
    if r.bit_count() > solver.EXACT_K:          # ilk eleme kaba; öne çıkanlar daha çok simülasyonla
        fine = {i: _if_drawn(f, r, score, 1 << i, 2000, memo, engine) for i in best[:top + 1]}
        best = sorted(fine, key=lambda i: -value(fine[i]))
        res.update(fine)
    ready = max((s for t, s in TRIPLES if t <= set(keep)), default=0)
    made = {}
    for i in deck:
        card = solver._IDX_TO_CARD[i]
        made[i] = max(((s, tuple(sorted(t))) for t, s in TRIPLES if card in t and t - {card} <= set(keep)), default=(0, ()))
    out = [Wish(solver._IDX_TO_CARD[i], made[i][1], made[i][0], res[i][1], res[i][2])
           for i in best[:top] if value(res[i]) > average]
    draws = min(5 - len(keep), len(deck))
    better = [solver._cards_to_mask(t) for t, s in TRIPLES if s > ready]
    sets = list(_draws(r, draws))
    return Wishes(out, sum(any(m & (f | d) == m for m in better) for d in sets) / len(sets), draws)
