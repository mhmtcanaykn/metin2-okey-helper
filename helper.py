"""Metin2 Okey yardımcısı: ekranı okur, en iyi hamleyi gösterir. Oyuna hiçbir tıklama/tuş GÖNDERMEZ.

python helper.py                    : canlı (önce calibrate.py)
                                      F6 = kart tablosu, F7 = mod, F9 = yeni oyun/sıfırla, F10 = çıkış
python helper.py --sabit            : pencereyi arama, kalibrasyondaki sabit konumu kullan
python helper.py --cerceve-yok      : kartların çevresine çerçeve çizme
python helper.py --tablo-yok        : kalan kartlar tablosu kapalı başlasın
python helper.py --demo             : oyunsuz deneme, sahte oyunu pencerede oynatır
python helper.py --demo --headless  : aynısı, pencere yerine terminale yazar ([--seed N])
Her oyun oyun_kaydi.csv'ye yazılır (özet: python ozet_oyunlar.py).
"""
import itertools
import os
import queue
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import kayit
import oneri
import solver

POLL_MS = 150           # kart kaybolunca hemen tepki verilsin
FINISH_S = 5.0          # oyun sonu görünümü bu kadar sabit kalınca oyun kaydedilir
SCORE_S = 2.0           # oyundaki puan bu kadar süre farklı kalırsa esas alınır
NOTICE_S = 6.0          # "2 kart atıldı" uyarısının süresi
STABLE_READS = 4        # aynı okuma art arda bu kadar gelmeden işlenmez (animasyon/titreme süzgeci)
LOST_POLL_MS = 2000     # okey penceresi yokken okuma aralığı
PAUSE_S = 600.0         # pencere bu kadar süre yoksa "duraklatıldı"
TR = {"B": "M", "R": "K", "Y": "S"}
# Risk modu: (ad, Monte Carlo bonusları (altın, gümüş)); None = solver.py'deki ayar (1200/120). s6400 dp7 ölçümü:
#   Dengeli: altın %11,5 · 300+ %73,6 (20.000 oyun)   Güvenli 1200/400: altın -0,79±0,14 · 300+ +1,17±0,28 (9.000 oyun)
# Ayrı bir "altın modu" yok: 3000/120'nin altın kazancı kesin değil (+0,22±0,13), 300+ oranını 2,7 puan düşürüyor.
MODES = (("Dengeli", None), ("Güvenli", (1200.0, 400.0)))


def text(card):
    return f"{card[0]}{TR[card[1]]}"


percent = oneri.percent


def solve_job(field, seen, score, weights=None):
    """Ayrı süreçte çalışır; arayüz donmaz."""
    return oneri.advise(field, seen, score, weights)


def wish_job(*args):
    """İstenen kartlar; öneri gösterildikten sonra aynı süreçte hesaplanır."""
    return oneri.wishes(*args)


def played_combo(gone):
    """Sahadan sırayla kaybolan kartlar içinde oynanmış üçlü (yoksa None). Art arda kaybolanlar öncelikli."""
    windows = [tuple(gone[i:i + 3]) for i in range(len(gone) - 2)]
    for group in (windows, itertools.combinations(gone, 3)):
        best = max(group, key=solver.score, default=None)
        if best and solver.score(best):
            return best
    return None


def actions(gone, combo):
    """Kaybolan kartlar -> yapılan hamleler: [("play", üçlü) | ("discard", (kart,))]"""
    out = [("discard", (c,)) for c in gone if not combo or c not in combo]
    return out + [("play", combo)] if combo else out


def action_text(action):
    kind, cards = action
    names = " ".join(map(text, sorted(cards)))
    return f"OYNA {names} (+{solver.score(cards)})" if kind == "play" else f"AT {names}"


