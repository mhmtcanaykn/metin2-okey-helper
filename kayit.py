"""Oyun kaydı: her oyun oyun_kaydi.csv'ye bir satır + oyun_kayitlari/ altına ayrıntılı günlük (JSON)."""
import csv
import hashlib
import json
import os
import time

import solver
import yollar

HERE = yollar.DATA
FIELDS = ["tarih_saat", "puan", "tamamlandi", "bitis", "hamle", "sayac_uyari", "diger_uyari", "kalan_kart",
          "en_yuksek", "mod", "cozucu", "gunluk"]


def solver_version():
    """Ayarlar + solver.py'nin parmak izi: sürümler gerçek oyunda karşılaştırılabilsin."""
    with open(os.path.splitext(solver.__file__)[0] + ".py", "rb") as fp:     # paketli sürümde __file__ .pyc gösterir
        mark = hashlib.md5(fp.read().replace(b"\r\n", b"\n")).hexdigest()[:6]
    fast = getattr(solver, "fast_engine", None)
    sims = solver.FAST_SIMS if fast and fast() else solver.LIVE_SIMS
    return f"s{sims} dp{solver.EXACT_K} w{solver.W_GOLD:.0f}/{solver.W_SILVER:.0f} #{mark}"


class Recorder:
    def __init__(self, directory=HERE, demo=False, version=None):
        self.version = version or solver_version()     # metin ya da onu verecek Future (hızlı motor ayrı süreçte yüklenir)
        self.csv = os.path.join(directory, "oyun_kaydi_demo.csv" if demo else "oyun_kaydi.csv")
        self.logs = os.path.join(directory, "oyun_kayitlari_demo" if demo else "oyun_kayitlari")

    def save(self, game):
        """game: Engine.summary() sözlüğü. Yazılan CSV satırını döndürür."""
        now = time.localtime()
        os.makedirs(self.logs, exist_ok=True)
        base = name = f"{time.strftime('%Y-%m-%d_%H-%M-%S', now)}_{game['puan']}"
        n = 1
        while os.path.exists(os.path.join(self.logs, name + ".json")):
            n += 1
            name = f"{base}_{n}"
        row = {k: game.get(k, "") for k in FIELDS}
        row.update(tarih_saat=time.strftime("%Y-%m-%d %H:%M:%S", now), cozucu=self._version(), gunluk=name + ".json",
                   tamamlandi="evet" if game["tamamlandi"] else "hayir")
        try:
            self._append(self.csv, row)
        except PermissionError:         # dosya Excel'de açık: satır kaybolmasın, ozet_oyunlar.py ikisini de okur
            self._append(self.csv[:-4] + "_ek.csv", row)
        with open(os.path.join(self.logs, name + ".json"), "w", encoding="utf-8") as fp:
            extra = {k: game[k] for k in ("program_puani", "oyun_puani", "puan_duzeltmeleri", "kacan_kartlar") if k in game}
            json.dump({**row, **extra, "cekilis_sirasi": game["cekilis"], "turlar": game["turlar"]}, fp, ensure_ascii=False, indent=1)
        return row

    def _version(self):
        if isinstance(self.version, str):
            return self.version
        try:
            self.version = self.version.result(timeout=2)
            return self.version
        except Exception:               # kayıt, sürüm adı yüzünden kaybolmasın
            return "?"

    @staticmethod
    def _append(path, row):
        new = not os.path.exists(path) or os.path.getsize(path) == 0
        with open(path, "a", newline="", encoding="utf-8") as fp:
            w = csv.DictWriter(fp, FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)


def full_order(game):
    """24 kartın çekiliş sırası; takipte eksik varsa None. Üçlüden sonra birlikte açılan 3 kartın kendi sırası
    bilinmez (slot sırası kullanılır), bu yüzden en yüksek puan birkaç oyunda biraz farklı çıkabilir."""
    cards = [c for g in game["gruplar"] for c in g]
    return cards if len(game["gruplar"][:1] and game["gruplar"][0]) == 5 and sorted(cards) == sorted(solver.DECK) else None


