# Okey Yardımcısı (Okey Helper)

> **In English:** A decision support tool for the Okey card event in Metin2, written in Python for Windows. It reads the cards from the screen, simulates 6,400 possible futures for every move with Monte Carlo and solves the last 7 cards exactly, in about 0.09 seconds on average. In 20,000 simulated games it reached the top reward (400+ points) in 11.5% of them, up from 2.9% with the first version.
>
> It only reads the screen and shows suggestions. It never clicks or sends keys to the game.
>
> **Built with:** Python, numba, computer vision, CustomTkinter · 129 unit tests, run on GitHub Actions

Metin2 **Okey Kart Oyunu** etkinliği için Windows'ta çalışan bir karar destek aracı. Oyun penceresini ekran görüntüsüyle okur, Monte Carlo simülasyonuyla her olası hamleyi değerlendirir ve oyuncuya hangi üç kartı oynayacağını ya da hangi kartı atacağını önerir. Amaç, sandık eşiklerine (300 gümüş, 400 altın) ulaşma olasılığını en yükseğe çıkarmaktır.

![Python](https://img.shields.io/badge/python-3.10%2B-3776ab) ![Platform](https://img.shields.io/badge/platform-Windows-555) ![Altın oranı](https://img.shields.io/badge/alt%C4%B1n%20oran%C4%B1-%2511.5-d29b00)

> [!NOTE]
> Program yalnızca ekranı okur ve öneri gösterir; oyuna tıklama veya tuş göndermez. Üçüncü taraf araçlar oyunun kullanım şartlarına takılabileceğinden kullanım sorumluluğu kullanıcıya aittir.

## Görsel

![Öneri paneli: kart atma ve üçlü oynama önerisi](docs/img/panel.png)

<sub>Öneri paneli, deneme verisiyle. Solda: atılacak kart, istenen kartlar ve kalan kartlar tablosu. Sağda: oynanacak üçlü.</sub>

<!-- Oyun içi kısa demo (GIF): docs/img/demo.gif -->

## Özellikler

- Okey penceresini ekranda otomatik bulur, kartları, kalan kart sayacını ve puan kutusunu okur.
- Her hamle için 6.400 olası geleceği simüle eder, son 7 kartı kesin hesaplar (ortalama ~0,09 sn).
- Öneriyi panelde ve kartların üzerinde renkli çerçeveyle gösterir: `OYNA`, `AT`, `DESTEYE TIKLA`, `BİTİR`.
- İki risk modu: **Dengeli** (altın öncelikli) ve **Güvenli** (gümüş ve üstü öncelikli).
- Her oyunu kaydeder; oyun sonunda o destede alınabilecek en yüksek puanı gösterir.

## Nasıl Çalışır

![Çalışma akışı](docs/img/nasil_calisir.png)

Simülasyon sonuçları (20.000 oyun): altın %11,5 · gümüş ve üstü %73,6 · ortalama 322 puan.

![Sürümlere göre altın sandık oranı](docs/img/gelisim.png)

Yöntem ve tüm ölçümler: [`docs/RAPOR.md`](docs/RAPOR.md) · Geliştirme süreci ve yol haritası: [`GELISTIRME.md`](GELISTIRME.md)

## Gereksinimler

- Windows 10/11
- Python 3.10 veya üstü
- Metin2 istemcisi **pencere modunda** (tam ekranda ekran görüntüsü alınamayabilir)

## Kurulum

```bash
git clone https://github.com/mhmtcanaykn/metin2-okey-helper.git
cd metin2-okey-helper
pip install -r requirements.txt
```

Python kurmadan kullanmak için tek dosyalık `.exe` üretilebilir (aşağıda **Paketleme**). Arkadaşına verilecek kurulum rehberi: [`KURULUM.md`](KURULUM.md).

> [!TIP]
> Metin2 yönetici olarak çalışıyorsa, kısayol tuşlarının oyun öndeyken algılanması için terminali de **Yönetici olarak çalıştır** ile açın.

## Kullanım

![Ana pencere](docs/img/ana_pencere.png)

```bash
python uygulama.py
```

Ana pencerede **Başlat / Durdur**, **Kalibrasyon**, risk modu, ayarlar ve **Deneme oyunu** düğmeleri bulunur. Ayrıntılı kullanım: [`KULLANIM.md`](KULLANIM.md).

**1. İlk kalibrasyon** (bir kez; oyun ve Okey penceresi açıkken, desteye tıklanmış ve 5 kart açık)

![Kalibrasyon sihirbazı, 1. adım](docs/img/kalibrasyon.png)

Ana pencerede **Kalibrasyon** düğmesine basın: ekran görüntüsü alınır, kartlar çevrelenir, tanınmayan sayılar düğmeyle seçilir. "Kaydet"e basana kadar eski kalibrasyon değişmez. Depodaki `config.json` ve `templates/` bir örnek kalibrasyondur; ekranınızda pencere bulunamazsa kendi kalibrasyonunuzu yapın.

**2. Oyun sırasında**

Oyuna baştan başlayın ve ana pencerede **Başlat**'a basın. Panel ve kartların üzerindeki çerçeveler hamleyi gösterir.

| Kısayol | İşlev |
|---|---|
| `F6` | Kompakt panel |
| `F7` | Risk modunu değiştir (Dengeli / Güvenli) |
| `F9` | Yeni oyun / durumu sıfırla |
| `F10` | Durdur |

**3. Terminalden kullanım** (arayüzsüz)

```bash
python helper.py                   # yalnızca öneri paneli
python helper.py --demo            # oyunsuz deneme
python helper.py --demo --headless # deneme, çıktı terminale
python calibrate.py                # terminalden kalibrasyon (eski yol)
python ozet_oyunlar.py             # kayıtlı oyunların özeti
```

**4. Paketleme**

```bash
pip install pyinstaller
python paketle.py                  # -> dist/OkeyYardimcisi.exe
```

`.exe` verilerini yanındaki `OkeyVerileri/` klasöründe tutar. `dist/` git'e eklenmez.

## Ortam Değişkenleri

Proje herhangi bir `.env` dosyası, API anahtarı veya ağ bağlantısı gerektirmez. Kalibrasyon verileri `config.json` ve `templates/` içinde yerel olarak tutulur.

## Proje Yapısı

```text
uygulama.py       Ana pencere (CustomTkinter): başlat/durdur, durum, ayarlar
helper.py         Oyun döngüsü (Session): ekranı okur, durumu izler, öneriyi gösterir
arayuz.py         Öneri paneli (kart görselleri, şans çubukları, istenen kartlar)
overlay.py        Kartların üzerine çizilen çerçeveler; panelin sade yedeği
oneri.py          Öneri metni, gerekçe, "bitirebilirsin" ve istenen kartlar
solver.py         Karar motoru (Monte Carlo + eşik ağırlıkları + oyun sonu DP)
solver_fast.py    numba hızlandırmalı motor (yüklenemezse solver.py kullanılır)
oracle.py         Desteyi bilen oyuncunun en yüksek puanı (üst sınır, oyun sonu özeti)
vision.py         Ekran okuma ve Okey penceresini bulma
ekran.py          Ekran kaynağı ve şüpheli görüntülerin saklanması
sihirbaz.py       Görsel kalibrasyon sihirbazı
kalibrasyon.py    Kalibrasyonun doğrulanması ve kaydedilmesi
calibrate.py      Terminalden kalibrasyon (eski yol)
kayit.py          Oyun kaydı (oyun_kaydi.csv + oyun_kayitlari/)
ozet_oyunlar.py   Kayıtlı oyunların özeti
ayarlar.py        Kullanıcı ayarları (ayarlar.json)
yollar.py         Veri klasörü (Python'da proje klasörü, .exe'de OkeyVerileri/)
paketle.py        PyInstaller ile tek dosyalık .exe üretimi
config.json       Örnek kalibrasyon (konumlar)
templates/        Örnek kalibrasyon (rakam ve çapa şablonları)
tests/            Birim testleri (129 test)
arastirma/        Simülasyon ve kıyaslama araçları, results.csv
docs/             Teknik rapor ve grafikler
```

## Katkıda Bulunma

1. Depoyu fork'layın ve yeni bir dal açın: `git checkout -b ozellik/kisa-aciklama`
2. Değişikliklerinizden sonra tüm testleri çalıştırın:
   ```bash
   python -m unittest discover -s tests
   python helper.py --demo
   ```
3. Çözücüyü değiştirdiyseniz etkisini `arastirma/` altındaki araçlarla aynı destelerde ölçün ve sonucu PR açıklamasına ekleyin.
4. Kısa ve açıklayıcı bir açıklamayla Pull Request açın.

Kod hiçbir koşulda oyuna tıklama veya tuş girdisi gönderen bir işlev içermemelidir; bu kuralı ihlal eden PR'lar kabul edilmez.

## Lisans

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır.

Kod MIT lisansı kapsamındadır. Metin2 adı ile `templates/` ve `tests/` altındaki oyundan alınmış görseller Gameforge'a aittir ve bu lisansa dahil değildir.