class GameState:
    """Saha okumalarından görülen kartları ve puanı çıkarır.

    Kaybolan kart hemen kesinleşmez (`pending`): masaya konup geri alınabilir. Desteden yeni kart
    gelince kesinleşir. Kaybolanlar geçerli üçlüyse oynanmış, değilse atılmış sayılır.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.base = None            # son dolumdaki saha
        self.field = frozenset()
        self.pending = []           # o zamandan beri kaybolanlar, sırayla
        self.seen = set()           # kesinleşmiş
        self.base_score = 0
        self.hints = [None, None]   # oynandığı bilinen üçlü adayları: önerilen, aynı anda kaybolan
        self.previous = None        # son kesinleşmeden önceki (base, seen, base_score)
        self.turns = []             # kesinleşen turlar: (saha, yapılan hamleler)
        self.drawn = []             # görülme sırasıyla kart grupları (ilk 5, sonra her dolum; grup içi slot sırası)

    @property
    def combo(self):
        """Kaybolanlar içinde oynanmış üçlü. Önce önerilen, sonra aynı anda kaybolan üçlüye bakılır."""
        for c in self.hints:
            if c and set(c) <= set(self.pending):
                return c
        return played_combo(self.pending)

    @property
    def pending_actions(self):
        return actions(self.pending, self.combo)

    @property
    def score(self):
        return self.base_score + (solver.score(self.combo) if self.combo else 0)

    @property
    def all_seen(self):
        return self.seen | set(self.pending)

    @property
    def expected_deck(self):
        return 24 - len(self.all_seen) - len(self.field)

    def is_new_game(self, cards, count=None, score=None):
        """Yeni oyun mu? Tek başına hiçbir okuma (özellikle sayaç) yetmez, en az iki kanıt aranır."""
        field = frozenset(cards)
        if self.base is None:
            return False
        if not field:
            return count == 24                                  # saha boş + deste dolu
        if field == self.field or field == self.base:
            return False
        if len(field) < 5:
            return False
        back = len(field & self.seen)                           # çıkmış kart geri gelmiş
        zero = score == 0 and self.score > 0                    # oyundaki puan sıfırlanmış
        all_new = not field & (self.field | set(self.pending))  # sahanın tamamı değişmiş
        if count == 19:
            return back > 0 or zero or all_new
        return count is None and (back >= 2 or back == 1 and zero) and not self._can_roll_back(field)

    def update(self, cards, count=None, score=None):
        """Yeni sahayı işler: 'new_game' | 'conflict' | 'ok'"""
        field = frozenset(cards)
        fresh = self.is_new_game(cards, count, score)
        if fresh:
            self.reset()
        if field & self.seen and not self._rollback(field):
            return "conflict"
        if self.base is None:
            if field:
                self.base = self.field = field
                self.drawn = [list(cards)]
            return "new_game" if fresh else "ok"
        gone = self.base - field
        now = sorted(gone - set(self.pending))
        if len(now) == 3 and solver.score(now):
            self.hints[1] = tuple(now)
        self.pending = [c for c in self.pending if c in gone] + now
        if field - self.base and not gone:      # dolum parça parça geldi (kaybolan yok): aynı tura ekle
            self.drawn[-1] += [c for c in cards if c not in self.base]
            self.base = field
        elif field - self.base:     # desteden kart geldi: kaybolanlar kesinleşti
            self.previous = (self.base, set(self.seen), self.base_score)
            self.turns.append((self.base, self.pending_actions))
            self.drawn.append([c for c in cards if c not in self.base])
            self.base_score = self.score
            self.seen |= gone
            self.base, self.pending, self.hints = field, [], [None, None]
        self.field = field
        return "new_game" if fresh else "ok"

    def _can_roll_back(self, field):
        return bool(self.previous) and not field & self.previous[1] and len(field & self.previous[0]) >= 3

    def _rollback(self, field):
        """Bir kart yanlış okunup adım erken kesinleştiyse ve eski saha yeniden görünüyorsa geri al."""
        if not self._can_roll_back(field):
            return False
        self.base, self.seen, self.base_score = self.previous
        self.pending, self.previous = [], None
        self.turns.pop(), self.drawn.pop()
        return True

    def find_missed(self, cards, count, frames):
        """Ekran oturmadan gelip oynanan kartlar. Sayaç, hesaptan k kart fazla çekildiğini gösteriyorsa ve hangi
        k kart olduğu kesinse (ara karelerde görülenler ya da çıkmamış son k kart) kümesi; yoksa boş."""
        known = self.all_seen | self.field | set(cards)
        unseen = set(solver.DECK) - known
        k = len(unseen) - count if count is not None else 0
        if self.base is None or not 1 <= k <= 3:
            return set()
        glimpsed = {}
        for f, n in frames:
            for c in set(f) & unseen:
                glimpsed[c] = glimpsed.get(c, 0) + n
        for group in (unseen, set(glimpsed), {c for c, n in glimpsed.items() if n >= 2}):
            if len(group) == k:
                return group
        return set()

    def replay_missed(self, cards, missed, frames):
        """Kaçan kartların göründüğü ara kareleri (hiç görülmediyse varsayılan bir ara sahayı) sırayla işler."""
        known = self.all_seen | self.field | set(cards) | missed
        left = set(missed)
        for f, _ in frames:
            if left & set(f) and set(f) <= known and not set(f) & self.seen:
                self.update(f)
                left -= set(f)
        if left:
            extra = [c for c in cards if c not in self.field] + sorted(left)
            if len(self.field) + len(extra) <= 5 and not set(extra) & self.seen:
                self.update(sorted(self.field) + extra)
                left = set()
        return missed - left


@dataclass
class View:
    text: str
    kind: str = "info"
    info: str = ""
    warning: str = ""
    cards: tuple = ()       # çerçevelenecek kartlar
    chance: str = ""
    why: str = ""
    extra: str = ""
    table: tuple | None = None      # (sahadaki kartlar, çıkan kartlar)
    gain: int = 0                   # oynanacak üçlünün puanı
    gold: float | None = None       # son bilinen 400+ ve 300+ şansı
    silver: float | None = None
    score: int = 0
    deck: int | None = None
    finish: str = ""                # "bitirebilirsin" açıklaması
    wishes: object = None           # oneri.Wishes


class Engine:
    """Okuma -> durum -> öneri. submit(field, seen, score, weights) bir Future döndürür (sonuç: oneri.Advice).

    Oyun bitince ya da yarıda kesilince save(özet) bir kez çağrılır; hatası öneriyi durdurmaz.
    """

    def __init__(self, submit, save=None, clock=time.monotonic, wish=None):
        self.submit, self.save, self.clock = submit, save, clock
        self.wish = wish            # istenen kartlar için submit benzeri işlev (isteğe bağlı)
        self.future = None
        self.save_error = ""
        self.mode = 0
        self.lost_at = None         # okey penceresinin kaybolduğu an
        self._reset()

    def new_game(self, reason="F9"):
        """Yarıdaki oyunu kaydedip sıfırlar."""
        self.close(reason)
        self._reset()

    def next_mode(self):
        """Risk modunu değiştirir; masaya kart konuyorsa yeni mod sonraki öneride geçerli olur."""
        self.mode = (self.mode + 1) % len(MODES)
        if not self._mid_play():
            self._forget_move()
            self.last, self.repeat = None, 0        # ekran oturunca yeniden hesapla

    @property
    def lost_s(self):
        return 0.0 if self.lost_at is None else self.clock() - self.lost_at

    @property
    def poll_ms(self):
        return LOST_POLL_MS if self.lost_s >= 3 else POLL_MS

    def _reset(self):
        self.state = GameState()
        self.last, self.repeat = None, 0
        self.ready = self.conflict = False
        self.count = None
        self.warning = ""
        self.notice, self.notice_until = "", 0.0
        self.frames = []            # son kabulden beri görülen ara kareler: [kartlar, okuma sayısı]
        self.count_ok = None        # hesapla tutmuş son sayaç değeri (sayaç yalnızca azalabilir)
        self._reset_score()
        self._reset_log()
        self._forget_move()

    # --- oyunun kendi puanı ---
    def _reset_score(self):
        self.game_score = None      # oturmuş son okuma
        self.score_read = [None, 0] # [değer, art arda okuma sayısı]
        self.mismatch = None        # (program, oyun, başlangıç anı)

    def _track_score(self, reading):
        """Puan kutusunu izler; programınkinden farkı SCORE_S sürerse oyundaki puanı esas alır."""
        value = getattr(reading, "score", None)
        self.score_read = [value, self.score_read[1] + 1 if value == self.score_read[0] else 1]
        if value is None or self.score_read[1] < STABLE_READS or not self.ready or self.conflict:
            return
        if value == 0 and (self.game_score or 0) > 0:
            return                  # oyun kapanırken sıfırlanmış olabilir; yeni oyun kararını is_new_game verir
        self.game_score = value
        st = self.state
        cards = frozenset(c for c in reading.slots if c)
        pair = (st.score, value)
        # Oyun bittiyse ya da tur ortasındaysa yalnızca yukarı düzelt: kutu geç güncellenmiş olabilir.
        steady = cards == st.field and not self._mid_play() and (value > st.score or (not st.pending and not self.final))
        if value == st.score or not steady or st.base is None:
            self.mismatch = None
        elif not self.mismatch or self.mismatch[:2] != pair:
            self.mismatch = (*pair, self.clock())
        elif self.clock() - self.mismatch[2] >= SCORE_S:
            self.mismatch = None
            st.base_score += value - st.score
            self.score_fixes.append(pair)
            self._notify(f"Puan düzeltildi: oyunda {value}, programda {pair[0]}")
            if self.final:
                self.final["puan"] = value
                self.final["puan_duzeltmeleri"] = list(self.score_fixes)
            else:
                self._forget_move()
                self.last, self.repeat = None, 0    # yeni puanla yeniden hesapla

    def _notify(self, message):
        self.notice, self.notice_until = message, self.clock() + NOTICE_S

    # --- oyun kaydı: buradaki hiçbir hata öneriyi durdurmamalı ---
    def _reset_log(self):
        self.advices = []           # (tur no, saha, deste, puan, Advice)
        self.modes = []             # bu oyunda kullanılan modlar
        self.missed = []            # ekran oturmadan oynandığı sonradan anlaşılan kartlar
        self.score_fixes = []       # (programın puanı, oyundaki puan)
        self.warned = [0, 0]        # sayaç uyarısı, diğer uyarılar
        self.can_finish = False     # son görünümde "bitirebilirsin" vardı
        self.chance = (None, None)  # son bilinen (altın, 300+) şansı
        self.final = None           # oyun bittiği andaki özet
        self.final_at = 0.0
        self.saved = False

    def close(self, reason):
        """Oyunu kaydeder (bir kez; hiç hamle yapılmadıysa kaydetmez)."""
        self._save(self.final or self._safe_summary(), reason)

    def _safe_summary(self):
        try:
            return self.summary()
        except Exception as e:
            self.save_error = f"Oyun kaydı hatası: {e!r}"
            return None

    def _save(self, game, reason):
        if self.saved or not self.save or not game or not game["hamle"]:
            return
        self.saved = True
        try:
            # Destede kart varken yeni oyun başladıysa (ya da "bitirebilirsin" derken çıkıldıysa) oyun erken bitirilmiştir.
            early = game["kalan_kart"] and (reason in ("yeni oyun", "bitti") or game["bitirilebilir"])
            self.save({**game, "bitis": "bitti" if game["tamamlandi"] else "erken" if early else reason})
            self.save_error = ""
        except Exception as e:
            self.save_error = f"Oyun kaydedilemedi: {e!r}"

    def summary(self):
        st = self.state
        turns = st.turns + ([(st.base, st.pending_actions)] if st.pending else [])

        def names(cards):
            return " ".join(map(text, cards))

        def tip(a):
            if a.move is None:
                return "BITIR"
            return action_text(a.move if a.move[0] == "play" else ("discard", (a.move[1],)))

        log = []
        for i, (field, acts) in enumerate(turns):
            tips = [dict(saha=names(f), deste=d, puan=p, oneri=tip(a), beklenen=a.mean and round(a.mean, 1),
                         altin=a.gold and round(a.gold, 3), gumus=a.silver and round(a.silver, 3))
                    for t, f, d, p, a in self.advices if t == i]
            log.append(dict(saha=names(sorted(field)), oneriler=tips, yapilan=[action_text(a) for a in acts]))
        # Son hamle kaçtıysa ve düzeltmeye vakit kalmadıysa oyundaki (daha yüksek) puan doğrudur.
        return dict(puan=max(st.score, self.game_score or 0), program_puani=st.score, oyun_puani=self.game_score,
                    puan_duzeltmeleri=list(self.score_fixes), kacan_kartlar=names(sorted(self.missed)), hamle=sum(len(a) for _, a in turns), tamamlandi=self.ready and self._left() == 0,
                    kalan_kart=self._left(), bitirilebilir=self.can_finish, sayac_uyari=self.warned[0], diger_uyari=self.warned[1],
                    mod="+".join(self.modes) or MODES[self.mode][0], gruplar=[list(g) for g in st.drawn],
                    cekilis=[names(g) for g in st.drawn], turlar=log)

    def _left(self):
        """Destede kalan kart. Sayaç 0 derken hesap birkaç karttan fazlasını gösteriyorsa oyun erken kapatılmıştır."""
        return self.state.expected_deck if self.deck_left == 0 and self.state.expected_deck > 3 else self.deck_left

    def _check_finished(self):
        """Deste ve oynanacak üçlü bittiyse sonucu sabitle (Bitir'e basınca kaybolan kartlar hamle sayılmasın)."""
        over = (self.ready and not self.conflict and self.deck_left == 0 and self.state.base is not None
                and (not self.state.field or (self.done and self.move is None)))
        if not over:
            self.final = None
        elif self.final is None or (self.game_score == self.state.score > self.final["puan"]):
            self.final, self.final_at = self._safe_summary(), self.clock()
        elif self.clock() - self.final_at >= FINISH_S:
            self._save(self.final, "bitti")

    def _forget_move(self):
        if self.future:
            self.future.cancel()
        if getattr(self, "wish_future", None):
            self.wish_future.cancel()
        self.future = self.wish_future = None
        self.wishes = None
        self.key = None         # hesaplanan durum
        self.start = 0          # hesap anındaki pending uzunluğu
        self.move = self.advice = None
        self.done = False       # move geçerli mi (None da geçerli bir sonuçtur)

    def tick(self, reading):
        """Her ekran okumasında çağrılır, gösterilecek View'i döndürür."""
        if not getattr(reading, "found", True):     # oyun durumu korunur; pencere dönünce devam eder
            self.last, self.repeat = None, 0
            if self.lost_at is None:
                self.lost_at = self.clock()
            if self.lost_s >= PAUSE_S:
                return View("DURAKLATILDI", info="Okey penceresi yok; açılınca kaldığı yerden sürer")
            return View("Okey penceresi bulunamadı")
        self.lost_at = None
        sig = (tuple(reading.slots), reading.count)
        self.repeat = self.repeat + 1 if sig == self.last else 1
        self.last = sig
        self._remember(reading)
        if self.repeat == STABLE_READS:
            before = self.warning
            self._accept(reading)
            if self.warning and self.warning != before:
                self.warned["Kalan kart" not in self.warning] += 1
        self._track_score(reading)
        view = self._moving(reading) or self._view()
        self._check_finished()
        if self.ready:
            view.table = (self.state.field, frozenset(self.state.all_seen))
            self._details(view)
        notice = self.notice if self.clock() < self.notice_until else ""
        view.warning = " | ".join(filter(None, (notice, view.warning or self.save_error)))
        return view

    def _details(self, view):
        """Arayüzün ek bilgileri; buradaki hata öneriyi etkilemez."""
        try:
            st, a = self.state, self.advice
            if a and a.gold is not None:
                self.chance = (a.gold, a.silver)
            view.gold, view.silver = self.chance
            view.score, view.deck = st.score, self.deck_left
            if self.wish_future and self.wish_future.done():
                self.wishes, self.wish_future = self.wish_future.result(), None
            tail = st.pending[self.start:]
            # Şanslar önerilen hamleden sonrası içindir: hamle yapılmadıysa ya da aynen yapıldıysa geçerli.
            followed = bool(a and a.move) and set(tail) == set(a.move[1] if a.move[0] == "play" else [a.move[1]])
            if not self.conflict and a and a.move and self.deck_left and (not tail or followed):
                view.wishes = self.wishes
                view.finish = oneri.finish_hint(st.score, a.gold, a.silver, a.exact, a.samples)
                self.can_finish = bool(view.finish)
        except Exception:
            self.wish_future = None

    def _remember(self, reading):
        """Ekran oturmadan önceki kareleri tutar: hızlı oynanan kart buradan bulunur."""
        cards = [c for c in reading.slots if c]
        if not cards or "?" in cards or len(set(cards)) != len(cards):
            return
        if self.frames and self.frames[-1][0] == cards:
            self.frames[-1][1] += 1
        else:
            self.frames = self.frames[-30:] + [[cards, 1]]

    def _moving(self, reading):
        """Kart kaybolduğu/geldiği anda, ekran oturmadan gösterilecek "bekle" görünümü (yoksa None).
        Eski öneri ekranda kalıp ikinci bir tıklamaya yol açmasın."""
        st = self.state
        cards = frozenset(c for c in reading.slots if c)
        if not self.ready or self.conflict or self.repeat >= STABLE_READS or "?" in cards or cards == st.field:
            return None
        new, gone = cards - st.field, sorted(st.field - cards)
        if new:
            # Tek karelik yanlış okuma (bir kart kaybolup başkası gelmiş gibi) yazıyı titretmesin.
            settled = not gone or self.repeat >= 2
            return View("KART GELİYOR, BEKLE", "wait") if settled and not new <= (st.base or frozenset()) else None
        all_gone = st.pending + gone
        if self.move and self.move[0] == "play" and self.done and set(all_gone[self.start:]) <= set(self.move[1]):
            played = set(self.move[1]) <= set(all_gone)
            return View("✓ OYNANDI, BEKLE", "wait") if played else None     # üçlü kart kart masaya konuyor
        combo = played_combo(all_gone)
        return View("✓ OYNANDI, BEKLE" if combo and set(gone) & set(combo) else "✓ ATILDI, BEKLE", "wait")

    def _note_discards(self, before, turns):
        """Aynı anda 2+ kart atıldıysa kısa uyarı."""
        st = self.state
        acts = st.turns[-1][1] if len(st.turns) > turns else st.pending_actions
        thrown = [c for kind, cards in acts if kind == "discard" for c in cards]
        now = [c for c in thrown if c not in before]
        if len(acts) > len(thrown) or self._mid_play():
            self.notice = ""        # üçlü tamamlandı ya da masaya konuyor
        elif len(now) >= 2:
            self._notify(f"{len(now)} kart atıldı: {' '.join(map(text, now))}")

    def _accept(self, reading):
        unknown = [str(i) for i, c in enumerate(reading.slots, 1) if c == "?"]
        if unknown:
            self.warning = f"Slot {', '.join(unknown)} tanınmadı (calibrate.py --kartlar)"
            return
        cards = [c for c in reading.slots if c]
        if len(set(cards)) != len(cards):
            self.warning = "Aynı kart iki slotta okundu, okuma yok sayıldı"
            return
        st = self.state
        previous = self.final or self._safe_summary()       # yeni oyun algılanırsa kaydedilecek
        count, score = reading.count, getattr(reading, "score", None)
        jumped = False
        if not st.is_new_game(cards, count, score):
            jumped = count is not None and self.count_ok is not None and count > self.count_ok
            if jumped:
                count = None        # sayaç oyun içinde artamaz: yanlış okuma, hesaptaki değeri kullan
            missed = st.find_missed(cards, count, self.frames)
            if missed:
                missed = st.replay_missed(cards, missed, self.frames)
                self.missed += sorted(missed)
        else:
            missed = set()
        self.frames = []
        self.count = count
        before, turns = list(st.pending), len(st.turns)
        result = st.update(cards, count, score)
        if result == "ok":
            self._note_discards(before, turns)
        self.ready = True
        self.conflict = result == "conflict"
        if result == "new_game":
            self._save(previous, "yeni oyun")
            self.count_ok = None
            self._reset_score()
            self._reset_log()
            self._forget_move()
        self.advices = [a for a in self.advices if a[0] <= len(st.turns)]       # geri alınan turlar
        self.warning = ""
        if self.conflict:
            self.warning = "Görülmüş bir kart yeniden okundu. Yeni oyunsa F9"
        elif jumped or (count is not None and st.base and count != st.expected_deck):
            self.warning = f"Kalan kart tutmuyor (ekran {reading.count}, hesap {st.expected_deck}). Yeni oyunsa F9"
        elif count is not None and st.base:
            self.count_ok = count
        if missed:
            self._notify(f"Hızlı oynanan kart hesaba katıldı: {' '.join(map(text, sorted(missed)))}")
        if not self.conflict and self._needs_solver():
            key = (st.field, frozenset(st.all_seen), st.score)
            if key != self.key:
                self._forget_move()
                self.key, self.start = key, len(st.pending)
                self.future = self.submit(sorted(st.field), sorted(st.all_seen), st.score, MODES[self.mode][1])
                self.key_mode = MODES[self.mode][0]

    @property
    def deck_left(self):
        return self.count if self.count is not None else self.state.expected_deck

    def _mid_play(self):
        """Önerilen üçlünün 1-2 kartı masaya kondu, devamı bekleniyor."""
        tail = self.state.pending[self.start:]
        return (self.done and self.move is not None and self.move[0] == "play"
                and 0 < len(tail) < 3 and set(tail) <= set(self.move[1]))

    def _needs_solver(self):
        n = len(self.state.field)
        return n > 0 and not self._mid_play() and (n == 5 or self.deck_left == 0)

    def _view(self):
        st = self.state
        if not self.ready:
            return View("EKRAN OKUNUYOR...", warning=self.warning)
        info = f"Puan {st.score} | Deste {self.deck_left} | Görülen {len(st.all_seen)}"

        def v(t, kind="info", cards=(), gain=0):
            view = View(t, kind, info, self.warning, tuple(cards), gain=gain)
            a = self.advice
            if cards and a:
                view.why = a.why
                if a.gold is not None:
                    view.chance = f"Altın şansı: {percent(a.gold)} · Gümüş: {percent(a.silver - a.gold)}"
            return view

        if self.conflict:
            return v("OKUMA ÇELİŞKİSİ")
        mid = self._mid_play()
        if not mid and not self._needs_solver():
            return v("DESTEYE TIKLA", "deck") if self.deck_left > 0 else v("OYUN BİTTİ")
        if not self.done and self.future and self.future.done():
            if self.future.exception():     # çözücü hatası arayüzü düşürmesin
                self.warning = f"Çözücü hatası: {self.future.exception()!r}"
                return v("HATA")
            advice = self.future.result()
            self.move, self.done = advice.move, True
            st.hints[0] = tuple(self.move[1]) if self.move and self.move[0] == "play" else None
            self.advice = advice
            if self.wish and advice.move and self.deck_left:
                try:
                    self.wish_future = self.wish(sorted(st.field), sorted(st.all_seen), st.score, advice.move, MODES[self.mode][1])
                except Exception:
                    self.wish_future = None
            if self.key_mode not in self.modes:
                self.modes.append(self.key_mode)
            self.advices.append((len(st.turns), sorted(st.field), self.deck_left, st.score, advice))
        if not self.done:
            return v("HESAPLANIYOR...")
        if self.move is None:
            return v("BİTİR (hamle kalmadı)")
        kind, what = self.move
        if kind == "play":
            return v(f"OYNA: {' '.join(map(text, sorted(what)))} (+{solver.score(what)})", "play", what, solver.score(what))
        return v(f"AT: {text(what)}", "discard", [what])


class DemoGame:
    """Sahte ekran: önerilere uyan bir oyuncu. read() Vision.read ile aynı biçimde okuma döndürür."""

    @dataclass
    class Reading:
        slots: list
        count: int | None
        score: int | None = None

    def __init__(self, seed=None):
        self.deck = list(solver.DECK)
        random.Random(seed).shuffle(self.deck)
        self.slots = [None] * 5
        self.table = []
        self.score = 0
        self.over = False

    def read(self):
        return self.Reading(list(self.slots), len(self.deck), self.score)

    def act(self, view):
        """Gösterilen öneriyi bir tıklama ilerletir; üçlüler kart kart masaya konur."""
        if view.kind == "deck":
            self.slots = [c or (self.deck.pop() if self.deck else None) for c in self.slots]
        elif view.kind in ("play", "discard"):
            want = view.text.split(":")[1].split("(")[0].split()
            hit = [i for i, c in enumerate(self.slots) if c and text(c) in want]
            if not hit:
                return              # öneri henüz yenilenmedi
            card, self.slots[hit[0]] = self.slots[hit[0]], None
            if view.kind == "play":
                self.table.append(card)
                if len(self.table) == 3:
                    self.score += solver.score(self.table)
                    self.table = []
        elif view.text.startswith(("BİTİR", "OYUN BİTTİ")):
            self.over = True


def play_demo(seed, submit, out=print, save=None):
    """Sahte oyunu pencere olmadan sonuna kadar oynar; (gerçek puan, yardımcının puanı) döndürür."""
    game, eng, shown = DemoGame(seed), Engine(submit, save), None
    while not game.over:
        for _ in range(STABLE_READS):
            view = eng.tick(game.read())
        if view.text == "HESAPLANIYOR...":
            time.sleep(0.02)
            continue
        if view.text != shown:
            out(f"{' '.join(text(c) if c else '--' for c in game.slots)} | {view.text:24s} | {view.info} {view.warning}"
                + (f" | {view.chance} | {view.why}" if view.why else ""))
            shown = view.text
        game.act(view)
    eng.close("çıkış")
    return game.score, eng.state.score


def make_log(demo, submit, version=None):
    """Oyun kaydı; hazırlanamazsa None (yardımcı kayıtsız çalışır)."""
    try:
        return kayit.GameLog(kayit.Recorder(demo=demo, version=version), submit)
    except Exception as e:
        print(f"Uyarı: oyun kaydı kapalı ({e!r})")
        return None


class Session:
    """Çalışan yardımcı: her turda ekranı okur, öneriyi panele ve çerçevelere verir. Ana pencere de bunu kullanır.

    ui: Panel (ya da eski Overlay). submit(işlev, *girdi) -> Future. on_stop: F10 ya da stop() sonrası çağrılır."""

    def __init__(self, ui, source, submit, log=None, demo=False, frames=None, mode=0, on_mode=None, on_stop=None):
        self.ui, self.source, self.log, self.demo, self.frames = ui, source, log, demo, frames
        self.eng = Engine(lambda *a: submit(solve_job, *a), log, wish=lambda *a: submit(wish_job, *a))
        self.eng.mode = mode % len(MODES)
        self.on_mode, self.on_stop = on_mode, on_stop
        self.keys = queue.Queue()
        self.frame_error = ""
        self.found = None           # okey penceresi son turda bulundu mu
        self.alive, self.n, self.job = True, 0, None

    @property
    def mode(self):
        return MODES[self.eng.mode][0]

    def press(self, key):
        """Kısayol ya da düğme (başka iş parçacığından da çağrılabilir)."""
        self.keys.put(key)

    def _handle(self, key):
        if key == "f10":
            self.stop("F10")
        elif key == "f6":
            getattr(self.ui, "toggle_compact", None) and self.ui.toggle_compact()
        elif key == "f7":
            self.eng.next_mode()
            if self.on_mode:
                self.on_mode(self.eng.mode)
        elif key == "f9":
            self.eng.new_game()
            if self.demo:
                self.source = DemoGame()

    def step(self):
        """Tek tur: oku, öner, göster."""
        eng, log, slots = self.eng, self.log, []
        try:
            reading = self.source.read()
            slots = reading.slots
            self.found = getattr(reading, "found", True)
            view = eng.tick(reading)
        except Exception as e:      # tek bir bozuk ekran görüntüsü programı kapatmasın
            view = View("EKRAN OKUNAMADI", warning=repr(e))
        if self.frames:
            try:
                import overlay
                self.frames.show(*overlay.marks(view, slots, self.source.layout()))
            except Exception as e:
                self.frames, self.frame_error = None, f"Çerçeveler kapatıldı: {e!r}"
        if log and (eng.final or not eng.state.turns):
            view.extra = log.note       # oyun bitince ve yeni oyunun ilk turunda
        view.warning = view.warning or (log.error if log else "") or self.frame_error
        self.ui.show(view, log.today if log else "", self.mode)
        self.n += 1
        if self.demo and self.n % 8 == 0:     # her adım gözle izlenebilsin
            self.source.act(view)
        return view

    def loop(self):
        self.job = None
        while self.alive and not self.keys.empty():
            self._handle(self.keys.get())
        if self.alive:
            try:
                self.step()
            finally:        # beklenmeyen bir hata sonraki turları durdurmasın
                self.job = self.ui.root.after(self.eng.poll_ms, self.loop)

    def stop(self, reason="çıkış"):
        if not self.alive:
            return
        self.alive = False
        if self.job and hasattr(self.ui.root, "after_cancel"):
            self.ui.root.after_cancel(self.job)
        self.eng.close(reason)
        if self.on_stop:
            self.on_stop()


def open_source(fixed=False):
    """Canlı ekran kaynağı. Kalibrasyon eksikse RuntimeError."""
    import ekran
    import vision
    vision.set_dpi_aware()
    if not os.path.exists(vision.CONFIG):
        raise RuntimeError("Kalibrasyon yok: önce python uygulama.py (Kalibrasyon düğmesi) ya da python calibrate.py")
    source = ekran.Source(fixed=fixed)
    if not source.vision.numbers:
        raise RuntimeError("Kartlar öğretilmemiş: önce kalibrasyonu tamamla")
    return source


def open_frames(root):
    """(çerçeve penceresi | None, hata metni)"""
    try:
        import overlay
        return overlay.Frames(root), ""
    except Exception as e:
        return None, f"Çerçeveler kapalı: {e!r}"


def run_window(demo, seed):
    """Ana pencere olmadan yalnızca panel (python helper.py)."""
    import ayarlar
    import overlay
    try:
        import arayuz
    except Exception as e:      # CustomTkinter yok/bozuk: sade pencere
        arayuz = None
        print(f"Uyarı: yeni panel açılamadı, sade görünüm kullanılıyor ({e!r})")
    try:
        source = DemoGame(seed) if demo else open_source("--sabit" in sys.argv)
    except RuntimeError as e:
        sys.exit(str(e))
    s = ayarlar.load()
    s["tablo"] = s["tablo"] and "--tablo-yok" not in sys.argv
    pos = ayarlar.visible(s["panel_konum"])
    import keyboard     # yalnızca kısayolları dinlemek için
    # İkinci havuz oyun sonu analizi için; ilk kullanımda açılır, yeni oyunun önerilerini bekletmez.
    with ProcessPoolExecutor(1) as pool, ProcessPoolExecutor(1) as analysis:
        log = make_log(demo, analysis.submit, pool.submit(kayit.solver_version))    # hızlı motoru da önceden yükler
        ui = arayuz.Panel(pos, s, s["kompakt"]) if arayuz else overlay.Overlay(pos, s["tablo"])
        frames, error = (None, "") if demo or not s["cerceve"] or "--cerceve-yok" in sys.argv else open_frames(ui.root)
        session = Session(ui, source, pool.submit, log, demo, frames, s["mod"], on_stop=ui.root.destroy)
        session.frame_error = error
        for k in ("f6", "f7", "f9", "f10"):
            keyboard.add_hotkey(k, lambda k=k: session.press(k))
        session.loop()
        ui.root.mainloop()
        session.stop()      # pencere başka yolla kapandıysa


def main():
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else None
    if "--demo" in sys.argv and "--headless" in sys.argv:
        with ProcessPoolExecutor(1) as pool:
            log = make_log(True, pool.submit, pool.submit(kayit.solver_version))
            real, tracked = play_demo(seed, lambda *a: pool.submit(solve_job, *a), save=log)
        print(log.note, "|", log.today) if log else None
        print(f"Oyun puanı {real}, yardımcının hesabı {tracked}: {'TUTUYOR' if real == tracked else 'TUTMUYOR'}")
        sys.exit(real != tracked)
    run_window("--demo" in sys.argv, seed)


if __name__ == "__main__":
    main()