def best_possible(order):
    """Bu kart sırası baştan bilinseydi alınabilecek en yüksek puan (ayrı süreçte çalışır, ~0,2 sn)."""
    import oracle
    return oracle.solve_deck([solver._CARD_TO_IDX[tuple(c)] for c in order])[0]


class GameLog:
    """Engine'in save işlevi: en yüksek puanı arka planda hesaplatıp oyunu yazar; "Bugün" satırını tutar."""

    def __init__(self, recorder, submit=None):
        self.recorder, self.submit = recorder, submit
        self.note = self.error = self.today = ""
        self._refresh()

    def _refresh(self):
        day = time.strftime("%Y-%m-%d")
        directory, name = os.path.split(self.recorder.csv)
        games = read_games(directory, demo="_demo" in name)
        games = [g for g in games if not g["belirsiz"] and g["tarih_saat"].startswith(day)]
        self.today = today_text([g["puan"] for g in games if g["tamamlandi"]], [g["puan"] for g in games if g["erken"]])

    def __call__(self, game):
        self.note = ""
        order = full_order(game) if game["tamamlandi"] else None
        if order is None or self.submit is None:
            self._write(game, "sira eksik" if order is None else "")
        else:
            self.submit(best_possible, order).add_done_callback(lambda f: self._analysed(game, f))

    def _analysed(self, game, future):
        try:
            try:
                best = future.result()
                self.note = f"En fazla {best} alınabilirdi, sen {game['puan']} aldın"
            except Exception:
                best = "hata"
            self._write(game, best)
        except Exception as e:      # başka iş parçacığındayız: hata pencerede gösterilir
            self.error = f"Oyun kaydedilemedi: {e!r}"

    def _write(self, game, best):
        self.recorder.save({**game, "en_yuksek": best})
        self.error = ""
        self._refresh()


UNSURE = "puan belirsiz"        # "bitis" sütununda bu not varsa oyun hiçbir istatistiğe girmez


def is_early(row):
    """Destede kart kalmışken bitirilen oyun. Bu ayrım eklenmeden önce "yeni oyun" diye yazılmış satırlar da sayılır."""
    return row.get("bitis") == "erken" or row.get("bitis") == "yeni oyun" and (row.get("kalan_kart") or "0") not in ("0", 0)


def chests(scores):
    """(altın, gümüş, bronz) sayısı"""
    gold, silver = sum(s >= 400 for s in scores), sum(300 <= s < 400 for s in scores)
    return gold, silver, len(scores) - gold - silver


def today_text(scores, early=()):
    """early: erken bitirilen oyunların puanları; ortalamaya girmez, sandık sayısına girer."""
    total = [*scores, *early]
    if not total:
        return "Bugün: henüz biten oyun yok"
    gold, silver, _ = chests(total)
    mean = f"ort. {sum(scores) / len(scores):.0f} · " if scores else ""
    return f"Bugün: {len(total)} oyun{f' ({len(early)} erken)' if early else ''} · {mean}altın {gold} · gümüş {silver}"


def read_games(directory=HERE, demo=False):
    """Kayıtlı tüm oyunlar (puan int, tamamlandi bool), zamana göre sıralı. Bozuk satırlar atlanır."""
    out = []
    for suffix in ("", "_ek"):
        path = os.path.join(directory, f"oyun_kaydi{'_demo' if demo else ''}{suffix}.csv")
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8-sig") as fp:
                for r in csv.DictReader(fp):
                    try:
                        out.append({**r, "puan": int(r["puan"]), "tamamlandi": r["tamamlandi"] == "evet",
                                    "belirsiz": UNSURE in (r.get("bitis") or ""), "erken": is_early(r)})
                    except (KeyError, TypeError, ValueError):
                        pass
    return sorted(out, key=lambda r: r["tarih_saat"])
