# Teknik Rapor

← [README](../README.md)

Bu belge çözücünün nasıl geliştirildiğini, hangi yöntemlerin denendiğini ve ölçümlerin nasıl yapıldığını anlatır. Tüm oranlar simülasyondur (16 Aralık 2026).

## 1. Oyun ve hedef

| Kural | Değer |
|---|---|
| Deste | 24 kart: 1–8 × mavi, kırmızı, sarı; joker yok |
| Saha | En fazla 5 kart; boşluklar desteye tıklanınca dolar |
| Puanlar | Aynı sayı 20–90 · aynı renk dizi 50–100 · karışık dizi 10–60 |
| Sandık | < 300 bronz · 300–399 gümüş · 400+ altın |

Hedef ortalama puanı değil, **altın sandık oranını** (ikincil olarak 300+ oranını) en yükseğe çıkarmaktır.

## 2. Ölçüm yöntemi

- **Simülasyon:** Kurallar koda yazıldı; çözücü binlerce oyunu kendi kendine oynar.
- **Eşleştirilmiş test:** Karşılaştırılan iki ayar aynı karıştırılmış destelerle oynar (aynı seed). Fark şanstan değil ayardan gelir.
- **Ayrık doğrulama:** Parametre aramasında kullanılan desteler, son karar için kullanılmaz (seed 42 ve seed 7 doğrulama için ayrıldı).
- **Örneklem:** Karar için 10.000–20.000 oyun. Bir fark, standart hatanın birkaç katıysa gerçek kabul edildi.

## 3. Sürümler

![Gelişim](img/gelisim.png)

| Sürüm | Altın | Ne değişti |
|---|---|---|
| İlk solver | %2,9 | Basit Monte Carlo (30 simülasyon) |
| MC + plan | %6,7 | Daha iyi hızlı oyun kuralı, plan bazlı kart değeri |
| Eşik bonusu | %8,8 | 300 ve 400 eşiklerine ek değer |
| Ağırlık ×2 | %9,2 | Altın ağırlığı 600 → 1200 |
| 400 simülasyon | %10,97 | 120 → 400 simülasyon |
| 1.600 simülasyon | %11,38 | |
| **6.400 + son 7 kart** | **%11,51** | Hızlı motor (numba), son 7 kart kesin hesap · canlı sürüm |

Üst sınırlar: Desteyi önceden bilen hayali oyuncu **%27,3** alır (ortalama 374) ama kartları bilmeden ulaşılamaz. 50.000 simülasyonla yapılan tavan ölçümü %11,5'i aşmadı; kusursuz oyun için kaba tahmin **%12–13**.

## 4. Simülasyon sayısı

![Simülasyon](img/simulasyon.png)

| Simülasyon | Altın | 400'e göre fark |
|---|---|---|
| 120 | %9,81 | −1,16 ± 0,16 |
| 400 | %10,97 | — |
| 1.600 | %11,38 | +0,41 ± 0,13 |
| 3.200 | %11,28 | |
| 6.400 | %11,41 | |
| 12.800 | %11,38 | |

Kesin hesaplanan kart sayısı: son 6 kart +0,03, son 7 kart +0,09 ± 0,03 (küçük ama gerçek).

## 5. Denenen ve elenen yöntemler

![Yöntemler](img/yontemler.png)

| Yöntem | Sonuç | Karar |
|---|---|---|
| Eşik bonusu | +2,10 | Kullanılıyor |
| Daha fazla simülasyon | +1,16 / +0,54 | Kullanılıyor |
| Son 7 kart kesin hesap | +0,09 | Kullanılıyor |
| CEM (kuralı altına göre ayarlama) | −0,7 / −1,6 | Elendi: tek başına iyi, Monte Carlo içinde tahminleri bozuyor |
| 400'e ulaşılabilirlik kuralı | −0,9 | Elendi |
| İç içe Monte Carlo | −1,03 ± 0,47, 30 kat yavaş | Elendi |
| Altın modu (3000/120) | +0,12 altın, −2,6 gümüş+ | Elendi |
| Yalnızca ortalama puan | −2,83 | Elendi (eşiklerin önemini gösteriyor) |

Denenmeyenler: Monte Carlo açıkken CEM, ISMCTS. Tavan ölçümüne göre beklenen kazanç ≤ 1 puan.

## 6. Risk modları

![Risk modları](img/risk_modlari.png)

| Ağırlık (altın/gümüş) | Altın | 300+ |
|---|---|---|
| **1200/120 (Dengeli)** | %10,97 | %72,66 |
| **1200/400 (Güvenli)** | %10,57 | %74,13 |
| 600/80 | %10,83 | %73,28 |
| 3000/120 | %11,09 | %70,10 |
| 1200/0 | %11,07 | %66,75 |
| 0/0 (yalnızca ortalama) | %8,13 | %71,48 |

<sub>20.000 oyun, 400 simülasyon. 6.400 simülasyonla tekrarında (9.000 oyun) Güvenli: altın −0,79 ± 0,14, 300+ +1,17 ± 0,28.</sub>

## 7. Olasılık hesapları

Her oyunun bağımsız ve altın olasılığının p = 0,115 olduğu varsayımıyla, n oyundaki altın sayısı Binom(n, p) dağılımına uyar.

![Altın dağılımı](img/altin_dagilimi.png)

| Soru | Değer | Hesap |
|---|---|---|
| 300 oyunda beklenen altın | 34,5 | n·p |
| Standart sapma | 5,5 | √(n·p·(1−p)) |
| %90 aralık | 26–44 | Binom yüzdelikleri |
| En az 30 altın | %81,6 | 1 − P(X ≤ 29) |
| En az 40 altın | %18,2 | 1 − P(X ≤ 39) |
| İlk 10 oyunda ≥ 1 altın | %70,5 | 1 − 0,885¹⁰ |
| İlk 20 oyunda ≥ 1 altın | %91,3 | 1 − 0,885²⁰ |
| 300 oyunda oran hata payı | ± 1,8 puan | √(p(1−p)/n) |
| 20 oyunluk ortalamanın hata payı | ± 11 puan | σ ≈ 50 → 50/√20 |

## 8. Gerçek oyunda bulunan hatalar

| Hata | Belirti | Çözüm |
|---|---|---|
| Sayaç "13"ü "19" okuyordu | Oyunun ortasında sahte "yeni oyun", kartlar sıfırlanıyor | Eksik rakamlar öğretildi; sayaç tek başına oyunu sıfırlayamıyor |
| Hızlı oynanan kart kaçırılıyordu | Puan 100 eksik, takip bozuluyor | Kısa görünen kart geri bulunuyor; oyundaki puan kutusu okunuyor |

## 9. Sözlük

| Terim | Anlamı |
|---|---|
| Monte Carlo | Olasılığı, çok sayıda rastgele deneme yapıp sayarak tahmin etmek |
| sims | Hamle başına simüle edilen olası gelecek sayısı |
| dp5 / dp7 | Son 5 / 7 kartın kesin (dinamik programlama) hesabı |
| Oracle | Desteyi önceden bilen hayali oyuncu; ulaşılamaz üst sınır |
| CEM | Parametreleri otomatik arayan optimizasyon yöntemi |
| Seed | Aynı karıştırılmış desteleri yeniden üretmeye yarayan sayı |
| 300+ | Gümüş veya altın (300 ve üstü puan) |
