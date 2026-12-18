# Geliştirme Notları

← [README](README.md) · Ölçümlerin ayrıntısı: [`docs/RAPOR.md`](docs/RAPOR.md)

Bu belge projenin nasıl geliştirildiğini, yol boyunca hangi kararların neden alındığını ve projeyi ileride geliştirmek isteyenin nereden başlayabileceğini anlatır.

## 1. Temel ilkeler

Proje boyunca değişmeyen kurallar:

- **Yalnızca öneri.** Program ekranı okur ve hamle önerir. Oyuna tıklama ya da tuş gönderen hiçbir kütüphane kullanılmaz. `keyboard` paketi yalnızca kısayolları dinlemek içindir. Bu kuralı bozan bir değişiklik kabul edilmez.
- **Hedef altın oranıdır.** Ortalama puan ikincildir. Bir değişiklik önce 400+ (altın) oranına, eşitse 300+ (gümüş ve üstü) oranına göre değerlendirilir.
- **Ölçmeden yerine koyma.** Her strateji değişikliği aynı destelerle (eşleştirilmiş test) binlerce oyunda ölçülür. 100 oyunluk denemelerle karar verilmez; ±3 puanlık gürültü gerçek farkları örter.
- **Canlı sürüm hep çalışır durumda.** Yeni sürüm ayrı bir klasörde yazılır, testleri geçince ve kullanıcı onaylayınca yerine konur. Geri dönüş yolu her zaman hazır tutulur.

## 2. Geliştirme süreci

### 2.1 Kurallar ve ilk çözücü (%2,9 → %6,7 altın)

İlk iş oyunun kurallarını koda dökmek oldu: 24 kart (1–8 × 3 renk), 5 kartlık saha, üçlü puan tablosu ve sandık eşikleri (Türkçe wiki ile doğrulandı). Kartlar bitmask ile tutuldu; böylece bir durumun kopyalanması ve karşılaştırılması ucuzladı.

Çözücü adım adım gelişti:

1. **Basit Monte Carlo (30 simülasyon):** Her olası hamleden sonra oyunun devamı rastgele oynatıldı. Altın %2,9.
2. **Plan bazlı hızlı oyun kuralı:** Simülasyonda oyunun devamını oynatan "hızlı politika" iyileştirildi; kartlara tamamlayabilecekleri üçlülere göre değer verildi.
3. **Ortak rastgele sayılar (CRN) ve yarış:** Hamleler aynı rastgele destelerle karşılaştırıldı, açıkça kötü olanlar erken elendi.
4. **Oyun sonu DP:** Destede az kart kalınca tüm olasılıklar kesin hesaplandı (dinamik programlama, önbellekli).

Bu aşamanın sonunda altın %6,7'ye çıktı.

### 2.2 Altına göre strateji (%6,7 → %10)

Ortalamayı yükseltmek altın oranını yeterince artırmadı. Çözüm, puana değil **sandık eşiklerine** değer vermek oldu: 300 ve 400 eşiğini geçen simülasyonlara ek ağırlık verildi (eşik bonusu). Bu tek değişiklik en büyük kazancı getirdi (+2,1 puan altın).

Denenip elenen fikirler de en az kazananlar kadar öğreticiydi:

| Yöntem | Neden elendi |
|---|---|
| PIMC (desteyi biliyormuş gibi oynama) | Altın farkı yok, 2–3 kat yavaş |
| CEM ile hızlı politikayı altına göre ayarlama | Tek başına iyi, Monte Carlo içinde tahminleri bozdu |
| "400 hâlâ ulaşılabilir mi" kuralı | Altın oranını düşürdü |
| İç içe Monte Carlo | Daha kötü ve 30 kat yavaş |
| Yalnızca ortalama puanı en yükseğe çıkarma | Altın −2,8 puan: eşiklerin önemini kanıtladı |

### 2.3 Hızlı motor (%10 → %11,5)

Simülasyon sayısını artırmak altını artırıyordu, ama saf Python hamle başına birkaç saniyeye çıkıyordu. Rollout ve oyun sonu hesabı **numba** ile derlenen ayrı bir motora (`solver_fast.py`) taşındı. Böylece:

