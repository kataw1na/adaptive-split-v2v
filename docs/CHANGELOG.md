# CHANGELOG

Terminalde girilen komutların, yapılan işlemlerin ve sonuçlarının günlüğü. En yeni kayıt en üstte.

Kurallar:
- Komutlar her zaman `~/bitirme` kökünden çalıştırılır.
- Dosya adları ve teknik terimler İngilizce (smoke test, ground-truth, baseline, trace, crop), açıklamalar Türkçe.
- Ölçüm/analiz betikleri, ilk kez çalışan betikler, hatalar ve kaynak ölçümleri çıktılarıyla yazılır. Rutin adımlar (dosya işlemleri, git, kurulum, CARLA aç/kapa) kısa not olarak geçer.

---

## 06.12.2026

### Durum

- Takvim: Plana göre ~2 hafta gerideyiz. Planda bugün Faz 3 (Go proxy + gRPC) bitiyor olmalıydı, biz Faz 1'in sonundayız. Teslime ~5 hafta var, plan yeniden düzenlenecek.

### Git: Faz 1 kodunun gönderilmesi

- Faz 0'dan beri eklenen dosyalar commit'lenip push edildi: `recorder/carla_utils.py`, `recorder/find_tunnel.py`, `recorder/peek_road.py`, `recorder/record_tunnel.py`, `docs/CHANGELOG.md`, `docs/gelistirme-plani.md`.
- `CHANGELOG.md` ve `gelistirme-plani.md` artık depoda `docs/` altında da tutuluyor. Asıl kopyalar Claude projesinde, depodakiler her güncellemede yeniden kopyalanır.
- Faz 1 henüz bitmediği için etiket atılmadı.

### Faz 1'de kalan işler

1. `tunnel_s1` kaydından 5 karenin kontrolü (471, 516, 702, 914, 1100)
2. `recorder/make_labels.py`: instance segmentation'dan 2B kutular + etiket doğrulama görselleri
3. Kalan 4 geçiş (`--seed 2..5`, `--after 40`)
4. VPI benzeri arayüz (`vpi/`): `CameraStream`, `PoseStream`

---

## 30.11.2026 (Faz 1 devam)

### Durum ve kararlar

