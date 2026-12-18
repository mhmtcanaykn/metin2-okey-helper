# Okey Yardımcısı: Kurulum

Tek dosyalık program. Python ya da başka bir şey kurman gerekmez. Windows 10/11 (64 bit) gerekir.

Program **yalnızca ekranı okur ve öneri gösterir**. Oyuna tıklama ya da tuş göndermez; kartlara sen tıklarsın.

## 1) Dosyayı yerleştir
1. `OkeyYardimcisi.exe` için boş bir klasör aç, örneğin `Belgeler\Okey`.
2. Dosyayı oraya koy ve çift tıkla.
3. İlk açılış 10-20 saniye sürebilir. Solver satırında "Hazırlanıyor" yazarken bekle; sonraki açılışlar daha hızlıdır.

Program yanına `OkeyVerileri` klasörü açar. Ayarların, kalibrasyonun ve oyun kayıtların oradadır; silersen sıfırdan başlar.

## 2) Windows ya da antivirüs uyarı verirse
- **"Windows kişisel bilgisayarınızı korudu":** Program imzasız olduğu için çıkar. Dosyayı sana veren kişiye güveniyorsan "Ek bilgi" > "Yine de çalıştır".
- **Antivirüs dosyayı siler ya da karantinaya alırsa:** Tek dosyaya paketlenmiş Python programlarında yanlış alarm sık görülür. Ama her uyarı yanlış alarm değildir: dosyayı yalnızca doğrudan tanıdığın kişiden aldıysan karantinadan çıkar ve **yalnızca bu dosyaya** izin ver. Antivirüsü tamamen kapatma. Emin değilsen çalıştırma.

## 3) Yönetici olarak çalıştırma
Metin2 yönetici olarak çalışıyorsa F6/F7/F9/F10 kısayolları oyun öndeyken programa ulaşmaz.
- Kısayollar çalışmıyorsa programı kapat, dosyaya sağ tıkla, **"Yönetici olarak çalıştır"** de.
- İstemezsen gerek yok: aynı işlerin hepsi ana penceredeki düğmelerle de yapılır.

## 4) İlk kontrol
1. Oyunu **pencere modunda** aç (tam ekranda panel oyunun arkasında kalır).
2. Okey penceresini aç, önünde başka pencere olmasın.
3. Ana penceredeki "Okey penceresi" satırına bak:
   - **Bulundu:** Hazır kalibrasyon sende de tutuyor. 5. adıma geç.
   - **Bulunamadı:** 10 saniye sonra da böyleyse **Kalibrasyon** yap (aşağıda).

Oyun açmadan görmek için: **Deneme oyunu**.

## Kalibrasyon (bir kez, birkaç dakika)
Desteye tıkla, 5 kart açık dursun. Sonra ana pencerede **Kalibrasyon**:
1. **Hazırlık:** "Ekran görüntüsü al"a bas ve 3 saniye içinde fareyi kartların üstünden çek.
2. **Konumlar:** Pencere kendiliğinden bulunmazsa görüntüde ortadaki kartın üstüne tıkla, sonra soldaki ilk kartı ve sağdaki son kartı çevrele. Yeşil kutular kartların, sayacın, puanın ve destenin üstüne oturmalı. Kayan varsa adına basıp yeniden çevrele.
3. **Kartlar:** Altında `?` yazan ya da yanlış okunan kartın düğmesine bas, doğru sayıyı seç. Sayacı da aynı şekilde öğret. Oyunda yeni kart açıp "Yeni görüntü al"a bas; "Eksik kart sayısı: yok" yazana kadar tekrarla. 8 sayının birer kez görülmesi yeter, rengi program kendisi okur.
4. **Kontrol:** Okunanlar doğruysa **Kaydet**.

Yarım bırakıp kaydedebilirsin; sonra "Kalibrasyon"a basınca kaldığı yerden eksikleri tamamlarsın. Oyunun arayüz boyutu değişirse yeniden yap.

## 5) Oynarken
1. **Başlat**'a bas, açılan paneli kartları kapatmayacak bir yere sürükle.
2. Oyuna **baştan** başla.
3. Panelde yazanı uygula: **OYNA** = bu üç karta sol tıkla, **AT** = bu karta sağ tıkla, **DESTEYE TIKLA** = kart aç, **✓ ATILDI** = bekle, tekrar tıklama, **BİTİR** = devam etmek sandığı değiştirmez.

Kısayollar: F6 kompakt panel, F7 mod, F9 yeni oyun/sıfırla, F10 durdur.

## Sorun olursa
| Belirti | Çözüm |
|---|---|
| Hiç açılmıyor | Klasöre yazma izni olmayabilir; dosyayı `Belgeler` altına taşı. Antivirüs karantinasına bak |
| "Okey Yardımcısı zaten açık" | Açık olan pencereyi görev çubuğunda bul. Yoksa Görev Yöneticisi'nden `OkeyYardimcisi.exe`'yi kapat |
| Solver satırında "yavaş hesap" | Program çalışır ama öneriler gecikir ve biraz zayıftır. Klasörü başka yere taşıyıp yeniden dene |
| Panel oyunun arkasında | Oyunu pencere moduna al |
| Kartlar yanlış okunuyor | Kalibrasyonu yeniden yap |
| "Beklenmeyen hata" | `OkeyVerileri\hata.txt` dosyasını programı veren kişiye gönder |

Kaldırmak için klasörü silmen yeterli.