- Hamle başına 6.400 simülasyon ve son 7 kartın kesin hesabı ortalama ~0,1 sn sürdü.
- 20.000 oyunluk taramalar bir gecede bitti. En iyi ayar **s6400 dp7** oldu: altın %11,51, 300+ %73,58.
- 12.800 ve 50.000 simülasyon 6.400'ü geçmedi. Bu, mevcut yöntemin tavanına yaklaşıldığını gösteriyor.

numba yüklenemezse program saf Python motoruyla çalışmaya devam eder.

### 2.4 Ekran okuma

`vision.py` ekran görüntüsünden şunları okur: 5 kart (sayı ve renk), kalan kart sayacı, oyundaki puan kutusu.

- Sayılar şablon eşleme ile, renk piksel tonundan okunur. Şablonlar kalibrasyonda kullanıcının kendi ekranından öğrenilir.
- Okey penceresi "çapa" şablonlarıyla ekranda otomatik bulunur. Pencere taşınsa da kalibrasyon geçerli kalır.
- Emin olunamayan okumalar `supheli/` klasörüne kaydedilir; okuma hatalarını ayıklamak için kullanılır.

Gerçek oyunda bulunan iki hata kodu belirgin biçimde sağlamlaştırdı:

- **Sayaç "13"ü "19" okuyordu.** Oyunun ortasında sahte "yeni oyun" algılanıyordu. Eksik rakamlar öğretildi; artık sayaç tek başına oyunu sıfırlayamaz, ikinci bir kanıt (çıkmış kartın geri gelmesi, sahanın tamamen değişmesi, puanın sıfırlanması) aranır.
- **Hızlı oynanan kartlar kaçıyordu.** Kısa süre görünen kart geri bulunur, oyundaki puan kutusu da okunup programın hesabıyla karşılaştırılır.

### 2.5 Oyun kaydı

Her oyun `oyun_kaydi.csv`'ye bir satır, `oyun_kayitlari/` altına ayrıntılı bir JSON günlük olarak yazılır. Oyun sonunda `oracle.py` o kart sırasıyla alınabilecek en yüksek puanı hesaplar. `ozet_oyunlar.py` gerçek sonuçları simülasyon beklentisiyle karşılaştırır.

Gerçek oyunlarda (yaklaşık 75 tamamlanmış oyun) ortalama ~330, 300+ oranı ~%80, altın ~%12 çıktı. Bu, simülasyonla uyumlu. Ancak altın oranını güvenle ölçmek için birkaç yüz oyun gerekir.

### 2.6 Arayüz ve paketleme

İlk sürüm terminalden çalışan sade bir paneldi. Sonra şu aşamalar eklendi:

1. **Öneri paneli** (`arayuz.py`, CustomTkinter): kart görselleri, renkli eylem etiketleri, altın ve gümüş+ şans çubukları, kalan kart tablosu, "istenen kartlar", "bitirebilirsin" uyarısı. Panel hata verirse aynı pencere eski sade görünüme döner, öneriler kesilmez.
2. **Ana pencere** (`uygulama.py`): başlat/durdur, durum satırları, mod seçimi, ayarlar.
3. **Kalibrasyon sihirbazı** (`sihirbaz.py` + `kalibrasyon.py`): terminal gerektirmeyen, görselli kalibrasyon. "Kaydet"e basılana kadar eski kalibrasyon değişmez.
4. **Tek dosyalık .exe** (`paketle.py`, PyInstaller): Python kurulu olmayan bilgisayarlar için. Veriler `.exe`'nin yanındaki `OkeyVerileri/` klasöründe tutulur.

### 2.7 Çalışma biçimi

Geliştirme yapay zekâ kodlama ajanlarıyla (Antigravity ve Claude Code) yürütüldü. Uzun süren deneyler kullanıcı yokken çalıştırıldı. Ajanlar arasında iş devri, bir devir notu ve düzenli "nabız" kayıtlarıyla yapıldı. Kalıcı kararlar ve sonuçlar `docs/RAPOR.md` ve `arastirma/results.csv` içinde toplandı.