- Takvim: Plana göre ~1,5 hafta gerideyiz (Faz 1 22.11'de, Faz 2 29.11'de bitmeliydi).
- Tünel tavanı kontrolü (s = 10'daki siyahlık gökyüzü mü tavan mı) ayrı adım olarak yapılmadı. Kayıt karelerinden bakılacak, gerekirse tünel giriş sınırı düzeltilecek.
- Kayıt varsayılanları onaylandı: ego hızı 30 km/s, relay araç ~100 m önde, trafik 30 araç + 20 yaya.
- Ego ve relay araç Traffic Manager ile sabit rota (`set_path`) üzerinde sürülür. Böylece önündeki araca çarpmadan doğal takip davranışı olur.
- Etiketler kayıt sırasında değil, sonradan instance segmentation PNG'lerinden çıkarılacak (`recorder/make_labels.py`). Sınıf, semantik etiketten okunur (12 Pedestrian, 13 Rider, 14 Car, 15 Truck, 16 Bus, 18 Motorcycle, 19 Bicycle). Eşikler değişirse yeniden kayıt gerekmez.
- **Trafik ışıkları:** Kayıt boyunca rotadaki yollara ait ışıklar yeşil, diğerleri kırmızı olarak dondurulur. Gerekçe: trafik ışıkları çalışmanın konusu değil, kırmızıda bekleme hem kareleri boşa harcıyor hem ego/relay aralığını bozuyor. Kayıt sonunda ışıklar serbest bırakılır.

### 1.3 Kayıt betiği

Dosyalar: `recorder/carla_utils.py` (güncellendi: sunucuyu bekleyen `connect`, Town03 zaten yüklüyse yeniden yüklemez; artık `sleep 20` gerekmiyor), `recorder/record_tunnel.py`

Rota: tünel girişinden 170 m önce başlar, tünel (162 m), çıkıştan sonra 80 m. Toplam 414 m, 207 nokta. Kavşaklarda en düz devam eden şerit seçilir.

Çıktı: `data/recordings/tunnel_s<seed>/` altında `ego/rgb/*.png`, `ego/inst/*.png`, `poses.csv`, `meta.json`.

**Sürüm 1 (ışık kontrolü yok):**

| Çalıştırma | Kare | Gerçek süre | Disk | Sonuç |
|---|---|---|---|---|
| seed 0, test (`--max-frames 200`) | 200 | 25 s | 0,25 GB | Hatasız |
| seed 1, tam | 350 | 41 s | 0,45 GB | ~150. karede ego durdu, 10 s kuralıyla kesildi |

- Performans: kare başına ~125 ms, ~1,25 MB.
- VRAM (Town03 + 30 araç + 20 yaya + 2 kamera): en yüksek **3860 MiB**.
- Teşhis: ego road 1, lane 2, s = 9, (62,5; −195,9) noktasında 0 km/s. 180. ve 250. kareler: önünde kırmızı ışıkta bekleyen bir trafik aracı var. Ego ışıkları yok sayıyor ama önündeki araç saymıyor.

**Sürüm 2 (`set_route_lights` eklendi):**

- İlk denemede `UnboundLocalError: local variable 'world' referenced before assignment`. Neden: yeni satırlar `main()` içinde `world` tanımlanmadan önceye yapıştırılmış, bir parça da iki kez girmiş (dosya 322 satır). Çözüm: dosyanın tamamı yeniden yapıştırıldı (~290 satır).

```fish
python recorder/record_tunnel.py --seed 1 --force
```

Sonuç:

- Rota 414 m, rotada **2 ışık yeşil**, diğerleri kırmızı. Trafik: 30 araç, 20 yaya.
- **1225 kare, 148 s gerçek süre, 1,85 GB.**
- **Tünel: giriş karesi 511, çıkış karesi 894** → 383 kare, 19,2 s. 162 m ve ~29 km/s ile tutarlı.

| Kareler | Durum |
|---|---|
| 0–510 | Tünel öncesi (25,5 s) |
| 511–893 | Ego tünelde (19,2 s) |
| 894–~1025 | Tünel sonrası, hareketli (~6,5 s) |
| ~1025–1224 | Ego duruyor, 10 s kuralıyla kesildi |

- Relay araç ~300. karede tünele girdi, ~700. karede çıktı. **Ego'nun tünelde kaldığı sürenin yaklaşık yarısında (700–893) relay dışarıda.** V2V relay senaryosu için istenen durum.
- Ego–relay aralığı 67–115 m arasında kaldı (TM hız dalgalanması).
- **Yeni sorun:** Ego tünel çıkışından ~50 m sonra durdu, rota sonuna (çıkış + 80 m) ulaşmadı. O noktada STOP işaretli kavşak var. Çözüm: sonraki geçişlerde `--after 40`.

---

## 16.11.2026 (Faz 1: CARLA kayıt + VPI arayüzü)

### Sabitlenen karar: tünel bölgesi

**Tünel = road 65, s ∈ [28, 190], yaklaşık 162 m, tek parça.** Çıkış sınırında ±5 m belirsizlik var.

- Road 65: 4 şerit. Lane −2 ve −1 bir yönde (artan s: kuzeybatıdan gir, kuzeydoğu köşesini dön, doğu kenarından güneye in), lane 2 ve 3 ters yönde. İki yön arasında kolon sırası var.
- Giriş (s ≈ 28) yaklaşık (194, −195), çıkış (s ≈ 190) yaklaşık (233, −69) noktasında.
- Tünelin ilk ~80 metresi viraj, kalanı düz.

### 1.2 Tünel hipotezini görselle doğrulama

Dosya: `recorder/peek_road.py`. Road 65, lane −1 boyunca 8 noktadan 640×360 kare alır.

Sonuç (kareler `data/tunnel/peek_s*.png`):

| s | Görünen |
|---|---|
| 10 | Açık hava, iki yanda istinat duvarı, tünel ağzı ~15–20 m ileride |
| 30 | Tünel içi, viraj başlangıcı |
| 60 | Tünel içi, viraj |
| 100 | Tünel içi, düzlük, çıkış uzakta görünüyor |
| 135 | Tünel içi (ışın isabeti olmayan bölge de tünel: tek parça) |
| 160 | Tünel içi, çıkış ~25–30 m ileride |
| 196 | Açık hava, iki yanda duvar |
| 215 | Açık hava, kavşak yaklaşımı (STOP ve ok işaretleri) |

- Hipotez doğrulandı. Giriş, ilk ışın isabetiyle (s = 28) uyumlu.
- Tünel içi aydınlık, duvarlar beyaz, ortada kolon sırası var.
- **Açık soru:** s = 10 karesinin üst kısmı siyah, s = 196 ve 215'te mavi gökyüzü. Siyahlık tünel tavanı olabilir (bu durumda tünel s = 10'dan önce başlıyor). Kayıt karelerinden (516. kare) kontrol edilecek.
- **Sonuç:** Tünel 162 m, kısa. Yeterli örnek için birden fazla geçiş (farklı seed) gerekecek.

### 1.1 Tünelin yerini ray cast ile arama

Dosyalar: `recorder/carla_utils.py`, `recorder/find_tunnel.py`

Yöntem: Her 2 m'lik waypoint'ten yukarı doğru ışın (yol üstü 2,5 m → 25 m).

Çıktılar: `data/tunnel/tunnel_waypoints.csv` (7092 waypoint), `data/tunnel/tunnel_map.png`

Sonuç: 446 waypoint üstü kapalı. Etiketler: RailTrack 321, Poles 75, Bridge 32, NONE 16, TrafficLight 2.

