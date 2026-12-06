# Geliştirme Planı

Son güncelleme: 16.11.2026

**Varsayım:** Teslim Ocak 2027 ortası, yani yaklaşık 8 hafta var. Tarih farklıysa haftalar kaydırılır, sıra değişmez.

**Plan mantığı:** Her faz çalışan ve ölçülebilen bir çıktıyla biter. Bitiş ölçütü sağlanmadan sonraki faza geçilmez. Faz 2'nin sonunda projenin ana iddiası için bir karar kapısı var.

## Özet

| Faz | Hafta | İş | Çıktı |
|---|---|---|---|
| 0 | 16–17 Kas | İskelet ve kararlar | Repo yapısı, kayıt formatı, sınıf eşlemesi |
| 1 | 16–22 Kas | CARLA kayıt + VPI arayüzü | Tünel senaryosu kaydı, oynatıcı |
| 2 | 23–29 Kas | Profilleme + erken test | Süre/boyut/mAP tabloları, **karar kapısı** |
| 3 | 30 Kas–6 Ara | Go proxy + gRPC | M1/M3 uçtan uca demo |
| 4 | 7–13 Ara | netem trace + karar motoru | Ağa göre M1↔M3 geçişi |
| 5 | 14–20 Ara | Kırpıntı seçici, M2 | Sürekli r seçimi |
| 6 | 21–27 Ara | V2V relay | Tünelde relay yolu |
| 7 | 28 Ara–10 Oca | Deneyler ve rapor | Grafikler, bitirme raporu |

## Faz 0: İskelet ve kararlar (1–2 gün)

Sonradan değiştirmesi pahalı olan kararlar burada sabitlenir.

- **Dizin yapısı:** `recorder/` (CARLA kayıt), `vpi/` (sensör arayüzü), `models/` (Python model servisleri), `proxy/` (Go, araç tarafı), `mec/` (Go, MEC alıcı), `proto/`, `netem/` (trace ve betikler), `experiments/` (deney koşucu, analiz), `data/` (git dışı).
- **Kayıt formatı:**
  - `data/recordings/<senaryo>/meta.json`: harita, FPS, çözünürlük, FOV, seed, CARLA sürümü
  - `ego/rgb/000000.png`: kayıpsız PNG. JPEG baseline'ı ham kareden sıkıştırılacağı için kayıt kayıpsız olmalı.
  - `ego/labels/000000.json`: kutular (sınıf, x1, y1, x2, y2, actor_id, görünen piksel sayısı)
  - `poses.csv`: kare no, zaman, ego ve relay konumu/yaw/hız, tünelde mi
- **Kayıt parametreleri:** 1280×720, 20 FPS, senkron mod, sabit seed. Deneyler 10 FPS'e seyreltilerek koşulur (D = 100 ms ile uyumlu).
- **Ground-truth yöntemi:** RGB ile aynı konumda instance segmentation kamerası. 2B kutular maskeden çıkarılır, böylece örtülen ve görünmeyen nesneler kendiliğinden elenir. Çok küçük nesneler (ör. < 100 piksel) atılır.
- **Sınıf eşlemesi (CARLA → COCO):** yaya → person, araba → car, kamyon → truck, otobüs → bus, motosiklet → motorcycle, bisiklet → bicycle. mAP yalnızca bu sınıflar üzerinden hesaplanır.
- **Relay aracın kamerası kaydedilmez,** yalnızca konumu kaydedilir.

**Bitiş ölçütü:** Dizinler ve git deposu hazır, bu kararlar onaylı.

## Faz 1: CARLA kayıt betiği + VPI arayüzü (Hafta 1)

- Town03_Opt katmanlı yükleme, senkron mod, Traffic Manager sabit seed.
- Tünelden geçen sabit ego rotası. Relay araç egonun önünde gider, ego tüneldeyken çıkışta olur.
- Trafik ve yaya eklenir (VRAM izin verdiği kadar).
- RGB + instance segmentation karelerinin kare numarasıyla eşlenerek diske yazılması.
- Etiket doğrulama betiği: kutuları kare üstüne çizip video/görsel üretir.
- VPI benzeri arayüz: `CameraStream`, `PoseStream`. Kayıttan gerçek zaman hızında ya da olabildiğince hızlı oynatır.

**Bitiş ölçütü:** Tünel geçişini içeren en az 2 dakikalık kayıt. Rastgele 50 karede kutular gözle doğru. Oynatıcı kareleri hedef FPS'te veriyor.

## Faz 2: Profilleme ve erken test (Hafta 2)

- YOLO n (CPU) ve x (GPU) için kare başına süre: ortalama ve %95.
- Tam karede n ve x için mAP@0.5.
- Ağır modelin süresi ve doğruluğu: tam kare ile kırpıntı karşılaştırması.
- Kırpıntı boyutu S(r): r'ye karşı bayt.
- **Erken test:** bayt/kare – mAP eğrisi. Bir yanda JPEG kalite ve çözünürlük taraması (tam kare, ağır model), diğer yanda basit bir cascade + crop prototipi.
- Hafif modelin tamamen kaçırdığı nesnelerin oranı (M2 için tavan).

