# Okey Yardımcısı: Kullanım

Program yalnızca ekranı okur ve öneri gösterir. Tıklamayı sen yaparsın.

## Başlatma
- **Ana pencere:** `python uygulama.py` (ya da paketli `OkeyYardimcisi.exe`). Başlat/Durdur, kalibrasyon, mod, ayarlar, deneme oyunu.
- **Yalnızca panel:** `python helper.py` (F10 = çıkış). Deneme: `python helper.py --demo`

Gerekenler: `pip install mss opencv-python numpy keyboard numba customtkinter pillow` (bu bilgisayarda kurulu). Arkadaşına vermek için: `KURULUM.md`.

### Ana penceredeki durum satırları
- **Okey penceresi:** Bulundu / Bulunamadı. Program dururken 4 saniyede bir bakılır.
- **Kalibrasyon:** Tamam ya da eksik sayılar.
- **Solver:** sürüm. İlk açılışta yaklaşık 10 saniye "Hazırlanıyor" yazar.
- **Kısayollar:** çalışmıyorsa düğmeler aynı işi yapar.

Ayarlar ve pencere konumları `ayarlar.json`'da saklanır.

## Kalibrasyon
**Kalibrasyonun hazır** (15.12.2026); yeniden gerekmez. Arayüz boyutu değişirse ana pencerede **Kalibrasyon**: ekran görüntüsü, iki kartı çevreleme, kartları düğmeyle seçme, kontrol. "Kaydet"e basana kadar eskisi değişmez; kaydederken eskisi `yedek\kalibrasyon\` altına alınır. Adımlar `KURULUM.md`'de. Terminalli eski yol da duruyor: `python calibrate.py`

## Her oyunda
1. Ana pencerede **Başlat** (ya da `python helper.py`). Paneli kartları, ortadaki masayı ve sayacı kapatmayacak bir yere sürükle.
2. Oyuna **baştan** başla. Ortasında açarsan program daha önce çıkan kartları bilemez.
3. Yazanı uygula:

| Etiket | Ne yap |
|---|---|
| **OYNA** 6 7 8 (+100) | Bu üç karta sol tıkla |
| **AT** 2 | Bu karta sağ tıkla |
| **DESTEYE TIKLA** | Desteden kart aç |
| **✓ ATILDI / ✓ OYNANDI** | Hamlen görüldü. **Tekrar tıklama**, yeni öneriyi bekle (yarım saniye kadar) |
| **KART GELİYOR** | Ekranın oturması bekleniyor |
| **BİTİR** | Devam etmek sandığı değiştirmez (ya da oynanacak üçlü kalmadı); oyunu bitirebilirsin |

**Çift tıklama:** Oyundaki "güvenli atış" (onaylı silme) ayarını **açık tut**; yanlışlıkla ikinci kartı atmanı asıl o engeller. Program tıklamayı engelleyemez, yalnızca "bekle" yazar. İki kart birden atılırsa ikisini de görülmüş sayar ve "2 kart atıldı: ..." diye uyarır.

**F6** = kompakt panel, **F7** = mod değiştir, **F9** = yeni oyun / sıfırla, **F10** = durdur. Yeni oyunu çoğunlukla kendisi algılar; algılamazsa F9.

### Çerçeveler
Önerilen kartların çevresine çerçeve çizilir: **yeşil** = oyna, **kırmızı** = at, **sarı** (destede) = desteye tıkla. Çerçeve tıklamayı engellemez ve okey penceresiyle birlikte taşınır. İstemezsen ana penceredeki anahtarla kapat (terminalde `--cerceve-yok`).

### Panelde yazanlar
- **Gerekçe:** etiketin altındaki satır; hangi üçlünün hedeflendiğini söyler. Basit kurallarla yazılır, asıl kararı simülasyon verir.
- **Altın / Gümüş+ çubukları:** oyunun 400+ ve **300 ve üstü (altın dahil)** puanla bitme olasılığı. Oyunun başlarında olduğundan düşük görünür, çünkü simülasyon devamını basit oynar. Son 7 kartta kesindir.
- **BİTİR (bitirebilirsin):** ulaşılabilecek bir sonraki eşik (300 ya da 400) kalmadığında çıkar. Örneğin 320 puandasın ve 400 artık mümkün değil. Devam etmek istersen hamle yine yazar.
- **İstenen kartlar:** destede kalanlardan, gelirse en çok işe yarayacak en iyi 3 kart. `5M 6M 7M +90` tamamladığı üçlü, `A %4→%16` altın, `G %51→%86` gümüş+ şansının nasıl değişeceği. `hazırlık`: hemen üçlü yapmaz ama şansı artırır.
- **Sıradaki kart işe yarar: %X:** gelecek kartın (ya da üçlüden sonraki 3 kartın) eldekinden daha iyi bir üçlü tamamlama ihtimali.
- **Kart tablosu:** soluk = çıktı, beyaz çerçeveli = sahada, **yeşil çerçeveli = istenen**, renkli = destede.
- **Bugün:** bugünkü oyunların özeti. Erken bitirilenler ortalamaya girmez, sandık sayısına girer.
- **Oyun bitince:** "En fazla 410 alınabilirdi, sen 370 aldın". Bu, kart sırası baştan bilinseydi alınacak puandır; ona her zaman ulaşılamaz.
- **F6 kompakt:** tek satırlık küçük panel.
- Panelde bir hata olursa aynı pencere eski sade görünüme döner, öneriler sürer.

### Modlar (F7)
| Mod | Altın (400+) | 300+ | Ne zaman |
|---|---|---|---|
| **Dengeli** (varsayılan) | %11,0 | %72,7 | Altın hedefliyorsan |
| **Güvenli** | %10,6 | %74,1 | En az gümüşü garantilemek istiyorsan |

Ayrı bir "altın modu" yok: altına daha çok ağırlık vermek (3000/120) denendi, altını belirgin artırmadı ama 300+ oranını 2,6 puan düşürdü. Dengeli zaten altın için en iyi ayara çok yakın.

### Okey penceresi kapanınca
Program 2 saniyede bir bakar, oyunu unutmaz; pencere dönünce sürer. 10 dakika sonra "DURAKLATILDI" yazar.

### Hızlı solver
- Her hamlede 6400 olası devam denenir, destede 7 kart kalınca kesin hesap yapılır. Öneri çoğunlukla 0,1-0,3 saniyede gelir.
- Solver dosyası değişince ilk açılışta bir kez yaklaşık 10 saniye hazırlık yapılır; bu sırada `HESAPLANIYOR...` yazar.
- numba kurulu değilse program eski, saf Python hesabıyla çalışmaya devam eder.

### Puan denetimi ve hızlı oynama
- Program oyundaki **Puan** kutusunu da okur. Kendi hesabından farklıysa 2 saniye sonra oyundaki puanı esas alır ve "Puan düzeltildi" yazar.
- Kart geldiği anda oynasan da program onu hesaba katar ("Hızlı oynanan kart hesaba katıldı: 6M"). Yine de öneriyi beklemek daha iyi.
- Sayaç yanlış okunursa oyun artık sıfırlanmaz. Yeni oyun için ikinci bir kanıt aranır (çıkmış kartın geri gelmesi, sahanın tamamen değişmesi ya da puanın sıfırlanması). Yeni oyun algılanmazsa F9'a bas.

## Oyun kaydı
Her oyun kendiliğinden `oyun_kaydi.csv`'ye yazılır: puan, hamle ve uyarı sayısı, tamamlanıp tamamlanmadığı, kullanılan çözücü sürümü. `oyun_kayitlari\` altında oyun başına ayrıntılı günlük durur (saha, öneri, yapılan hamle, beklenen puan).
- Özet ve simülasyonla karşılaştırma: `python ozet_oyunlar.py`
- Puan, oyundaki Puan kutusuyla denetlenir; kutu okunamazsa programın hesabıdır. Ayrıntılı günlükte ikisi de yazar.
- **Erken bitirilen** oyunlar (destede kart varken yeni oyuna geçmek ya da "bitirebilirsin" derken durdurmak) `erken` diye işaretlenir: ortalamaya girmez, sandık sayımına girer.
- F9/F10 ile yarıda kesilen diğer oyunlar "hayir" diye işaretlenir, ikisine de girmez.
- Oyun, son görünüm 5 sn sabit kalınca ya da yeni oyun başlayınca kaydedilir.
- `en_yuksek`: o kart sırasıyla alınabilecek en yüksek puan. Program oyunun ortasında açıldıysa ya da kart kaçtıysa "sira eksik" yazar.
- `supheli\` klasörü: programın emin olamadığı kart/sayaç görüntüleri (en çok 200). Okuma hatası olursa bana bunları göster.
- Deneme (`--demo`) oyunları ayrı dosyaya yazılır: `oyun_kaydi_demo.csv`.

## Sorun olursa
- **"Okey penceresi bulunamadı":** Okey penceresi açık, tamamı ekranda ve önü açık olmalı; görününce kendisi devam eder (arama en sık saniyede bir). Sürüyorsa `python helper.py --sabit` kalibrasyondaki sabit konumu kullanır (pencere 07:48'deki yerinde olmalı). Kalıcı çözüm: Kalibrasyon.
- **F8/F9/F10 çalışmıyor:** Oyun yönetici olarak çalışıyorsa terminali de "Yönetici olarak çalıştır" ile aç.
- **Pencere oyunun arkasında kalıyor:** Oyun tam ekrandadır, pencere moduna al.
- **"Slot 3 tanınmadı":** Fare ya da başka pencere kartın üstünde olabilir. Sürüyorsa Kalibrasyon > Kartlar.
- **Boş slot kart sanılıyor veya kart boş sanılıyor:** Kalibrasyon > Kartlar adımında o kartın düğmesine bas, "Yer boş"u ya da doğru sayıyı seç.
- **"Kalan kart tutmuyor":** Bir kart kaçırılmış ya da program oyunun ortasında açılmış olabilir. Öneriler yaklaşık olur; yeni oyunda F9'a bas.
- **Puan, oyundakinden farklı:** Aynı şekilde, bir hamle kaçmıştır. Altın hedefi puana bağlı olduğu için öneriler etkilenir.
- **Her şey yanlış okunuyor:** Oyunun arayüz boyutu değişmiş olabilir. Kalibrasyonu yeniden yap.