| Bölge | road_id | Etiket | Yorum |
|---|---|---|---|
| Batı kenarı | 20, 21, 22, 23 ve küçük komşuları | RailTrack, Poles | Yükseltilmiş metro hattının altı. Tünel değil. |
| Kuzeydoğu köşe, doğu kenarı | 65 | Bridge | Tünel. 32 isabet, 12 m aralıkla (s = 28 ... 196). |
| Orta | 43, 1805 | NONE | Tek şerit, eğimli yol. Bina çıkıntısı. Tünel değil. |

- Haritada z aralığı −0,87 m ile 8,5 m. Tünel yerin altına inmiyor.
- **Yöntemin sınırı:** Tünel tavanının çoğunda çarpışma yüzeyi yok, ışın yalnızca 12 m'de bir gelen yapı elemanlarına çarpıyor. Ray cast adayı buldu, sınırları görsel doğrulama (1.2) verdi.

---

## 16.11.2026 (Faz 0: iskelet ve kararlar) — KAPANDI, etiket: `faz-0`

### Kararlar

- Teslim: Ocak 2027'nin ilk ya da ikinci haftası. Deneyler 3 Ocak'a kadar biter, son hafta rapor.
- Kayıt: 1280×720, 20 FPS, senkron mod, sabit seed, kayıpsız PNG. Deneyler 10 FPS'e seyreltilir.
- Ground-truth: RGB ile aynı konumda instance segmentation kamerası, 2B kutular maskeden.
- Sınıflar: yaya, araba, kamyon, otobüs, motosiklet, bisiklet (COCO karşılıkları).
- Relay aracın kamerası kaydedilmez, yalnızca konumu.
- RL ajanı kapsam dışı (gelecek çalışma).
- Geliştirme bu web oturumunda sürer.

### Kısa notlar (rutin adımlar)

- Eski dizin `~/bitirme-eski` olarak kenara alındı, `~/bitirme` sıfırdan kuruldu. Eskide yalnızca `.venv`, bir test karesi ve `yolov8n.pt` vardı.
- `git init`, `.gitignore` (data/, .venv/, *.pt, runs/, bin/ vb.), README, ilk commit `d2dcec9`, dal `master`.
- GitHub'da özel repo `bitirme` açıldı (`gh repo create`). `--remote` tek tireyle yazıldığı için remote adı `emote=origin` oldu. Düzeltme: `git remote rename "emote=origin" origin`.
- Klasörler: `scripts/`, `recorder/`, `vpi/`, `models/`, `proto/`, `proxy/` (Go, araç), `mec/` (Go), `netem/`, `experiments/`, `docs/`, `data/` (git dışı).
- Python 3.10 ortamı uv ile: `uv venv --python 3.10 .venv`, `uv pip install -r requirements.txt`, sürümler `requirements.lock.txt` içinde. Paketler: carla 0.9.16, ultralytics, numpy, opencv-python, pillow, grpcio, grpcio-tools.
- Ortama girmek: `source ~/bitirme/.venv/bin/activate.fish`, çıkmak: `deactivate`.
- Dosya adları İngilizce yapıldı: `scripts/start_carla.fish`, `scripts/smoke_carla.py`.
- Faz 0 commit'i ve `faz-0` etiketi atıldı.

### CARLA başlatma betiği

Dosya: `scripts/start_carla.fish`. İmaj: `carlasim/carla:0.9.16` (29,4 GB).

```fish
docker run -d --rm --name carla \
    --gpus all --net=host \
    -e NVIDIA_DRIVER_CAPABILITIES=all \
    -v /usr/share/vulkan/icd.d/nvidia_icd.json:/usr/share/vulkan/icd.d/nvidia_icd.json:ro \
    carlasim/carla:0.9.16 \
    bash CarlaUE4.sh -RenderOffScreen -quality-level=Low -nosound
```

**Sorun:** İlk çalıştırmada konteyner başlamadı:
`failed to fulfil mount request: open /usr/lib/libEGL_nvidia.so.615.78.08: no such file or directory`

**Neden:** Sistem güncellemesi NVIDIA sürücüsünü yenilemiş, yeniden başlatılmadığı için eski sürüm aranıyordu.

**Çözüm:** Yeniden başlatma. Sürücü güncellemelerinden sonra tekrar çıkabilir. Yetmezse: `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml; sudo systemctl restart docker`.

Not: CARLA açıkken fanlar tam hızda döner (sunucu sınırsız kare hızında çizim yapıyor). İş bitince `docker stop carla`.

### Smoke test

Dosya: `scripts/smoke_carla.py` (bağlan, Town03_Opt'u katmanlı yükle, 1280×720 bir kare kaydet)

Sonuç: sunucu 0.9.16, harita `Carla/Maps/Town03_Opt`, kare kaydedildi, VRAM 3548 MiB (yalnızca harita + 1 kamera).
