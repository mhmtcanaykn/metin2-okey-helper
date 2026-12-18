"""CPU sınırı (KESİN KURAL: toplam kullanım <= %60). Tüm ağır testler bunu kullanır.
- süreç düşük öncelikte (BELOW_NORMAL), varsayılan 6 işçi (16 çekirdekte ~%45; 7 işçide anlık değer %62 görüldü), en fazla çekirdeklerin yarısı
- arka planda toplam CPU izlenir: 30 sn ortalaması %57'yi aşarsa işçi sayısı azalır, %48 altındaysa başlangıç sayısına döner
- 50 dk kesintisiz çalışmadan sonra 5 dk mola; uzun (>10 dk) testin sonunda finish() ile 5 dk ara
Günlük: cpu.log"""
import multiprocessing as mp, os, threading, time
from collections import deque
import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
HIGH, LOW, WORK_S, REST_S = 57.0, 48.0, 50 * 60, 5 * 60
HALF = max(1, (os.cpu_count() or 4) // 2)
WORKERS = min(HALF, int(os.environ.get("ISCI", max(1, HALF - 2))))


def low_priority():
    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)


def log(msg):
    with open(os.path.join(HERE, "cpu.log"), "a", encoding="utf-8") as fp:
        fp.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} | {msg}\n")


class Governor:
    """allowed: şu an çalışabilecek işçi sayısı (0 = mola). mp işçileri de aynı paylaşılan sayıyı okur."""

    def __init__(self, workers=None):
        low_priority()
        self.start = min(HALF, workers or WORKERS)
        self.allowed = mp.Value("i", self.start, lock=False)
        self.level = self.start
        self.t0 = self.since = time.monotonic()
        self.samples, self.all = deque(maxlen=15), []
        self.busy = 0           # iş yapılan blok sayısı (boştayken işçi artırma/mola yok)
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        psutil.cpu_percent(None)
        last_log = time.monotonic()
        while True:
            time.sleep(2)
            c = psutil.cpu_percent(None)
            self.samples.append(c); self.all.append(c)
            avg = sum(self.samples) / len(self.samples)
            if len(self.samples) == self.samples.maxlen:
                if avg > HIGH and self.level > 1:
                    self._set(self.level - 1, avg)
                elif avg < LOW and self.level < self.start:
                    self._set(self.level + 1, avg)
            if time.monotonic() - last_log > 300:
                last_log = time.monotonic()
                log(f"pid {os.getpid()} ort %{avg:.0f}, isci {self.level}")
            if time.monotonic() - self.since > WORK_S:
                log("50 dk doldu: 5 dk mola")
                self.allowed.value = 0
                time.sleep(REST_S)
                self.allowed.value = self.level
                self.since = time.monotonic(); self.samples.clear()
                psutil.cpu_percent(None)

    def _set(self, n, avg):
        log(f"CPU ort %{avg:.0f}: isci {self.level} -> {n}")
        self.level = self.allowed.value = n
        self.samples.clear()

    def finish(self):
        """Test sonunda: CPU özeti, test uzunsa 5 dk ara."""
        dt, a = time.monotonic() - self.t0, sorted(self.all) or [0]
        msg = f"bitti {dt/60:.0f} dk | CPU ort %{sum(a)/len(a):.0f}, %95'lik %{a[int(.95*(len(a)-1))]:.0f}, en cok %{a[-1]:.0f}"
        log(msg); print(msg, flush=True)
        if dt > 600:
            time.sleep(REST_S)


_gov = None


def governor(workers=None):
    global _gov
    if _gov is None:
        _gov = Governor(workers)
    return _gov


_turn = None


def _init(value, ids):
    global _turn
    low_priority()
    _turn = (value, ids.get())


def turn():
    """mp işçisi: sıra numaran izin verilen sayının dışındaysa bekle."""
    while _turn and _turn[1] >= _turn[0].value:
        time.sleep(1)


def pool(workers=None):
    """Sınırlı mp.Pool; işçi fonksiyonu her iş başında turn() çağırmalı."""
    g = governor(workers)
    ids = mp.SimpleQueue()
    for i in range(g.start * 4):    # ölen işçi yerine açılanlar da numara bulsun
        ids.put(i % g.start)
    return mp.Pool(g.start, _init, (g.allowed, ids))