## 3. Geliştirme ortamı

```bash
pip install mss opencv-python numpy keyboard numba customtkinter pillow
python -m unittest discover -s tests     # 129 test, ~70 sn
python helper.py --demo                  # oyunsuz uçtan uca deneme
```

- Testler gerçek oyun karesi (`tests/oyun_karesi.png`) ve wiki kart görselinden (`tests/wiki_kartlar.png`) üretilen sahte ekranlarla çalışır; oyun açık olmasına gerek yoktur.
- Çözücü değişikliği ölçmek için `arastirma/` altındaki araçlar kullanılır. Sonuçlar `arastirma/results.csv`'ye eklenir. Ham çıktılar (`arastirma/runs/`, `*.log`) git'e girmez.
- `solver.best_move(...)` arayüzünü değiştirmeyin; `helper.py`, `oneri.py` ve araştırma betikleri ona bağlıdır.

## 4. Yol haritası

Aşağıdaki fikirler beklenen kazanç ve iş yüküne göre gruplanmıştır.

### 4.1 Strateji

Mevcut yöntemin tavanı yaklaşık %11,5; kusursuz oyun için kaba tahmin %12–13. Desteyi bilen hayali oyuncu %27,3 alır ama bu ulaşılamaz bir üst sınırdır. Yani strateji tarafında kalan kazanç küçüktür; büyük sıçrama beklenmemeli.

- **ISMCTS** (bilgi kümeli Monte Carlo ağaç araması): PIMC'nin "desteyi biliyormuş gibi" yanlılığını azaltır. Denenmedi.
- **Monte Carlo açıkken CEM:** Hızlı politikayı, Monte Carlo'nun içinde kullanılacağı haliyle ayarlamak. Denenmedi.
- **Duruma göre ağırlık:** Sabit altın/gümüş ağırlığı yerine, mevcut puana ve kalan kartlara göre değişen ağırlık.
- **Öğrenilmiş değer fonksiyonu:** Simülasyonla üretilmiş milyonlarca durumla küçük bir model eğitip rollout'un yerine ya da yanına koymak. Hız kazancı, simülasyon sayısını artırmaya yer açar.
- Her aday için kural aynı: aramada kullanılmayan destelerle seç, sonra en az 10.000 oyunla eşleştirilmiş testte doğrula.

### 4.2 Ekran okuma ve sağlamlık

- Farklı çözünürlük, Windows ölçekleme (DPI) ve çoklu monitör testleri. Şu an yalnızca tek bir ekranda gerçek oyunla denendi.
- Otomatik ölçek algılama: çapa şablonunu birkaç ölçekte arayıp kalibrasyonu yeniden kullanmak.
- Puan kutusunun tüm rakamlarla gerçek oyunda doğrulanması.
- `supheli/` görüntülerinden şablonları yarı otomatik iyileştiren bir araç.

### 4.3 Arayüz

- Geçmiş oyunlar için grafik (günlük ortalama, sandık dağılımı) ve canlı sonuçların simülasyonla karşılaştırılması.
- İngilizce dil seçeneği.
- Ses ya da görsel uyarı seçenekleri (örneğin "BİTİR" çıktığında).

### 4.4 Paketleme ve dağıtım

- `.exe` şu an ~126 MB; büyük kısmı numba ve LLVM. `--onedir` paket ya da gereksiz modüllerin ayıklanması boyutu ve açılış süresini düşürebilir.
- Kod imzalama: imzasız tek dosyalık paketler antivirüs yanlış alarmına sık takılır.
- Sürüm numarası ve güncelleme denetimi.

### 4.5 Kod kalitesi

- `requirements.txt` ya da `pyproject.toml` ile sabit bağımlılık sürümleri.
- GitHub Actions'ta Windows üzerinde testlerin otomatik çalışması.
- `helper.py` ve `solver.py` büyük dosyalar; durum takibi, kayıt ve okuma mantığı daha küçük modüllere ayrılabilir.
- Adlandırma Türkçe ve İngilizce karışık; yeni kodda tek bir dil seçilmesi okunurluğu artırır.
- Bir lisans belirlenmesi (README'de "henüz yok").