**Karar kapısı:**
- x modeli n'den belirgin iyi değilse: kayıt kalitesi/çözünürlüğü yükseltilir ya da model çifti değiştirilir.
- Crop yöntemi aynı baytta JPEG'i geçemiyorsa: (a) kırpıntı yüksek kalite + arka plan düşük kalite gönderimi denenir, (b) iddia "gecikme bütçesine uyum ve deadline ihlali" eksenine kaydırılır.
- T_hafif bütçenin yarısını aşıyorsa: giriş çözünürlüğü düşürülür ya da D yeniden belirlenir.

**Bitiş ölçütü:** Tablolar ve eğri hazır, yukarıdaki üç soruya sayıyla cevap verilmiş.

## Faz 3: Go proxy + gRPC, M1/M3 (Hafta 3)

- Protobuf şeması: kare/kırpıntı mesajı, tespit sonucu, çıkarım mesajı.
- Python model servisleri (hafif ve ağır) gRPC sunucusu olarak.
- Go proxy (araç) ve Go MEC alıcı. Ego ve MEC ayrı konteynerlerde.
- Her kare için zaman damgaları ve bayt sayacı log'u (CSV).

**Bitiş ölçütü:** Kayıt baştan sona M1 ve M3 modlarında koşuyor. Uçtan uca gecikme ve bayt/kare log'lanıyor. **İlk demo.**

## Faz 4: netem trace + kural tabanlı karar motoru (Hafta 4)

- Konuma bağlı trace formatı (bant genişliği, gecikme, kayıp) ve oynatıcı.
- Pasif ölçüm: RTT ve throughput, EWMA.
- Z-skoru ile ani düşüş tespiti, histerezis.
- Gecikme modeli ile karar. Bu fazda yalnızca M1 ve M3 arasında.

**Bitiş ölçütü:** Tünel trace'inde sistem kendiliğinden M3'e geçip çıkışta geri dönüyor. Tepki süresi ve mod geçiş sayısı ölçülüyor.

## Faz 5: Kırpıntı seçici ve M2 (Hafta 5)

- Düşük güvenli ve küçük nesnelerden kırpıntı seçimi, kutu genişletme, çakışanları birleştirme.
- Bayt bütçesine göre kırpıntı önceliklendirme (r'yi sürekli ayarlamak için).
- Yerel ve MEC sonuçlarının birleştirilmesi (NMS).

**Bitiş ölçütü:** Bant genişliği taramasında r kademeli değişiyor. M2, ara bant genişliklerinde M1 ve M3'ten daha iyi mAP/deadline dengesi veriyor.

## Faz 6: V2V relay (Hafta 6)

- Relay konteyneri ve sidelink için ayrı netem bağlantısı.
- Beacon mesajı: relay aracın uplink kalitesi. Tek relay, en iyi komşu seçimi.
- B_relay = min(B_sidelink, relay'in boş uplink'i) ile yol seçimi.
- Uçtan uca şifreleme: hazır kütüphane (AES-GCM), ön paylaşımlı anahtar.

**Bitiş ölçütü:** Tünel senaryosunda relay açıkken MEC'e veri gidiyor, relay kapalı baseline'a göre mAP farkı ölçülüyor.

## Faz 7: Deneyler ve rapor (Hafta 7–8)

- Tek komutla deney koşucu: senaryo × yöntem × tekrar.
- 4 senaryo, 5 baseline + önerilen sistem, 6 metrik.
- Grafikler, sınırlılıklar bölümü, bitirme raporu ve sunum.

**Bitiş ölçütü:** Tüm grafikler betikten yeniden üretilebiliyor.

## Kapsam ve kesme sırası

Zaman daralırsa şu sırayla kesilir:

1. RL ajanı: baştan kapsam dışı, "gelecek çalışma".
2. CARLA V2X sensörü: relay erişilebilirliği konum/mesafe kuralıyla belirlenir.
3. Yoğun kent senaryosu: bant genişliği taraması ve tünel yeterli.
4. Şifreleme: yalnızca tasarımda anlatılır.
5. Relay: en son çare. Kesilirse proje "adaptif split computing" olarak tek katkıyla savunulur.

Kesilmeyecek çekirdek: Faz 1–5 ve Faz 7.

## Açık riskler

- Ana iddianın (crop > JPEG) tutmaması → Faz 2 karar kapısı.
- CARLA Low kalite görüntüde modeller arası farkın küçük çıkması → Faz 2.
- Hafif modelin kaçırdığı nesneler M2'ye tavan koyar → ölçülüp raporlanır.
- Relay sonuçları trace varsayımlarına bağlı → sınırlılık olarak yazılır.
- Literatür: bölge tabanlı aktarım çalışmaları (ör. DDS, Elf) rapora eklenip fark açıklanmalı.
