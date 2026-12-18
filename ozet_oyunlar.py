"""Gerçek oyunların özeti ve simülasyon beklentisiyle karşılaştırması.  python ozet_oyunlar.py [--demo]"""
import sys

import kayit

EXPECTED = (322, 74, 11.5)      # ortalama, %300+, %400+ (20.000 oyunluk simülasyon, s6400 dp7, Dengeli)


def stats(scores):
    """[(değer, standart hata)]: ortalama, %300+, %400+. Tek oyunda hata bilinmez (None)."""
    out = []
    for v in (scores, [100 * (s >= 300) for s in scores], [100 * (s >= 400) for s in scores]):
        n, m = len(v), sum(v) / len(v)
        out.append((m, (sum((x - m) ** 2 for x in v) / (n - 1) / n) ** 0.5 if n > 1 else None))
    return out


def report(games):
    unsure = [g for g in games if g.get("belirsiz")]
    games = [g for g in games if not g.get("belirsiz")]
    done = [g for g in games if g["tamamlandi"]]
    early = [g for g in games if not g["tamamlandi"] and g.get("erken")]
    lines = [f"Kayıtlı oyun: {len(games)} | tamamlanan: {len(done)} | erken bitirilen: {len(early)} (ortalamaya girmez) | "
             f"yarıda kalan: {len(games) - len(done) - len(early)} (hiçbir sayıma girmez)"]
    if unsure:
        lines.append(f"Puanı belirsiz: {len(unsure)} oyun (hiçbir sayıma girmez): " + ", ".join(g["tarih_saat"][:16] for g in unsure))
    if done or early:
        lines.append("Sandıklar ({} oyun, erken bitirilenler dahil): altın {} · gümüş {} · bronz {}".format(
            len(done) + len(early), *kayit.chests([g["puan"] for g in done + early])))
    if not done:
        return lines + ["Henüz tamamlanmış oyun yok."]
    lines += ["", f"{'':34s}{'oyun':>5s}{'ortalama':>14s}{'%300+':>14s}{'%400+':>14s}"]
    groups = [("Hepsi", done)]
    versions = sorted({(g["cozucu"], g["mod"]) for g in done})
    if len(versions) > 1:
        groups += [(" ".join(v).strip(), [g for g in done if (g["cozucu"], g["mod"]) == v]) for v in versions]
    for name, gs in groups:
        cells = [f"{m:.0f}" + (f" ±{e:.0f}" if e is not None else "") for m, e in stats([g["puan"] for g in gs])]
        lines.append(f"{name:34s}{len(gs):5d}" + "".join(f"{c:>14s}" for c in cells))
    lines.append(f"{'Simülasyon beklentisi':34s}{'':5s}" + "".join(f"{'≈' + str(x):>14s}" for x in EXPECTED))
    if len(done) < 100:
        lines += ["", f"± standart hatadır. {len(done)} oyun az: altın oranı için en az birkaç yüz oyun gerekir."]
    bad = sum(int(g["sayac_uyari"] or 0) > 0 for g in done)
    if bad:
        lines.append(f"{bad} oyunda sayaç uyarısı var; bu oyunlarda programın puanı gerçek puandan farklı olabilir.")
    return lines


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(report(kayit.read_games(demo="--demo" in sys.argv))))
