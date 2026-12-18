"""Metin2 Okey kart oyunu çözücüsü (saf mantık, ekran/tıklama yok, sıfır dış bağımlılık).

Kart = (sayı, renk), sayı 1-8, renk 'B','R','Y'.
best_move(field, seen, sims=None, rng=None, current_score=None, exact_k=EXACT_K)
    -> ("play", [k1, k2, k3]) | ("discard", k) | None
  field        : sahadaki kartlar (en fazla 5)
  seen         : şimdiye kadar oynanan/atılan kartlar (sahadakiler hariç)
  sims         : Monte Carlo toplam simülasyon bütçesi (yarışmalı CRN). Verilmezse numba kuruluysa
                 hızlı motorla FAST_SIMS, değilse LIVE_SIMS; verilirse her zaman saf Python kullanılır.
  current_score: (opsiyonel) mevcut puan; verilirse hem Monte Carlo hem oyunsonu DP 400+ altın /
                 300+ gümüş sandık eşiklerine göre risk-duyarlı karar verir.
  exact_k      : destede <= exact_k kart kaldığında %100 kesin Expectimax DP kullanılır.

Mimari:
  1. 24-bit bitmask motoru (170 geçerli üçlü önceden hesaplanır).
  2. Plan bazlı + CEM ile optimize edilmiş birleşik afterstate rollout politikası
     (tek başına arama olmadan 1000 oyunda ~300.1 ort., ~0.1 ms/hamle):
     - O(1) renk-bölünme planı (`BEST_COLOR_PLAN[mask8]` — Adım 4) + canlı üçlü setler,
     - mod-3 kart ekonomisi, tekilleştirilmiş 1-kart "out" beklentisi,
     - ölü kart & ölü 1/2 cezası (Adım 6), yüksek kart koruma ve aşama ölçekleme.
  3. 2 aşamalı Ortak Rastgele Sayılar (CRN) + eşli standart hata budamalı (racing)
     Monte Carlo araması.
  4. Oyunsonu (destede <= exact_k kart) için %100 kesin Expectimax DP + turlar arası
     önbellekleme (rem=6 bir kez çözülünce rem=5..0 <0.1 ms).
"""
import itertools
import math
import random
import time

# --- AYARLAR ----------------------------------------------------------------------
FAST_SIMS = 6400    # hamle başına Monte Carlo bütçesi, hızlı motorla (solver_fast.py, numba)
LIVE_SIMS = 400     # aynısı, numba yoksa saf Python ile
EXACT_K = 7         # destede <= EXACT_K kart kalınca kesin Expectimax DP
W_GOLD = 1200.0     # toplam >= 400 biten simülasyona eklenen ek bonus (W_SILVER'ın üstüne)
W_SILVER = 120.0    # toplam >= 300 biten simülasyona eklenen bonus
# Bonuslar yalnızca current_score verildiğinde uygulanır; verilmezse ortalama puan maksimize edilir.
# ----------------------------------------------------------------------------------

COLORS = ("B", "R", "Y")
DECK = [(n, c) for n in range(1, 9) for c in COLORS]
FIELD_SIZE = 5

_CARD_TO_IDX = {c: i for i, c in enumerate(DECK)}
_IDX_TO_CARD = list(DECK)
_IDX_RANK = [i // 3 + 1 for i in range(24)]
_NUM_MASK = [0] + [7 << (3 * (n - 1)) for n in range(1, 9)]
_MIXED_WINDOWS = tuple(
    (_NUM_MASK[s], _NUM_MASK[s + 1], _NUM_MASK[s + 2], s * 10)
    for s in range(1, 7)
)

# 170 geçerli üçlüyü ve yardımcı tabloları önceden hesapla
_TRIPLE_SCORE = {}
_TRIPLE_KIND = {}   # 1=aynı sayı, 2=aynı renk ardışık, 3=karışık ardışık
_ALL_SUITED = []
_ALL_SETS = []
_CARD_PREM = [[] for _ in range(24)]  # (other_mask, score, is_suited)

for _a in range(24):
    _na, _ca = _a // 3 + 1, _a % 3
    for _b in range(_a + 1, 24):
        _nb, _cb = _b // 3 + 1, _b % 3
        for _c in range(_b + 1, 24):
            _nc, _cc = _c // 3 + 1, _c % 3
            _m = (1 << _a) | (1 << _b) | (1 << _c)
            if _na == _nb == _nc:
                _s = 10 + _na * 10
                _TRIPLE_SCORE[_m] = _s
                _TRIPLE_KIND[_m] = 1
                _ALL_SETS.append((_m, _s))
                _CARD_PREM[_a].append(((1 << _b) | (1 << _c), _s, False))
                _CARD_PREM[_b].append(((1 << _a) | (1 << _c), _s, False))
                _CARD_PREM[_c].append(((1 << _a) | (1 << _b), _s, False))
            elif _nb == _na + 1 and _nc == _nb + 1:
                if _ca == _cb == _cc:
                    _s = 40 + _na * 10
                    _TRIPLE_SCORE[_m] = _s
                    _TRIPLE_KIND[_m] = 2
                    _ALL_SUITED.append((_m, _s))
                    _CARD_PREM[_a].append(((1 << _b) | (1 << _c), _s, True))
                    _CARD_PREM[_b].append(((1 << _a) | (1 << _c), _s, True))
                    _CARD_PREM[_c].append(((1 << _a) | (1 << _b), _s, True))
                else:
                    _TRIPLE_SCORE[_m] = _na * 10
                    _TRIPLE_KIND[_m] = 3

_CARD_PREM = tuple(tuple(x) for x in _CARD_PREM)

_PAIR_COMPS = {}
for _m, _s in _ALL_SUITED:
    _b0 = _m & -_m
    _t1 = _m ^ _b0
    _b1 = _t1 & -_t1
    _b2 = _t1 ^ _b1
    _PAIR_COMPS.setdefault(_b0 | _b1, []).append((_b2, _s, True))
    _PAIR_COMPS.setdefault(_b0 | _b2, []).append((_b1, _s, True))
    _PAIR_COMPS.setdefault(_b1 | _b2, []).append((_b0, _s, True))
for _m, _s in _ALL_SETS:
    _b0 = _m & -_m
    _t1 = _m ^ _b0
    _b1 = _t1 & -_t1
    _b2 = _t1 ^ _b1
    _PAIR_COMPS.setdefault(_b0 | _b1, []).append((_b2, _s, False))
    _PAIR_COMPS.setdefault(_b0 | _b2, []).append((_b1, _s, False))
    _PAIR_COMPS.setdefault(_b1 | _b2, []).append((_b0, _s, False))
_PAIR_COMPS = {k: tuple(v) for k, v in _PAIR_COMPS.items()}

# Adım 4: O(1) Küresel Plan-Bölünme Tabloları (her renk için en yüksek ayrık dizi puanı + canlı setler)
_HALF_LO_COL = [[0] * 4096 for _ in range(3)]
_HALF_HI_COL = [[0] * 4096 for _ in range(3)]
_HALF_LO_SETS = [0] * 4096
_HALF_HI_SETS = [0] * 4096
for _m in range(4096):
    _sl = _sh = 0
    for _r4 in range(4):
        if (_m & (7 << (3 * _r4))) == (7 << (3 * _r4)):
            _sl += 20 + 10 * _r4
            _sh += 60 + 10 * _r4
    _HALF_LO_SETS[_m] = _sl
    _HALF_HI_SETS[_m] = _sh
    for _c in range(3):
        _v_lo = _v_hi = 0
        for _r4 in range(4):
            if _m & (1 << (_r4 * 3 + _c)):
                _v_lo |= 1 << _r4
                _v_hi |= 1 << (_r4 + 4)
        _HALF_LO_COL[_c][_m] = _v_lo
        _HALF_HI_COL[_c][_m] = _v_hi

_STRAIGHTS8 = ((7, 50), (14, 60), (28, 70), (56, 80), (112, 90), (224, 100))
_BEST_COLOR_PLAN = [0] * 256
for _m8 in range(256):
    _best = 0
    for _m1, _s1 in _STRAIGHTS8:
        if (_m8 & _m1) == _m1:
            if _s1 > _best:
                _best = _s1
            _rem8 = _m8 ^ _m1
            for _m2, _s2 in _STRAIGHTS8:
                if (_rem8 & _m2) == _m2 and _s1 + _s2 > _best:
                    _best = _s1 + _s2
    _BEST_COLOR_PLAN[_m8] = _best

_BEST_COLOR_PLAN = tuple(_BEST_COLOR_PLAN)
_HL0, _HL1, _HL2 = tuple(_HALF_LO_COL[0]), tuple(_HALF_LO_COL[1]), tuple(_HALF_LO_COL[2])
_HH0, _HH1, _HH2 = tuple(_HALF_HI_COL[0]), tuple(_HALF_HI_COL[1]), tuple(_HALF_HI_COL[2])
_HLS, _HHS = tuple(_HALF_LO_SETS), tuple(_HALF_HI_SETS)

# Adım 6 Hipotez 1: 1 ve 2 kartlarının aynı renk ardışık gereksinimleri
_LOW_12_MASK = _NUM_MASK[1] | _NUM_MASK[2]
_LOW_12_SUITED_REQS = {}
for _c in range(3):
    _b1, _b2, _b3, _b4 = 1 << _c, 1 << (3 + _c), 1 << (6 + _c), 1 << (9 + _c)
    _LOW_12_SUITED_REQS[_b1] = (_b2 | _b3,)
    _LOW_12_SUITED_REQS[_b2] = (_b1 | _b3, _b3 | _b4)

# CEM (Cross-Entropy Method) ile 2000 eğitim oyununda optimize edilmiş plan-bazlı rollout ağırlıkları
_ROLLOUT_PARAMS = (
    22.3836, 2.417, 0.36, 14.6804, -12.6757, -2.5101, 2.6026, 8.8252,
    0.0932, -0.0351, 0.4623, -0.2068, 0.0044, 0.0362, 0.3518, 0.3838,
    0.0807, 0.0682, 0.0461, -11.8047, 2.024, 1.1088, 1.8306,
    0.3066, -0.1256, -0.0213, -1.6799, 0.8536,
)

# Turlar arası oyunsonu DP önbelleği (canlı oyunda rem=6 -> 5..0 anlık olur)
_MAX_CACHE_SIZE = 120_000
_GLOBAL_SCORE_MEMO = {}
_GLOBAL_UTIL_MEMO = {}


def score(cards):
    """3 kartlık kombinasyonun puanı; geçersizse 0."""
    if len(cards) != 3:
        return 0
    m = 0
    for c in cards:
        idx = _CARD_TO_IDX.get(c)
        if idx is None:
            return 0
        m |= 1 << idx
    return _TRIPLE_SCORE.get(m, 0)


def combos(field):
    """Sahadaki tüm geçerli 3'lü kombinasyonları puana göre azalan sırada döndürür."""
    out = []
    for t in itertools.combinations(field, 3):
        s = score(t)
        if s:
            out.append((s, list(t)))
    out.sort(key=lambda x: -x[0])
    return out


def candidate_moves(field):
    moves = [("play", t) for _, t in combos(field)]
    moves += [("discard", k) for k in field]
    return moves


def apply(field, deck, move):
    field = list(field)
    gained = 0
    if move[0] == "play":
        for k in move[1]:
            field.remove(k)
        gained = score(move[1])
    else:
        field.remove(move[1])
    while len(field) < FIELD_SIZE and deck:
        field.append(deck.pop())
    return field, gained


def _cards_to_mask(cards):
    m = 0
    c2i = _CARD_TO_IDX
    for c in cards:
        m |= 1 << c2i[c]
    return m


def _mask_to_cards(mask):
    out = []
    i2c = _IDX_TO_CARD
    while mask:
        lsb = mask & -mask
        out.append(i2c[lsb.bit_length() - 1])
        mask ^= lsb
    return out


def _best_single_combo_score(field_mask, ts=_TRIPLE_SCORE):
    bits = []
    tmp = field_mask
    while tmp:
        lsb = tmp & -tmp
        bits.append(lsb)
        tmp ^= lsb
    nb = len(bits)
    if nb < 3:
        return 0
    best = 0
    for i in range(nb - 2):
        bi = bits[i]
        for j in range(i + 1, nb - 1):
            bij = bi | bits[j]
            for k in range(j + 1, nb):
                s = ts.get(bij | bits[k])
                if s and s > best:
                    best = s
    return best


def _compile_rollout_policy(p=_ROLLOUT_PARAMS):
    """Plan-bazlı afterstate rollout politikasını hızlı closure olarak derler."""
    (p0, p1, p2, p3, p4, p5, p6, p7,
     p8, p9, p10, p11, p12, p13, p14, p15, p16,
     p17, p18, p19, p20, p21, p22,
     p23, p24, p25, p26, p27) = p

    f1_tab = tuple(nr / (nr + abs(p6) + 0.5) for nr in range(25))
    f2_tab = tuple((nr * nr) / (nr * nr + (abs(p7) + 1.0) * 15.0) for nr in range(25))
    play_base_tab = tuple(
        p0 + p1 * nr + p2 * (nr * nr) * 0.05 + (p22 * (5 - nr) if nr <= 4 else 0.0)
        for nr in range(25)
    )
    out_scale_tab = tuple(p14 * 10.0 / max(1, nr) for nr in range(25))
    econ_tab = tuple(
        p3 * (t // 3) + (p4 if t % 3 == 0 else (p5 if t % 3 == 1 else 0.0))
        for t in range(25)
    )
    plan_w_tab = tuple(p23 + p25 * (nr / 19.0) for nr in range(25))

    ts = _TRIPLE_SCORE
    tk = _TRIPLE_KIND
    pc = _PAIR_COMPS
    mw = _MIXED_WINDOWS
    cp = _CARD_PREM
    rk = _IDX_RANK
    bcp = _BEST_COLOR_PLAN
    hl0, hl1, hl2 = _HL0, _HL1, _HL2
    hh0, hh1, hh2 = _HH0, _HH1, _HH2
    hls, hhs = _HLS, _HHS
    l12_mask = _LOW_12_MASK
    l12_reqs = _LOW_12_SUITED_REQS

    def score_after(keep_f, r, nr, is_play, imm_s, tot_before):
        if is_play:
            val = imm_s + play_base_tab[nr] + econ_tab[tot_before - 3]
        else:
            val = econ_tab[tot_before - 1]
        if not keep_f:
            return val

        avail = keep_f | r
        # 0. O(1) Küresel Renk-Bölünme Planı + Canlı Aynı Sayı Setleri (Adım 4)
        alo = avail & 4095
        ahi = avail >> 12
        plan_col = (
            bcp[hl0[alo] | hh0[ahi]]
            + bcp[hl1[alo] | hh1[ahi]]
            + bcp[hl2[alo] | hh2[ahi]]
        )
        plan_sets = hls[alo] + hhs[ahi]
        val += plan_w_tab[nr] * plan_col + p24 * plan_sets

        bits = []
        tmp = keep_f
        while tmp:
            lsb = tmp & -tmp
            bits.append(lsb)
            tmp ^= lsb
        nk = len(bits)

        f1 = f1_tab[nr]
        f2 = f2_tab[nr]

        # 1. Elde tutulan kartlar içindeki hazır kombinasyonlar (atma durumunda nk >= 3)
        if nk >= 3:
            bsu = bse = bmx = 0
            if nk == 4:
                b0, b1, b2, b3 = bits
                for m3 in (b0 | b1 | b2, b0 | b1 | b3, b0 | b2 | b3, b1 | b2 | b3):
                    s = ts.get(m3)
                    if s:
                        kd = tk[m3]
                        if kd == 2:
                            if s > bsu:
                                bsu = s
                        elif kd == 1:
                            if s > bse:
                                bse = s
                        elif s > bmx:
                            bmx = s
            else:
                s = ts.get(keep_f)
                if s:
                    kd = tk[keep_f]
                    if kd == 2:
                        bsu = s
                    elif kd == 1:
                        bse = s
                    else:
                        bmx = s
            if bsu or bse or bmx:
                val += p8 * bsu + p9 * bse + p10 * bmx

        # 2. Tek kart eksiği destede olan aynı renk ardışık ve aynı sayı ikilileri
        outs = None
        sum_su = 0
        sum_se = 0
        best_p = 0
        paired_mask = 0
        high_suited_pairs = 0
        for i in range(nk - 1):
            bi = bits[i]
            for j in range(i + 1, nk):
                pm = bi | bits[j]
                comps = pc.get(pm)
                if comps:
                    for third, sc, is_su in comps:
                        if r & third:
                            paired_mask |= pm
                            if is_su:
                                sum_su += sc
                                if sc >= 70:
                                    high_suited_pairs += 1
                            else:
                                sum_se += sc
                            if sc > best_p:
                                best_p = sc
                            if outs is None:
                                outs = {third: sc}
                            else:
                                prev = outs.get(third, 0)
                                if sc > prev:
                                    outs[third] = sc

        if outs is not None:
            out_sum = sum(outs.values())
            val += f1 * (
                p11 * best_p + p12 * sum_su + p13 * sum_se
                + out_sum * out_scale_tab[nr] + p27 * high_suited_pairs
            )

        # 3. Tek sayı eksiği destede olan karışık ardışıklar (çift sayım yok)
        best_mx1 = 0.0
        sum_mx1 = 0.0
        for m1, m2, m3, sc in mw:
            h1 = 1 if (keep_f & m1) else 0
            h2 = 1 if (keep_f & m2) else 0
            h3 = 1 if (keep_f & m3) else 0
            if h1 + h2 + h3 == 2:
                miss_m = m1 if not h1 else (m2 if not h2 else m3)
                mc = (r & miss_m).bit_count()
                if mc:
                    v = sc * (0.6 + 0.2 * mc)
                    sum_mx1 += v
                    if v > best_mx1:
                        best_mx1 = v
        if sum_mx1:
            val += f1 * (p15 * best_mx1 + p16 * sum_mx1)

        # 4. Kart başına 2-eksik potansiyel, ölü kart & ölü 1/2 cezası ve sayı değeri
        sum_2_su = 0
        sum_2_se = 0
        dead_prem = 0
        dead_12 = 0
        rank_sum = 0
        unpaired = 0
        for b in bits:
            idx = b.bit_length() - 1
            rank_sum += rk[idx]
            if not (paired_mask & b):
                unpaired += 1
            if b & l12_mask:
                reqs = l12_reqs[b]
                if not any((avail & rq) == rq for rq in reqs):
                    dead_12 += 1
            bsu = 0
            bse = 0
            for om, sc, is_su in cp[idx]:
                if (avail & om) == om:
                    if is_su:
                        if sc > bsu:
                            bsu = sc
                    else:
                        if sc > bse:
                            bse = sc
            if bsu == 0 and bse == 0:
                dead_prem += 1
            sum_2_su += bsu
            sum_2_se += bse

        val += f2 * (p17 * sum_2_su + p18 * sum_2_se + p20 * rank_sum)
        val += p19 * dead_prem + p21 * unpaired + p26 * dead_12
        return val

    def fast_move(f, r, nr):
        bits = []
        tmp = f
        while tmp:
            lsb = tmp & -tmp
            bits.append(lsb)
            tmp ^= lsb
        nf = len(bits)
        if nf == 0:
            return None
        if nr == 0:
            best_s = 0
            best_m = 0
            if nf >= 3:
                for i in range(nf - 2):
                    bi = bits[i]
                    for j in range(i + 1, nf - 1):
                        bij = bi | bits[j]
                        for k in range(j + 1, nf):
                            m3 = bij | bits[k]
                            s = ts.get(m3)
                            if s and s > best_s:
                                best_s, best_m = s, m3
            return (True, best_m, best_s) if best_s else None

        tot = nf + nr
        best_q = -1e18
        best_m = None
        if nf >= 3:
            for i in range(nf - 2):
                bi = bits[i]
                for j in range(i + 1, nf - 1):
                    bij = bi | bits[j]
                    for k in range(j + 1, nf):
                        m3 = bij | bits[k]
                        s = ts.get(m3)
                        if s:
                            q = score_after(f ^ m3, r, nr, True, s, tot)
                            if q > best_q:
                                best_q = q
                                best_m = (True, m3, s)
        for b in bits:
            q = score_after(f ^ b, r, nr, False, 0, tot)
            if q > best_q:
                best_q = q
                best_m = (False, b, 0)
        return best_m

    return fast_move


_FAST_ROLLOUT_MOVE = _compile_rollout_policy()


def _rollout_mask(f, r, deck_bits, idx, fm=_FAST_ROLLOUT_MOVE):
    n_deck = len(deck_bits)
    tot = 0
    while f:
        nr = n_deck - idx
        m = fm(f, r, nr)
        if m is None:
            break
        is_play, mm, s = m
        if is_play:
            tot += s
            f ^= mm
            need = FIELD_SIZE - f.bit_count()
            while need > 0 and idx < n_deck:
                b = deck_bits[idx]
                f |= b
                r ^= b
                idx += 1
                need -= 1
        else:
            f ^= mm
            if idx < n_deck:
                b = deck_bits[idx]
                f |= b
                r ^= b
                idx += 1
    return tot


def _exact_score_expectimax(f, r, memo):
    key = (f << 24) | r
    v = memo.get(key)
    if v is not None:
        return v
    if r == 0:
        v = float(_best_single_combo_score(f))
        memo[key] = v
        return v

    rbits = []
    tmp = r
    while tmp:
        lsb = tmp & -tmp
        rbits.append(lsb)
        tmp ^= lsb
    nr = len(rbits)

    fbits = []
    tmp = f
    while tmp:
        lsb = tmp & -tmp
        fbits.append(lsb)
        tmp ^= lsb
    nf = len(fbits)

    best = 0.0
    ts = _TRIPLE_SCORE
    if nf >= 3:
        need = 8 - nf
        for i in range(nf - 2):
            bi = fbits[i]
            for j in range(i + 1, nf - 1):
                bij = bi | fbits[j]
                for k in range(j + 1, nf):
                    m3 = bij | fbits[k]
                    s = ts.get(m3)
                    if s:
                        base_f = f ^ m3
                        if nr <= need:
                            val = s + _exact_score_expectimax(base_f | r, 0, memo)
                        elif need == 3:
                            tot = 0.0
                            cnt = 0
                            for a in range(nr - 2):
                                ra = rbits[a]
                                for b in range(a + 1, nr - 1):
                                    rab = ra | rbits[b]
                                    for c in range(b + 1, nr):
                                        draw = rab | rbits[c]
                                        tot += _exact_score_expectimax(base_f | draw, r ^ draw, memo)
                                        cnt += 1
                            val = s + tot / cnt
                        elif need == 2:
                            tot = 0.0
                            cnt = 0
                            for a in range(nr - 1):
                                ra = rbits[a]
                                for b in range(a + 1, nr):
                                    draw = ra | rbits[b]
                                    tot += _exact_score_expectimax(base_f | draw, r ^ draw, memo)
                                    cnt += 1
                            val = s + tot / cnt
                        else:
                            tot = 0.0
                            for ra in rbits:
                                tot += _exact_score_expectimax(base_f | ra, r ^ ra, memo)
                            val = s + tot / nr
                        if val > best:
                            best = val

    inv_nr = 1.0 / nr
    for fb in fbits:
        base_f = f ^ fb
        tot = 0.0
        for ra in rbits:
            tot += _exact_score_expectimax(base_f | ra, r ^ ra, memo)
        val = tot * inv_nr
        if val > best:
            best = val

    memo[key] = best
    return best


def _chest_utility(total_score, w_gold=10000.0, w_silver=1000.0):
    u = float(total_score)
    if total_score >= 400:
        u += w_gold + w_silver
    elif total_score >= 300:
        u += w_silver
    return u


def _exact_utility_expectimax(f, r, cur_score, util_memo, score_memo,
                              w_gold=10000.0, w_silver=1000.0):
    """400+ altın / 300+ gümüş sandık eşiklerine göre kesin oyunsonu Expectimax DP."""
    if cur_score >= 400:
        return w_gold + w_silver + cur_score + _exact_score_expectimax(f, r, score_memo)
    ub = ((f.bit_count() + r.bit_count()) // 3) * 100
    if cur_score + ub < 300:
        return cur_score + _exact_score_expectimax(f, r, score_memo)
    if cur_score >= 300 and cur_score + ub < 400:
        return w_silver + cur_score + _exact_score_expectimax(f, r, score_memo)
    if r == 0:
        return _chest_utility(cur_score + _best_single_combo_score(f), w_gold, w_silver)

    key = (cur_score << 48) | (f << 24) | r
    v = util_memo.get(key)
    if v is not None:
        return v

    rbits = []
    tmp = r
    while tmp:
        lsb = tmp & -tmp
        rbits.append(lsb)
        tmp ^= lsb
    nr = len(rbits)

    fbits = []
    tmp = f
    while tmp:
        lsb = tmp & -tmp
        fbits.append(lsb)
        tmp ^= lsb
    nf = len(fbits)

    best = -1.0
    ts = _TRIPLE_SCORE
    if nf >= 3:
        need = 8 - nf
        for i in range(nf - 2):
            bi = fbits[i]
            for j in range(i + 1, nf - 1):
                bij = bi | fbits[j]
                for k in range(j + 1, nf):
                    m3 = bij | fbits[k]
                    s = ts.get(m3)
                    if s:
                        ns = cur_score + s
                        base_f = f ^ m3
                        if nr <= need:
                            val = _chest_utility(ns + _best_single_combo_score(base_f | r), w_gold, w_silver)
                        elif need == 3:
                            tot = 0.0
                            cnt = 0
                            for a in range(nr - 2):
                                ra = rbits[a]
                                for b in range(a + 1, nr - 1):
                                    rab = ra | rbits[b]
                                    for c in range(b + 1, nr):
                                        draw = rab | rbits[c]
                                        tot += _exact_utility_expectimax(
                                            base_f | draw, r ^ draw, ns,
                                            util_memo, score_memo, w_gold, w_silver
                                        )
                                        cnt += 1
                            val = tot / cnt
                        elif need == 2:
                            tot = 0.0
                            cnt = 0
                            for a in range(nr - 1):
                                ra = rbits[a]
                                for b in range(a + 1, nr):
                                    draw = ra | rbits[b]
                                    tot += _exact_utility_expectimax(
                                        base_f | draw, r ^ draw, ns,
                                        util_memo, score_memo, w_gold, w_silver
                                    )
                                    cnt += 1
                            val = tot / cnt
                        else:
                            tot = 0.0
                            for ra in rbits:
                                tot += _exact_utility_expectimax(
                                    base_f | ra, r ^ ra, ns,
                                    util_memo, score_memo, w_gold, w_silver
                                )
                            val = tot / nr
                        if val > best:
                            best = val

    inv_nr = 1.0 / nr
    for fb in fbits:
        base_f = f ^ fb
        tot = 0.0
        for ra in rbits:
            tot += _exact_utility_expectimax(
                base_f | ra, r ^ ra, cur_score,
                util_memo, score_memo, w_gold, w_silver
            )
        val = tot * inv_nr
        if val > best:
            best = val

    util_memo[key] = best
    return best


def _exact_best_move_mask(f, r, score_memo, current_score=None, util_memo=None):
    """Destede <= exact_k kart varken %100 kesin en iyi hamleyi döndürür."""
    if r == 0:
        fbits = []
        tmp = f
        while tmp:
            lsb = tmp & -tmp
            fbits.append(lsb)
            tmp ^= lsb
        nf = len(fbits)
        best_s = 0
        best_m = 0
        for i in range(nf - 2):
            bi = fbits[i]
            for j in range(i + 1, nf - 1):
                bij = bi | fbits[j]
                for k in range(j + 1, nf):
                    m3 = bij | fbits[k]
                    s = _TRIPLE_SCORE.get(m3)
                    if s and s > best_s:
                        best_s, best_m = s, m3
        return ((True, best_m, best_s), float(best_s)) if best_s else (None, 0.0)

    rbits = []
    tmp = r
    while tmp:
        lsb = tmp & -tmp
        rbits.append(lsb)
        tmp ^= lsb
    nr = len(rbits)

    fbits = []
    tmp = f
    while tmp:
        lsb = tmp & -tmp
        fbits.append(lsb)
        tmp ^= lsb
    nf = len(fbits)

    use_util = current_score is not None
    best_val = -1.0
    best_move = None
    ts = _TRIPLE_SCORE

    if nf >= 3:
        need = 8 - nf
        for i in range(nf - 2):
            bi = fbits[i]
            for j in range(i + 1, nf - 1):
                bij = bi | fbits[j]
                for k in range(j + 1, nf):
                    m3 = bij | fbits[k]
                    s = ts.get(m3)
                    if s:
                        base_f = f ^ m3
                        if use_util:
                            ns = current_score + s
                            if nr <= need:
                                val = _chest_utility(ns + _best_single_combo_score(base_f | r))
                            elif need == 3:
                                tot = 0.0
                                cnt = 0
                                for a in range(nr - 2):
                                    ra = rbits[a]
                                    for b in range(a + 1, nr - 1):
                                        rab = ra | rbits[b]
                                        for c in range(b + 1, nr):
                                            draw = rab | rbits[c]
                                            tot += _exact_utility_expectimax(
                                                base_f | draw, r ^ draw, ns, util_memo, score_memo
                                            )
                                            cnt += 1
                                val = tot / cnt
                            elif need == 2:
                                tot = 0.0
                                cnt = 0
                                for a in range(nr - 1):
                                    ra = rbits[a]
                                    for b in range(a + 1, nr):
                                        draw = ra | rbits[b]
                                        tot += _exact_utility_expectimax(
                                            base_f | draw, r ^ draw, ns, util_memo, score_memo
                                        )
                                        cnt += 1
                                val = tot / cnt
                            else:
                                tot = sum(
                                    _exact_utility_expectimax(base_f | ra, r ^ ra, ns, util_memo, score_memo)
                                    for ra in rbits
                                )
                                val = tot / nr
                        else:
                            if nr <= need:
                                val = s + _exact_score_expectimax(base_f | r, 0, score_memo)
                            elif need == 3:
                                tot = 0.0
                                cnt = 0
                                for a in range(nr - 2):
                                    ra = rbits[a]
                                    for b in range(a + 1, nr - 1):
                                        rab = ra | rbits[b]
                                        for c in range(b + 1, nr):
                                            draw = rab | rbits[c]
                                            tot += _exact_score_expectimax(base_f | draw, r ^ draw, score_memo)
                                            cnt += 1
                                val = s + tot / cnt
                            elif need == 2:
                                tot = 0.0
                                cnt = 0
                                for a in range(nr - 1):
                                    ra = rbits[a]
                                    for b in range(a + 1, nr):
                                        draw = ra | rbits[b]
                                        tot += _exact_score_expectimax(base_f | draw, r ^ draw, score_memo)
                                        cnt += 1
                                val = s + tot / cnt
                            else:
                                tot = sum(
                                    _exact_score_expectimax(base_f | ra, r ^ ra, score_memo)
                                    for ra in rbits
                                )
                                val = s + tot / nr
                        if val > best_val:
                            best_val = val
                            best_move = (True, m3, s)

    inv_nr = 1.0 / nr
    for fb in fbits:
        base_f = f ^ fb
        if use_util:
            tot = sum(
                _exact_utility_expectimax(base_f | ra, r ^ ra, current_score, util_memo, score_memo)
                for ra in rbits
            )
            val = tot * inv_nr
        else:
            tot = sum(_exact_score_expectimax(base_f | ra, r ^ ra, score_memo) for ra in rbits)
            val = tot * inv_nr
        if val > best_val:
            best_val = val
            best_move = (False, fb, 0)

    return best_move, best_val


def _best_move_mask(f, r, sims=LIVE_SIMS, rng=None, current_score=None, exact_k=EXACT_K,
                    score_memo=None, util_memo=None, w_gold=W_GOLD, w_silver=W_SILVER):
    """Bitmask tabanlı çekirdek hamle seçici (b1: 300/400 eşik bonuslu racing Monte Carlo)."""
    if f == 0:
        return None
    nr = r.bit_count()
    if nr <= exact_k:
        if score_memo is None:
            if len(_GLOBAL_SCORE_MEMO) > _MAX_CACHE_SIZE:
                _GLOBAL_SCORE_MEMO.clear()
            score_memo = _GLOBAL_SCORE_MEMO
        if current_score is not None and util_memo is None:
            if len(_GLOBAL_UTIL_MEMO) > _MAX_CACHE_SIZE:
                _GLOBAL_UTIL_MEMO.clear()
            util_memo = _GLOBAL_UTIL_MEMO
        m, _ = _exact_best_move_mask(f, r, score_memo, current_score=current_score, util_memo=util_memo)
        return m

    if sims <= 0:
        return _FAST_ROLLOUT_MOVE(f, r, nr)

    fbits = []
    tmp = f
    while tmp:
        lsb = tmp & -tmp
        fbits.append(lsb)
        tmp ^= lsb
    nf = len(fbits)

    moves = []
    ts = _TRIPLE_SCORE
    if nf >= 3:
        for i in range(nf - 2):
            bi = fbits[i]
            for j in range(i + 1, nf - 1):
                bij = bi | fbits[j]
                for k in range(j + 1, nf):
                    m3 = bij | fbits[k]
                    s = ts.get(m3)
                    if s:
                        # Kesin baskınlık: 100 puanlık 6-7-8 aynı renk varsa ve kalan
                        # kartlar 6/7/8 veya aynı renk 4/5 değilse anında oynamak kesin optimaldir.
                        if s == 100:
                            col = ((m3 & -m3).bit_length() - 1) % 3
                            pivot_mask = (
                                _NUM_MASK[6] | _NUM_MASK[7] | _NUM_MASK[8]
                                | (1 << (12 + col)) | (1 << (9 + col))
                            )
                            if ((f ^ m3) & pivot_mask) == 0:
                                return (True, m3, 100)
                        moves.append((True, m3, s))
    for fb in fbits:
        moves.append((False, fb, 0))
    if len(moves) == 1:
        return moves[0]

    rbits = []
    tmp = r
    while tmp:
        lsb = tmp & -tmp
        rbits.append(lsb)
        tmp ^= lsb

    rng = rng or random.Random()
    # 2 aşamalı CRN yarışması: 1/3 bütçe tüm adaylara, 2/3 bütçe yakın yarışanlara
    stage1 = max(25, sims // 3)
    stage2 = max(0, sims - stage1)
    cur = current_score or 0
    if current_score is None:
        w_gold = w_silver = 0.0

    def eval_batch(cand_indices, n_sims, vals_acc):
        for _ in range(n_sims):
            rng.shuffle(rbits)
            for mi in cand_indices:
                is_play, mm, s = moves[mi]
                if is_play:
                    f2 = f ^ mm
                    r2 = r
                    need = 8 - nf
                    end = need if need < nr else nr
                    for idx in range(end):
                        b = rbits[idx]
                        f2 |= b
                        r2 ^= b
                    tot_s = s + _rollout_mask(f2, r2, rbits, end)
                else:
                    b = rbits[0]
                    tot_s = _rollout_mask((f ^ mm) | b, r ^ b, rbits, 1)
                tot_s += cur
                u = float(tot_s)
                if tot_s >= 400:
                    u += w_gold + w_silver
                elif tot_s >= 300:
                    u += w_silver
                vals_acc[mi].append(u)

    all_idx = list(range(len(moves)))
    vals = [[] for _ in range(len(moves))]
    eval_batch(all_idx, stage1, vals)

    means = [sum(v) / stage1 for v in vals]
    best_i = max(all_idx, key=lambda i: means[i])
    best_v = vals[best_i]

    contenders = [best_i]
    for i in all_idx:
        if i == best_i:
            continue
        diffs = [best_v[k] - vals[i][k] for k in range(stage1)]
        md = sum(diffs) / stage1
        var = sum((x - md) ** 2 for x in diffs) / max(1, stage1 - 1)
        se = math.sqrt(var / stage1)
        if md <= 2.3 * se + 1e-6:
            contenders.append(i)

    if len(contenders) > 1 and stage2 > 0:
        eval_batch(contenders, stage2, vals)
        best_i = max(contenders, key=lambda i: sum(vals[i]) / len(vals[i]))

    return moves[best_i]


_FAST_ENGINE = None     # None: henüz denenmedi, False: kullanılamıyor


def fast_engine():
    """solver_fast modülü ya da False (numba yok / yüklenemedi)."""
    global _FAST_ENGINE
    if _FAST_ENGINE is None:
        try:
            import solver_fast
            solver_fast.best_move_mask(31, ((1 << 24) - 1) ^ 31, 30, 0, W_GOLD, W_SILVER, 1)   # derle / önbellekten yükle
            _FAST_ENGINE = solver_fast
        except Exception:
            _FAST_ENGINE = False
    return _FAST_ENGINE


def best_move(field, seen=(), sims=None, rng=None, current_score=None, exact_k=EXACT_K):
    """Sahadaki kartlar ve görülen kartlara göre en iyi hamleyi döndürür.

    Dönüş:
      ("play", [k1, k2, k3]) | ("discard", k) | None
    """
    field = list(field)
    if not field:
        return None
    f_mask = _cards_to_mask(field)
    s_mask = _cards_to_mask(seen)
    rem_mask = ((1 << 24) - 1) ^ (f_mask | s_mask)
    if sims is None and rem_mask.bit_count() > exact_k and fast_engine():
        mm, s = fast_engine().best_move_mask(f_mask, rem_mask, FAST_SIMS, current_score, W_GOLD, W_SILVER,
                                             (rng or random).getrandbits(64))
        m = (s > 0, mm, s)
    else:
        m = _best_move_mask(
            f_mask, rem_mask, sims=LIVE_SIMS if sims is None else sims, rng=rng,
            current_score=current_score, exact_k=exact_k,
        )
    if m is None:
        return None
    is_play, mm, _ = m
    if is_play:
        return ("play", _mask_to_cards(mm))
    return ("discard", _IDX_TO_CARD[mm.bit_length() - 1])


def play_game(rng, sims=120, exact_k=5, use_gold_endgame=True):
    """Tek bir tam oyun simüle eder ve toplam puanı döndürür."""
    deck_idx = list(range(24))
    rng.shuffle(deck_idx)
    f = (1 << deck_idx[0]) | (1 << deck_idx[1]) | (1 << deck_idx[2]) | (1 << deck_idx[3]) | (1 << deck_idx[4])
    r = ((1 << 24) - 1) ^ f
    idx = FIELD_SIZE
    total = 0
    score_memo = {}
    util_memo = {}
    while f:
        cs = total if use_gold_endgame else None
        m = _best_move_mask(
            f, r, sims=sims, rng=rng, current_score=cs, exact_k=exact_k,
            score_memo=score_memo, util_memo=util_memo,
        )
        if m is None:
            break
        is_play, mm, s = m
        if is_play:
            total += s
            f ^= mm
            need = FIELD_SIZE - f.bit_count()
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
    return total


if __name__ == "__main__":
    import sys

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    sims = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    exact_k = int(sys.argv[3]) if len(sys.argv) > 3 else 5

    rng = random.Random(1)
    t0 = time.perf_counter()
    scores = [play_game(rng, sims=sims, exact_k=exact_k) for _ in range(n)]
    dt = time.perf_counter() - t0
    print(
        f"{n} oyun (sims={sims}, exact_k={exact_k}, {dt:.1f}s, {dt/n*1000:.0f}ms/oyun) | "
        f"ort: {sum(scores)/n:.1f} | "
        f"400+ (altın): {sum(s >= 400 for s in scores)/n:.1%} ({sum(s >= 400 for s in scores)}/{n}) | "
        f"300+ (gümüş+): {sum(s >= 300 for s in scores)/n:.1%}"
    )
