# CHANGELOG

Terminalde girilen komutların, yapılan işlemlerin ve sonuçlarının günlüğü. En yeni kayıt en üstte.

Kurallar:
- Komutlar her zaman `~/bitirme` kökünden çalıştırılır.
- Dosya adları ve teknik terimler İngilizce (smoke test, ground-truth, baseline, trace, crop), açıklamalar Türkçe.
- Ölçüm/analiz betikleri, ilk kez çalışan betikler, hatalar ve kaynak ölçümleri çıktılarıyla yazılır. Rutin adımlar (dosya işlemleri, git, kurulum, CARLA aç/kapa) kısa not olarak geçer.

---

## Hızlı başvuru: deney ortamını açma

Her terminalde önce: `cd ~/bitirme; source .venv/bin/activate.fish`

**1) Ağ (bir kez, bilgisayar yeniden başlayınca tekrar):**
```fish
sudo netem/ns_up.fish        # mec ad alanı (araç 10.10.0.1 <-> MEC 10.10.0.2)
sudo netem/relay_up.fish     # relay ad alanı (Faz 6; sidelink 10.20.0.x, relay-MEC 10.30.0.x)
sudo netem/link.fish off     # önceki denemeden kalan kısıt varsa temizler
```

Güvenlik duvarı izni (**tek seferlik**, 24.12'de eklendi, yeniden başlatınca kalır). Yoksa relay beacon'ları ego'ya ulaşmaz:
```fish
sudo ufw allow in on veth-sl from 10.20.0.2 to 10.20.0.1 port 50080 proto udp
```

**2) Servisler (her biri ayrı terminalde, bu sırayla):**

| Terminal | Servis | Komut | Hazır olunca |
|---|---|---|---|
| T1 | Vehicle (araç, CPU) | `python models/vehicle_server.py` | dinliyor yazısı |
| T2 | Heavy (MEC, GPU) | `sudo ip netns exec mec sudo -u (whoami) env HOME=$HOME (which python) models/mec_server.py` | `Heavy servisi :50052 hazir (cihaz 0, FP16)` |
| T3 | Go MEC alıcı | `sudo ip netns exec mec sudo -u (whoami) env HOME=$HOME bin/mec` | dinliyor yazısı |
| T4 | Relay (yalnızca Faz 6) | `sudo ip netns exec relay sudo -u (whoami) env HOME=$HOME bin/relay` | `relay ... hazir`, sonra `beacon 100: ok=true` |

İkili dosyalar yoksa ya da kod değiştiyse: `go build -o bin/mec ./mec; go build -o bin/relay ./relay; go build -o bin/proxy ./proxy` (deney betikleri proxy'yi kendileri derler).

**3) Deney (T5):** `sudo -v; and scripts/<betik>.fish`
- Faz 4 tünel: `run_faz4_tunnel.fish` (~20 dk) · bant taraması: `run_faz4_sweep.fish` (~30 dk)
- Faz 6 tünel, relay kapalı/açık: `run_faz6_tunnel.fish` (~9 dk)
- **Faz 7, bütün deneyler (gece, 3 tekrar ~8–9 saat, kaldığı yerden devam eder):** önce `go build -o bin/proxy ./proxy`, sonra `sudo systemd-inhibit --what=idle:sleep:handle-lid-switch scripts/run_faz7_all.sh`

**4) Kapatma:** T1–T4'te `Ctrl+C`. İstersen `sudo netem/relay_down.fish; sudo netem/ns_down.fish` (gerekmez, yeniden başlatınca gider).

---

## 24–30.12.2026 (Faz 7a: tekrarlı deneyler) — KAPANDI

Dosyalar: `scripts/run_faz7_all.sh`, `experiments/faz7_table.py`, `proxy/decide.go` + `proxy/main.go` (`-hyst` seçeneği, varsayılan 10 ms: davranış aynı)

Hepsi bütün karelerle (2536), 3 tekrar, toplam 112 çalışma:
- **Tünel:** auto, auto + relay, M1 ½ q70, M1 tam q30, M2 t=0,02 (M3 tek sefer).
- **Bant taraması:** 1, 2, 3, 5, 8, 12, 20 Mbit/s × auto ve üç sabit mod.
- **Histerezis payı:** 0 ve 5 ms, tünel ve 8 Mbit/s (10 ms = auto çalışmaları).

Çıktı `experiments/runs/faz7/`, özet `faz7_table.csv` (ortalama ± standart sapma). Her tekrar tek başına tam bir deney seti, gece yarıda kalırsa biten tekrarlar kullanılabilir. Betik sahte proxy ile denendi (tam tur, hata sonrası devam).

### 7a.1 İlk tam set (3 tekrar, 112 çalışma, histerezis payı 10 ms)

Tünel trace'i (ortalama ± standart sapma):

| Çalışma | mAP | mAP tünel | İhlal % | e2e p95 | KB/kare | Geçiş |
|---|---|---|---|---|---|---|
| M3 (n = 1) | 0,448 | 0,414 | 0,0 | 24 ms | 0,0 | 0 |
| M2 t=0,02 | 0,487 ±0,001 | 0,414 | 9,0 ±0,3 | 101 ms | 6,7 | 0 |
| M1 ½ q70 | 0,555 ±0,000 | 0,414 | 2,0 ±0,0 | 82 ms | 13,6 | 0 |
| M1 tam q30 | 0,587 ±0,000 | 0,414 | 3,3 ±0,1 | 89 ms | 25,8 | 0 |
| auto (10 ms) | 0,590 ±0,001 | 0,414 | **0,5 ±0,1** | 89 ms | 22,6 | 42 |
| auto (5 ms) | 0,593 ±0,001 | 0,414 | 0,6 ±0,1 | 92 ms | 23,6 | 60 |
| auto (0 ms) | **0,598 ±0,002** | 0,414 | 0,7 ±0,1 | 95 ms | 29,0 | 183 |
| auto + relay (10 ms) | 0,602 ±0,009 | 0,446 ±0,039 | 1,1 ±0,3 | 93 ms | 23,9 | 107 |

Bant taraması, bütün kareler: mAP (ihlal %)

| Mbit/s | auto (10 ms) | M1 ½ q70 | M1 tam q30 | M2 t=0,02 |
|---|---|---|---|---|
| 1 | **0,485 (5,2)** | 0,448 (28,0) | 0,448 (22,6) | 0,465 (26,2) |
| 2 | **0,508 (3,9)** | 0,448 (40,0) | 0,448 (40,0) | 0,475 (26,1) |
| 3 | **0,519 (2,8)** | 0,448 (40,0) | 0,448 (40,0) | 0,481 (22,8) |
| 5 | **0,529 (1,6)** | 0,486 (30,5) | 0,448 (40,0) | 0,494 (18,4) |
| 8 | 0,562 (0,4) | **0,611 (0,6)** | 0,448 (40,0) | 0,503 (15,0) |
| 12 | 0,609 (0,3) | **0,612 (0,3)** | 0,579 (16,5) | 0,510 (11,6) |
| 20 | 0,640 ±0,012 (0,5) | 0,611 (0,6) | **0,684 (0,7)** | 0,516 (8,8) |

8 Mbit/s'de histerezis: 10 ms 0,562, 5 ms 0,568, **0 ms 0,603** (ihlal %0,0).

- **1–5 Mbit/s sağlam:** auto en iyi sabitten 0,020–0,038 yüksek mAP, sapma ≤ 0,001; ihlal %1,6–5,2'ye karşı %18–40.
- **Düzeltme:** 4.4'te (600 kare) "20 Mbit/s'de en iyi sabitle eşit" denmişti. Bütün karelerde auto **geride**: 0,640'a karşı 0,684. Neden histerezis payı: tam q30'un tahmini ~90 ms, yukarı geçiş sınırı 85 ms, auto çoğunlukla ½ q70'te kalıyor.
- **Karar: histerezis payı 10 → 0 ms.** 8 Mbit/s'de +0,041, tünelde +0,008 mAP; ihlal tünelde %0,5 → %0,7. Üst üste 3 kare kuralı kalıyor. Bedel: tünelde mod geçişi 42 → 183.
- **Sınırlılık:** pay, sonuçların raporlandığı aynı kayıtlarda seçildi. Raporda belirtilecek; seçim s1–s2, raporlama s3–s5 ayrımıyla log'lardan yeniden hesaplanabilir.
- Tünelde auto ile q30'un mAP'i pratikte aynı (gece ±0,001, ama önceki dört auto çalışması 0,569–0,590 idi). Asıl fark ihlal: %0,5'e karşı %3,3.

### 7a.2 Relay'de kilitlenme hatası

Relay tünel mAP'i ±0,039 oynadı. Kod incelemesinde hata bulundu: relay yolu yeniden açılırken RTT tahmini `max(beacon RTT, eski tahmin)` ile başlıyor (relay tünelden yeni çıkmışken 50–100 ms). Yüksek RTT ile hiçbir gönderim bütçeye sığmıyor → `r_m3`. M3 mesajı yalnızca doğrudan yoldan gittiği için relay'in RTT'si hiç ölçülmüyor → tahmin düzelmiyor (Faz 4'teki M3 kilidinin aynısı). Birim testinde eski kod 300 karede çıkamadı, yenisi 5 karede çıktı. **Log'larla doğrulandı (30.12):**

| Tekrar | Relay RTT tahmini (medyan) | r_m3 | r_m2 | r_½ q70 | mAP tünel | İhlal % |
|---|---|---|---|---|---|---|
| 1 | 61 ms | 417 | 414 | 74 | 0,424 | 1,1 |
| 2 | 62 ms | 603 | 289 | 4 | 0,422 | 0,9 |
| 3 | **32 ms** | 102 | 540 | 264 | **0,491** | 1,4 |

RTT tahmini yüksek kalan iki tekrarda relay seçiliyor ama karelerin çoğu `r_m3` (gönderim yok), kazanç neredeyse sıfır. Tahminin düzgün olduğu tekrarda tünel mAP'i 0,491. 6.4'teki "½ q70 relay'de sığmıyor" hesabı 100 m içindi; araçlar yakınken sığıyor (3. tekrarda 264 kare).

**Düzeltme:** `r_m3`'te çıkarım mesajı relay üzerinden gidiyor (RTT ölçer, kopmayı yakalar); başlangıç RTT'si beacon + 10 ms. Doğrudan yolun davranışı değişmedi, 7a.1'deki relay'siz sonuçlar geçerli. **Relay açık eski sonuçlar (6.4 ve 7a.1) nihai değil.**

### 7a.3 Final set (30.12.2026)

`sudo scripts/run_faz7_all.sh 3 final`: 21 çalışma (~1 sa 40 dk). auto + relay (0 ms, düzeltilmiş) ve 1, 2, 3, 5, 12, 20 Mbit/s'de auto (0 ms). 8 Mbit/s ve tünelin 0 ms sonuçları 7a.1'de var.

**Relay, düzeltilmiş (tünel trace'i, 3 tekrar, histerezis 0 ms):**

| Çalışma | mAP | mAP tünel | İhlal % | e2e ort / p95 | KB/kare | Geçiş |
|---|---|---|---|---|---|---|
| auto (relay kapalı) | 0,598 ±0,002 | 0,414 | 0,7 ±0,1 | 56 / 95 ms | 29,0 | 183 |
| **auto + relay** | **0,631 ±0,003** | **0,501 ±0,007** | 1,7 ±0,3 | 72 / 96 ms | 31,8 | 244 |

- Kilit giderildi, tekrarlar tutarlı. **Relay'in katkısı: tünel mAP'i +0,087 (%21), genel mAP +0,033.** Bedel: ihlal +1 puan, ortalama gecikme +16 ms. İhlal yine de sabit modların hepsinden düşük (tünelde %2,0–9,0).

**Bant taraması, nihai (histerezis 0 ms, 3 tekrar):**

| Mbit/s | auto mAP | auto ihlal % | En iyi sabit | Sabit mAP | Sabit ihlal % |
|---|---|---|---|---|---|
| 1 | **0,486** | **4,7** | M2 | 0,465 | 26,2 |
| 2 | **0,508** | **3,7** | M2 | 0,475 | 26,1 |
| 3 | **0,519** | **2,7** | M2 | 0,481 | 22,8 |
| 5 | **0,530** | **1,6** | M2 | 0,494 | 18,4 |
| 8 | 0,603 ±0,007 | 0,0 | ½ q70 | 0,611 | 0,6 |
| 12 | 0,612 | 0,0 | ½ q70 | 0,612 | 0,3 |
| 20 | 0,685 | 0,1 | tam q30 | 0,684 | 0,7 |

- **20 Mbit/s açığı kapandı** (0,640 → 0,685), 8 Mbit/s'de fark 0,008'e indi.
- **Ana sonuç:** en iyi sabit ayar banda göre değişiyor (M2 → ½ q70 → tam q30). auto hangi bantta olduğunu bilmeden 1–5 Mbit/s'de hepsini geçiyor, 8–20'de en iyisine 0,008 içinde. Yanlış bantta kalan sabit ayar yerel sonuca (0,448) düşüyor.
- **Sabit M1'lerdeki %40 ihlal tavanı** güvenlik kuralından: 5 karelik döngüde 2 zaman aşımı, sonra 3 çevrimdışı kare. Kural olmasa ihlal %100'e yaklaşırdı.
- Düşük bantta ihlal %1,6–4,7 kalıyor, sıfır değil.

**Grafikler:** `experiments/plots.py` → `docs/figs/` (bant_taramasi, tunel_karsilastirma, histerezis; PNG + PDF).

**Kaldığımız yer (30.12):** deneyler bitti. Sırada rapor taslağı. Rapor şablonu olup olmadığı belli değil, cevap gelmezse öneri raporunun düzeni kullanılacak.

---

## 20–24.12.2026 (Faz 6: V2V relay) — KAPANDI, etiket: `faz-6`

### Plan

1. **6.1 Ağ ve trace:** relay araç ayrı ad alanında (`relay`). Sidelink ego 10.20.0.1 ↔ relay 10.20.0.2, relay yukarı bağlantısı relay 10.30.0.1 ↔ MEC 10.30.0.2. Ego'nun relay üzerinden IP yolu yok, iletim uygulama seviyesinde. Trace'e sidelink ve relay yukarı kolonları eklenir.
2. **6.2 Relay servisi (Go):** relay ad alanında ego'dan gelen isteği MEC'e aktarır. Beacon (UDP, sidelink üzerinden): relay'in erişilebilirliği, RTT'si, yukarı hızı.
3. **6.3 Karar motoru:** iki yol (doğrudan, relay) için ayrı tahminci. B_relay = min(sidelink, relay yukarı). Bütçeye sığan en iyi (yol, çalışma noktası) seçilir.
4. **6.4 Deney:** tünel trace'i, relay açık/kapalı.

**Sidelink varsayımı (onaylandı):** mesafe kuralı, tünel içi/dışı fark etmez. ≤ 50 m: 20 Mbit/s; 50–150 m: 20 → 5 Mbit/s (logaritmik); > 150 m: bağlantı yok. Tek yön 3 ms, kayıp %0, iki yön aynı hız. Relay'in yukarı bağlantısı, ego'nunkiyle aynı kuralla relay'in konumundan hesaplanır. Uçtan uca şifreleme yalnızca tasarımda.

### 6.1 Ağ ve trace (21.12.2026)

Dosyalar: `netem/make_trace.py` (güncellendi), `netem/relay_up.fish`, `netem/relay_down.fish`

- Trace'e 10 kolon eklendi: `sl_mbit, sl_delay_ms, sl_loss_pct, d_sl_m, r_up_mbit, r_down_mbit, r_delay_ms, r_loss_pct, r_d_portal_m, r_in_tunnel`. İlk 8 kolon aynı, eski proxy okumaya devam eder.
- Relay'in "tünelde mi" bilgisi: kayıtta kolon yoksa ego'nun rotasında en yakın noktanın bayrağı (relay aynı rotada).
- Betik, doğrudan bağlantısı < 5 Mbit/s olan karelerde relay yolunun hızını (min(sidelink, relay yukarı)) gruplayarak yazar: relay'in kazandırabileceği kare sayısının ön kestirimi.
- Sahte kayıtla denendi (kolonlar, sidelink eğrisi doğru).

`make_trace.py` çıktısı:

| Bölge | Kare |
|---|---|
| iyi | 1074 (%42,4) |
| rampa dışarı | 504 (%19,9) |
| rampa içeri | 251 (%9,9) |
| kapsama yok | 707 (%27,9) |

Doğrudan bağlantısı < 5 Mbit/s olan karelerde relay yolunun hızı (min(sidelink, relay yukarı)):

| Ego durumu | Kare | Yol yok | < 1 Mbit/s | 1–5 | ≥ 5 |
|---|---|---|---|---|---|
| zayıf (rampa) | 520 | 204 | 33 | 23 | 260 |
| kapsama yok | 707 | 8 | 92 | 112 | **495** |

- **Kapsama dışı 707 karenin 495'inde (%70) relay yolu ≥ 5 Mbit/s**, 112'sinde 1–5 Mbit/s. Yalnızca 8'inde hiç yol yok. Relay'in tünel mAP'ini belirgin artırması bekleniyor.
- Zayıf rampa karelerinin 204'ünde yol yok: tünele girerken relay zaten tünelin içinde (~100 m önde).
- `relay_up.fish` ve iki ping sorunsuz.

### 6.2–6.3 Relay servisi ve iki yollu karar motoru (21.12.2026)

Dosyalar: `relay/main.go` (yeni), `proxy/relaypath.go` (yeni), `proxy/main.go`, `proxy/netemu.go`, `experiments/eval_run.py`, `netem/link.fish`, `scripts/run_faz6_tunnel.fish`

- **Relay servisi (Go, `relay` ad alanında):** 10.20.0.2:50070'te `Mec.Offload` sunar, isteği kendi bağlantısıyla MEC'e (10.30.0.2:50060) aktarır. Ego'nun süresi gRPC ile taşınır. Her 100 ms: MEC'e yoklama (150 ms zaman aşımı, RTT EWMA, 2 hatada bağlantı yenileme) ve sidelink üzerinden UDP beacon (10.20.0.1:50080): `ok` (son 300 ms'de MEC'e erişim), `rtt_ms`, `up_mbit`.
- **Relay'in yukarı hızı:** emülasyonda modem bildirimi yerine arayüzün `tc` hızı okunur (varsayım: araç modemi kendi PHY hızını bilir, beacon'a koyar).
- **Proxy (`-relay` ile):** iki yol, her birinin kendi tahmincisi ve karar durumu (histerezis). Relay yolu: beacon taze (< 300 ms) ve `ok` ise kullanılabilir; bant tahmini beacon'daki yukarı hızla sınırlanır (B_relay = min(sidelink ölçümü, relay yukarı)). Her yol bütçeye sığan en iyi noktasını verir, en yüksek mAP'li kazanır, eşitlikte doğrudan yol.
- Relay yolu zaman aşımında `fail()`, iki hatada çevrimdışı; 5 kare sonra beacon iyiyse yeniden açılır (temkinli bant).
- Emülatör: `-relay` verilirse sidelink (veth-sl / veth-slr) ve relay yukarı (veth-ru / veth-rm) koşulları da her karede uygulanır. `link.fish off` bunları da temizler.
- Log: `path, relay_ok, beacon_up_mbit, r_bw_est_mbit, r_rtt_est_ms, r_offline, net_sl_mbit, net_r_up_mbit`. Relay yolundaki planlar `r_` önekiyle. Mod geçişi sayımına yol değişimi de dahil.
- Deney: `tun6_auto` (relay kapalı) ve `tun6_auto_relay`, aynı trace.
- Stub paketlerle `go vet` + `go build` geçti.

**İlk deney (21.12, gece):** derleme ve servisler sorunsuz, iki çalışma tamamlandı. Proxy özetleri: `tun6_auto` 19,82 KB/kare, p95 90,0 ms, ihlal %0,7; `tun6_auto_relay` 22,15 KB/kare, p95 88,1 ms, ihlal %0,6. Değerlendirme adımı `.venv` aktif olmayan terminalde çalıştığı için düştü (`No module named 'torch'`), log'lar duruyor.

**Değerlendirme (24.12):**

| Çalışma | KB/kare | e2e p95 | İhlal | mAP | mAP tünel | tam q30 / ½ q70 payı |
|---|---|---|---|---|---|---|
| tun6_auto | 19,82 | 90,0 ms | %0,7 | 0,569 | 0,414 | %26 / %19 |
| tun6_auto_relay | 22,15 | 88,1 ms | %0,6 | 0,590 | 0,414 | %34 / %11 |

- **Relay hiç kullanılmadı, bu deney relay ölçümü olarak geçersiz.** 2536 karenin hepsinde `relay_ok=false`, beacon hızı 0,00: ego tek bir beacon bile almadı. Karar motorunun relay kısmı henüz sınanmadı. **Neden (doğrulandı):** ana makinede ufw açık, gelen bağlantılar varsayılan olarak engelli. Dinleme testi izinden önce zaman aşımı verdi, `veth-sl` / UDP 50080 izni eklenince beacon geldi. Ping'e izin verildiği için 6.1'deki test bunu yakalamamıştı.
- **Tekrarlar arası oynama:** relay devrede olmadığı için iki çalışma fiilen aynı koşulun tekrarı, ama mAP farkı 0,021. Fark tam q30 / ½ q70 dağılımından: q30, 20 Mbit/s'de karar sınırında. Sonuç: tek çalışmalık ~0,02'lik mAP farkları yorumlanamaz, 7a'da her çalışma en az 3 kez tekrarlanır.

### 6.4 Relay deneyi (24.12.2026, güvenlik duvarı izninden sonra)

| Çalışma | KB/kare | e2e ort / p95 | İhlal | mAP | **mAP tünel** | Çevrimdışı | Mod geçişi |
|---|---|---|---|---|---|---|---|
| Relay kapalı | 19,57 | 54 / 90 ms | %0,7 | 0,581 | 0,414 | %42 | 49 |
| **Relay açık** | 22,46 | 67 / 96 ms | %1,7 | 0,596 | **0,467** | **%9** | 96 |

Relay açık plan dağılımı: ½ q70 %22, tam q30 %23, m2 %7, m3 %4, çevrimdışı %9, r_½ q70 %4, r_m2 %27, r_m3 %6. T4: 594 istek iletildi; relay tünelin içindeyken `ok=false` (yukarı 0,10 Mbit/s), çıkınca `ok=true`, 20 Mbit/s.

- **Tünel mAP'i 0,414 → 0,467 (+0,053, %13).** Relay kapalıyken bütün çalışmalarda tünel mAP'i 0,414 (yerel sonuç), yani bu taban oynamıyor. Relay açık değer tek çalışma, 7a'da tekrarlanacak.
- Genel mAP farkı (+0,015) tekrarlar arası oynama (~0,02) içinde, yorumlanmaz.
- **Bedel:** ihlal %0,7 → %1,7, ortalama gecikme +13 ms, mod geçişi iki kat. Fazladan ihlallerin hangi yoldan geldiği henüz ayrıştırılmadı.
- **Neden daha fazla değil:** relay yolunda çoğunlukla M2 seçildi, 0,467 M2'nin tüneldeki sınırına (Faz 3: 0,468) denk. ½ q70 tünelde 0,556 verirdi ama kabaca sığmıyor (hesap, ölçüm değil): relay isteğin tamamını alıp sonra ilettiği için veri iki kez gönderiliyor. 100 m'de 26 KB → sidelink 10 Mbit/s ~21 ms + relay yukarı 20 Mbit/s ~10 ms + RTT ~26 ms + araç ~25 ms + ağır ~17 ms ≈ 99 ms > 95.
- Gelecek çalışma: isteği parça parça (akış halinde) iletmek ikinci gönderimi örtüştürür, ~10 ms kazandırabilir.
- **Faz 6 bitiş ölçütü sağlandı:** relay açık/kapalı mAP ve ihlal farkı ölçüldü.

---

## 07–18.12.2026 (Faz 4: ağ emülasyonu + karar motoru) — KAPANDI, etiket: `faz-4`

### Plan

1. **4.1 Ağ düzeni:** Araç bu makinede, MEC ayrı bir Linux ağ ad alanında (`mec`). Aralarında sanal kablo (veth): araç 10.10.0.1, MEC 10.10.0.2. Koşullar `tc netem` ile, iki yön ayrı.
2. **4.2 Trace:** Ego konumuna göre bant genişliği/gecikme/kayıp. Tünele yaklaşırken düşüş, içeride kapsama yok, çıkışta toparlanma. Ayrıca sabit bant taraması.
3. **4.3 Karar motoru (Go):** pasif ölçüm (gönderim süresinden throughput, RTT), EWMA, Z-skoru, histerezis. Çalışma noktaları Faz 2 zarfı, süreler Faz 3 ölçümleri.
4. **4.4 Deneyler:** sabit modlar vs adaptif, bant taraması ve tünel geçişi.

**Karar: Docker yerine ağ ad alanı (network namespace).** Docker konteynerleri ağ yalıtımını zaten ağ ad alanıyla yapıyor. Netem aynı çekirdek mekanizmasıyla çalışıyor, ölçülen ağ davranışı aynı. Ad alanı daha hafif, GPU erişimi ek ayar gerektirmiyor, kurulum birkaç satır. Raporda "her düğüm ayrı ağ ad alanında" diye anlatılır, Docker ile paketleme ileri çalışma.

**Takvim (17.12):** Proje teslimi 4–15 Ocak, finaller 4 Ocak'ta başlıyor. Asıl iş 3 Ocak'a kadar biter, hedef teslim 10–12 Ocak. Ayrıntı: `gelistirme-plani.md`.

### 4.1 Ağ düzeni (18.12.2026)

Dosyalar: `netem/ns_up.fish`, `netem/ns_down.fish`, `netem/link.fish`

Kısa notlar: `faz-3` etiketi FP16 commit'ine (`2353257`) taşındı (`git tag -f faz-3; git push -f origin faz-3`). `ns_up.fish` ve `ping 10.10.0.2` sorunsuz. MEC tarafı (Heavy + Go alıcı) ad alanında, normal kullanıcıyla: `sudo ip netns exec mec sudo -u (whoami) env HOME=$HOME ...`. Proxy: `-mec 10.10.0.2:50060`.

Test (`sudo netem/link.fish 5 20 10 0`: yukarı 5, aşağı 20 Mbit/s, tek yön 10 ms; ilk 300 kare = tunnel_s1'in başı, tünel öncesi):

| Çalışma | KB/kare | e2e ort | e2e p95 | İhlal |
|---|---|---|---|---|
| m1 ½ q70, 5 Mbit/s | 28,93 | 108,4 ms | 114,2 ms | **%95,3** |
| m2 t=0,02, 5 Mbit/s | 15,33 | 94,6 ms | 205,2 ms | **%37,0** |

- Ad alanı ve netem çalışıyor. Taban (100 Mbit/s) ve ping çıktıları görülmedi.
- **Sabit modlar 5 Mbit/s'de çöküyor.** M1 ½ q70: hafif 22 + iletim ~46 (29 KB @ 5 Mbit/s) + RTT 20 + ağır 33 ≈ 120 ms beklenti, neredeyse her kare bütçe dışı. M2'de kırpıntı sayısı çok olan karelerde hem iletim hem ağır model uzuyor (p95 205 ms).
- Bütçe hesabı (5 Mbit/s, RTT 20 ms): iletim + ağır model için ~57 ms kalıyor. Kırpıntı başına ~7 ms iletim + 3,78 ms ağır model → en çok ~3 kırpıntı sığar. **Karar motorunun gerekçesi:** aynı ağda kırpıntı sayısını kare kare bütçeye göre seçmek.

### 4.2 Trace (18.12.2026)

Dosya: `netem/make_trace.py` → `netem/traces/tunnel.csv`. Satır sırası Vehicle servisinin akış sırasıyla aynı (tunnel_s1..s5, 10 FPS).

Koşul, ego'nun en yakın tünel ağzına uzaklığına göre (ağızlar her kayıtta ilk/son tünel karesinden):

| Bölge | Yukarı | Gecikme (tek yön) | Kayıp |
|---|---|---|---|
| Ağızdan ≥ 40 m dışarıda | 20 Mbit/s | 10 ms | %0 |
| 40 m → ağız (dışarıda) | 20 → 1 Mbit/s (logaritmik) | 10 → 30 ms | %0 |
| Ağız → 20 m içeride | 1 → 0,2 Mbit/s | 30 → 50 ms | %0 → %20 |
| ≥ 20 m içeride | kapsama yok (0,1 Mbit/s, %100 kayıp) | 60 ms | %100 |

Aşağı bant = 4 × yukarı (en çok 50 Mbit/s). Değerler varsayım, raporda tablo olarak verilir.

### 4.3 Karar motoru (18.12.2026)

Dosyalar: `proxy/main.go` (yeniden yazıldı), `proxy/decide.go`, `proxy/netemu.go`, `experiments/eval_run.py` (güncellendi), `scripts/run_faz4_tunnel.fish`

- **Modlar:** `auto` (adaptif) ve sabit `m1`/`m2`/`m3` (karşılaştırma).
- **Ortak güvenlik kuralı (tüm modlar):** MEC cevabı D = 100 ms içinde gelmezse istek iptal, kare yerel sonuçla kapanır (araç kör kalmaz). İki ardışık hatada bağlantı bırakılır (takılan TCP'nin yeniden iletim beklemesinden kaçınmak için), çevrimdışı moda geçilir, 5 karede bir yeni bağlantıyla yoklama yapılır.
- **Tahminci (pasif):** yalnızca gerçek gönderimlerin sürelerinden. Ağ süresi = rpc − mec. Küçük mesajdan RTT, ≥ 4 KB'lık gönderimden bant = bayt / (ağ süresi − RTT). EWMA (α = 0,3). Z-skoru < −2,5 olan bant ölçümü "ani düşüş" sayılıp hemen kabul edilir. Ağır model süreleri de çevrimiçi düzeltilir (tam kare EWMA, kırpıntıda a + b·n).
- **Karar:** Çalışma noktaları mAP sırasıyla: M1 tam q70 → q50 → q30 → ½ q70 → M2 (bütçeye sığan en çok n kırpıntı) → M3. Tahmini süre = geçen süre + kodlama + S/B̂ + RTT̂ + T_ağır + 5 ms pay ≤ D olan ilk nokta seçilir.
- **Histerezis:** aşağı geçiş hemen. Yukarı geçiş için 10 ms ek pay ve üst üste 3 uygun kare, her seferinde bir seviye.
- **Ağ emülatörü:** `-trace` verilirse k. karenin koşulu kare başlamadan `tc netem` ile uygulanır (sudo gerekir). Karar motoru bu değerleri görmez, log'a yalnızca analiz için yazılır.
- Log'a eklenenler: plan, seviye, zaman aşımı, çevrimdışı, bant/RTT tahmini, tahmini süre, gerçek ağ koşulu. `eval_run.py`: zaman aşımı oranı, mod geçiş sayısı, plan dağılımı. Özet: `experiments/runs/summary_faz4.csv`.
- Derleme sorunsuz. Çalıştırma: `sudo -v; and scripts/run_faz4_tunnel.fish` (~20 dk).

**İlk tünel deneyi (v1, tüm kayıtlar, 2536 kare, tünel içi kareler 4 çalışmada da yerel: tünel mAP 0,414):**

| Çalışma | KB/kare | e2e ort / p95 | İhlal | mAP (hepsi) | Plan dağılımı |
|---|---|---|---|---|---|
| auto (v1) | 1,35 | 29 / 83 ms | %0,4 | 0,461 | m2 %23, m3 %77, 71 geçiş |
| M1 ½ q70 | 15,15 | 53 / 101 ms | %8,1 | 0,555 | m1 %55, çevrimdışı %45 |
| M1 tam q30 | 28,58 | 58 / 101 ms | %9,7 | **0,583** | m1 %52, çevrimdışı %48 |
| M2 t=0,02 | 7,45 | 49 / 101 ms | %14,5 | 0,487 | m2 %53, çevrimdışı %47 |

- **Sorun 1, auto M3'e kilitleniyor:** ilk tünelden (~kare 500) sonra bant tahmini 0,8 Mbit/s'de kaldı, hiç geri gelmedi. Neden: pasif tahminci yalnızca ≥ 4 KB'lık gönderimden bant ölçüyor; M3'te hiç gönderim yok, M2'de 1–2 kırpıntı (< 4 KB). Ölçüm gelmeyince tahmin güncellenmiyor, düşük tahmin de büyük gönderimi engelliyor → M3 emici durum. Ayrıca M3'te hiç mesaj gitmediği için tünelde kopma da algılanmadı (çevrimdışı hiç yok).
- **Sorun 2, sabit modlarda yoklama çırpınması:** tünel kenarında yoklama 100–300 ms'de başarılı sayılıp bağlantı "geri geldi" deniyor, hemen ardından yine zaman aşımı. 5 karede bir tekrar.
- Ortak güvenlik kuralı işe yaradı: sabit modlar tünelde kör kalmadı, ihlaller ~%8–15'te kaldı (kural olmasa tüneldeki her kare ihlal olurdu).

**Düzeltme (v2, `proxy/decide.go`, `proxy/main.go`):**
- M3 (ve kırpıntısız M2) artık önerideki gibi çıkarım mesajını MEC'e gönderiyor. Kare yerel sonuçla kapanıyor, mesajı beklemiyor (e2e'ye ve ihlale girmiyor). Mesaj RTT ölçüyor ve kopmayı yakalıyor (hata → `fail()`, iki hata → çevrimdışı).
- Bant ölçüm eşiği: ≥ 1,5 KB ve iletim ≥ 2 ms (altı gürültü).
- **Yukarı yoklama:** 5 kare bant ölçümü gelmezse tahmin ×2 (tavan 20 Mbit/s). Üst seviye denenir; başarılıysa gerçek ölçüm gelir, olmazsa `fail()` yarıya indirir ve kare yine yerel sonuçla kapanır. 0,8 → 20 Mbit/s ~2,5 s.
- Yoklama kabulü: RTT tahmini (yoklama / 3) ≤ 40 ms değilse bağlantı "geri gelmedi" sayılır (çırpınmayı keser, tüm modlarda aynı).
- Özet satırına "mesaj hatası" eklendi.

**v2 sonuçları (tünel trace, 2536 kare, tünel mAP hepsinde 0,414):**

| Çalışma | KB/kare | e2e ort / p95 | İhlal | mAP | Plan dağılımı |
|---|---|---|---|---|---|
| auto (v2) | 6,83 | 49 / 95 ms | **%1,1** | 0,510 | m2 %53, m3 %5, çevrimdışı %42, 30 geçiş |
| M1 ½ q70 | 13,59 | 49 / 84 ms | %2,2 | 0,555 | m1 %49, çevrimdışı %51 |
| M1 tam q30 | 25,62 | 53 / 93 ms | %3,6 | **0,585** | m1 %47, çevrimdışı %53 |
| M2 t=0,02 | 6,68 | 45 / 101 ms | %9,4 | 0,487 | m2 %45, çevrimdışı %55 |

- Kilit çözüldü: auto tünelde kopmayı yakalıyor (%42 çevrimdışı), çıkışta geri dönüyor. Yoklama kuralıyla sabit modların ihlali de düştü (%8–15 → %2–9).
- **Yeni sorun, auto M1'e hiç çıkmıyor:** tam kare ağır model süresinin başlangıç tahmini 34 ms (Faz 3.4). Sabit M1 çalışmalarında M1 karesi başına gerçek ağır süre ~16 ms (½ q70: 7,5 / 0,47; q30: 7,6 / 0,435). 34 ms ile M1 tahmini histerezis sınırını (85 ms) geçiyor, M1 hiç seçilmiyor, süre de yalnızca M1'de öğrenildiği için hiç düzelmiyor (keşif sorunu).
- Not: Faz 3.4'te ½ q70 için ölçülen 33,2 ms ile buradaki ~16 ms arasındaki farkın nedeni açık değil; Faz 4 değerleri esas alındı.
- Gözlem: sabit tam q30, 20 Mbit/s'de bütçenin sınırında (M1 karesi başına e2e ~92 ms). Tünel trace'inde auto'nun mAP'te q30'u geçmesi beklenmiyor; auto'nun asıl avantajı orta bantta (bant taraması).

**v3:** `hFull` başlangıcı 34 → 18 ms (ölçüm + pay). Yalnızca `tun_auto` yeniden koşulur (sabit modlar bu değeri kullanmıyor).

**v3 sonucu (tünel trace):** auto 22,06 KB/kare, e2e ort 54 / p95 89 ms, **ihlal %0,5**, **mAP 0,589** (tünel 0,414), 42 geçiş. Plan: ½ q70 %11, tam q30 %34, m2 %8, m3 %5, çevrimdışı %42.
- İhlal en iyi sabitten (q30) belirgin düşük (%0,5'e karşı %3,6), %14 daha az veri. **Düzeltme (24.12):** mAP'te "bütün sabit modları geçti" denmişti; 0,589 / 0,585 farkı tekrarlar arası oynamanın (auto 0,569–0,590) içinde, mAP üstünlüğü iddia edilemez.

### 4.4 Bant taraması (18.12.2026)

Dosyalar: `scripts/run_faz4_sweep.fish`, `experiments/sweep_table.py`. Sabit bağlantı (yukarı B, aşağı min(4B, 50) Mbit/s, tek yön 10 ms, kayıp %0), her çalışma ilk 600 kare, 7 seviye × 4 yöntem.

| Mbit/s | mAP auto | ½ q70 | tam q30 | M2 t=0,02 | İhlal auto | ½ q70 | tam q30 | M2 |
|---|---|---|---|---|---|---|---|---|
| 1 | **0,503** | 0,492 | 0,492 | 0,495 | **5,3** | 21,0 | 20,3 | 25,7 |
| 2 | **0,521** | 0,492 | 0,492 | 0,499 | **2,7** | 40,0 | 40,0 | 25,2 |
| 3 | **0,531** | 0,492 | 0,492 | 0,500 | **2,3** | 40,0 | 40,0 | 23,0 |
| 5 | **0,536** | 0,495 | 0,492 | 0,508 | **2,7** | 39,7 | 40,0 | 20,3 |
| 8 | 0,567 | **0,661** | 0,492 | 0,520 | 0,2 | 0,3 | 40,0 | 16,3 |
| 12 | 0,658 | **0,661** | 0,573 | 0,529 | 0,2 | 0,2 | 22,7 | 13,5 |
| 20 | 0,750 | 0,661 | **0,753** | 0,531 | 0,2 | 0,2 | 0,2 | 11,7 |

KB/kare auto: 2,0 / 4,4 / 6,0 / 8,0 / 17,2 / 27,1 / 50,5.

- **1–5 Mbit/s:** auto her sabit moddan yüksek mAP (+0,01…+0,04) ve 8–15 kat düşük ihlal. Sabit M1'ler bu bantta bütçeyi aşıp yerel sonuca düşüyor (mAP = yerel 0,492), M2 her kırpıntıyı gönderdiği için %20–26 ihlal.
- **12–20 Mbit/s:** auto en iyi sabit modla eşit (fark ≤ 0,003), ihlal %0,2.
- **8 Mbit/s, tek zayıf nokta:** ½ q70 sığıyor (sabit ½ q70 p95 94 ms, ihlal %0,3), auto ise çoğunlukla M2'de kaldı (0,567'ye karşı 0,661). Neden: ½ q70'in tahmini süresi ~94 ms, bütçeye (95) sığıyor ama yukarı geçişin histerezis sınırına (85) sığmıyor. Bilinçli muhafazakârlık; Faz 7'de histerezis payı için duyarlılık analizi (0 / 5 / 10 ms) yapılacak.
- Sabit M1'lerin 1 Mbit/s'deki düşük ihlali (%21'e karşı %40): yoklama RTT eşiği 1 Mbit/s'de bağlantıyı daha seyrek "geri geldi" sayıyor, daha az deneme yapılıyor.
- **Faz 4 bitiş ölçütü sağlandı:** tünelde M1 → M2 → M3 → geri geçiş kendiliğinden, ana grafik verisi (banda karşı mAP ve ihlal) hazır.

---

## 07.12.2026 (Faz 3: Go proxy + gRPC) — KAPANDI, etiket: `faz-3`

### Ortam

- go1.27.4, libprotoc 36.1, grpcio 1.85.1. `protoc-gen-go` ve `protoc-gen-go-grpc` `go install` ile kuruldu, `~/go/bin` PATH'e eklendi.
- Faz 3 her şeyi tek makinede localhost üzerinden çalıştırır.

### Mimari

| Bileşen | Dil | Port | Görev |
|---|---|---|---|
| Vehicle servisi (`models/vehicle_server.py`) | Python | 50051 | VPI'dan kare, hafif model (CPU), aday kırpıntılar (conf 0,02–0,5, en çok 20, JPEG q90), istenirse tam kare JPEG kodlama |
| Proxy (`proxy/`) | Go | — | Kare zamanlaması (10 FPS), mod seçimi, MEC'e gönderim, log |
| MEC alıcı (`mec/`) | Go | 50060 | Ağa açık yüz, isteği Heavy servisine iletir |
| Heavy servisi (`models/mec_server.py`) | Python | 50052 | Ağır model (GPU, FP16). FULL: kare, CROPS: her kırpıntıda aday doğrulama (IoU ≥ 0,3) |

- Arayüz: `proto/split.proto` (servisler: Vehicle, Heavy, Mec). Üretim: `scripts/gen_proto.fish`.
- Akış: Go proxy → `Vehicle.Next` (yerel tespitler + adaylar) → mod seçimi → M1 ise `Vehicle.EncodeFull` → `Mec.Offload` → Go MEC → `Heavy.Detect`.
- Final tespitlerin birleştirilmesi ve mAP hesabı log'lardan çevrimdışı yapılır.

### 3.1 Proto + Python servisleri

Dosyalar: `proto/split.proto`, `models/common.py`, `models/vehicle_server.py`, `models/mec_server.py`, `scripts/gen_proto.fish`, `scripts/smoke_grpc.py`

Kısa notlar: `go mod init bitirme`, grpc v1.85.0, protobuf v1.36.12. Servisler `.venv` aktif olmayan terminalde `No module named 'cv2'` verdi: her terminalde önce `source .venv/bin/activate.fish`.

Smoke test (ilk 3 kare):

| Adım | Sonuç |
|---|---|
| Next (3 kare) | t_light 19–22 ms, aday 2–3 (4–7 KB), t_prep 0,1–0,2 ms, RPC 32–50 ms |
| FULL ½ q70 | 29,3 KB, kodlama 0,7 ms, **t_heavy 280,8 ms (ilk çağrı)** |
| FULL tam q30 | 55,8 KB, kodlama 2,1 ms, t_heavy 35,0 ms, RPC 36,0 ms |
| CROPS | 2 kırpıntı, 1 doğrulandı, t_heavy 33,9 ms, RPC 34,6 ms |

- Next RPC'si ile t_light arasındaki ~12 ms fark diskten PNG okuma. **Düzeltme:** Vehicle servisi kareleri arka planda önceden okuyor.
- ½ q70'teki 280 ms ilk çağrı ısınması. **Düzeltme:** Heavy servisi her boyutta 3'er kez ısınıyor.

### 3.2 Go proxy + MEC alıcı

Dosyalar: `mec/main.go`, `proxy/main.go`, `experiments/eval_run.py`, `scripts/run_faz3.fish`. Proto'ya `Vehicle.Reset` eklendi.

Sonuç (localhost, ağ emülasyonu yok, her çalışma 2536 kare, 10 FPS, D = 100 ms, FP32):

| Çalışma | KB/kare | e2e ort | e2e p95 | İhlal | mAP | mAP tünel | Faz 2 mAP |
|---|---|---|---|---|---|---|---|
| m3 | 0,03 | 23,3 ms | 24,6 ms | %0 | 0,448 | 0,414 | 0,446 |
| m1 ½ q70 | 26,20 | 63,5 ms | 67,0 ms | %0 | 0,611 | 0,556 | 0,607 |
| m1 tam q30 | 50,98 | 65,4 ms | 68,9 ms | %0 | 0,686 | 0,651 | 0,683 |
| m2 t=0,02 | 13,71 | 69,1 ms | **146,9 ms** | **%13,2** | 0,540 | 0,468 | 0,538 |

Bileşenler (ort ms):

| Çalışma | next | light | encode | rpc | heavy | mec |
|---|---|---|---|---|---|---|
| m3 | 23,3 | 22,1 | 0 | 0 | 0 | 0 |
| m1 ½ q70 | 23,3 | 22,2 | 0,7 | 39,1 | 38,2 | 38,8 |
| m1 tam q30 | 23,3 | 22,1 | 1,3 | 40,4 | 39,3 | 40,0 |
| m2 t=0,02 | 23,5 | 22,4 | 0 | 45,6 | 44,9 | 45,3 |

- **mAP'ler Faz 2 ile birebir tutarlı** (fark ≤ 0,004).
- Ek yükler küçük: gRPC ~1 ms, Go MEC alıcı ~0,6 ms.
- **M2'de kuyruk gecikmesi:** ağır model süresi kırpıntı sayısıyla artıyor.

### 3.3 Ağır model süresinin kırpıntı sayısına bağlılığı (FP32)

`experiments/fit_heavy.py`: **T_ağır(n) = 15,3 + 9,06 · n ms** (R² = 0,867). Kare başına ort. 4,5 kırpıntı, kırpıntı başına 4,39 KB. YOLOv8x 320×320'de hesapla sınırlı, gruplamak süreyi düşürmüyor. **Karar:** MEC'te FP16.

### 3.4 FP16 ile yeniden ölçüm

`half=True` kullanımdan kalkmış, yerine `quantize=16`.

| Çalışma | KB/kare | e2e ort | e2e p95 | İhlal | heavy ort | mAP | mAP tünel |
|---|---|---|---|---|---|---|---|
| m2 t=0,02 FP32 | 13,71 | 69,1 ms | 146,9 ms | %13,2 | 44,9 ms | 0,540 | 0,468 |
| **m2 t=0,02 FP16** | 13,71 | **52,7 ms** | **93,6 ms** | **%3,8** | **29,1 ms** | 0,540 | 0,468 |
| m1 ½ q70 FP32 | 26,20 | 63,5 ms | 67,0 ms | %0 | 38,2 ms | 0,611 | 0,556 |
| **m1 ½ q70 FP16** | 26,20 | **58,4 ms** | 72,3 ms | %0 | **33,2 ms** | 0,613 | 0,563 |

- **FP16'da T_ağır(n) = 19,3 + 3,78 · n ms** (R² = 0,536). Kırpıntı başına maliyet 2,4 kat düştü.

| n | Kare | Ort | p95 |
|---|---|---|---|
| 1–2 | 799 | 26,8 ms | 51,2 ms |
| 3–5 | 646 | 31,2 ms | 49,6 ms |
| 6–10 | 428 | 46,0 ms | 62,7 ms |
| 11–15 | 94 | 68,6 ms | 83,4 ms |
| 16–20 | 65 | 94,5 ms | 105,8 ms |

- mAP değişmedi. **Karar:** FP16 varsayılan. Karar motoru parametreleri: T_hafif ≈ 22 ms, T_ağır(FULL) ≈ 33 ms, T_ağır(n) ≈ 19,3 + 3,78·n ms.
- **Faz 3 bitiş ölçütü sağlandı.**

---

## 07.12.2026 (Faz 2: profilleme ve karar kapısı) — KAPANDI, etiket: `faz-2`

### 2.1 Model profilleme

Dosya: `experiments/profile_models.py`. 5 kayıt, 10 FPS akış, **2536 kare**. YOLOv8n CPU'da (araç), YOLOv8x GPU'da (MEC), imgsz 640, conf 0.001. mAP@0.5, 3 değerlendirme sınıfıyla (person / vehicle / cycle). 100 px²'den küçük tahminler atılıyor. Tahminler `experiments/out/preds_*.csv`.

| Model | Ort. süre | p95 | mAP hepsi | mAP tünel | mAP dışarı |
|---|---|---|---|---|---|
| n (CPU) | 17,4 ms | 18,1 ms | 0,448 | 0,415 | 0,466 |
| x (GPU) | 28,2 ms | 29,4 ms | **0,727** | **0,688** | **0,746** |

| Sınıf (GT) | n | x |
|---|---|---|
| person (2512) | 0,759 | 0,917 |
| vehicle (4331) | 0,503 | 0,792 |
| cycle (1194) | 0,083 | 0,472 |

- Ağır model belirgin şekilde daha iyi (+0,28 mAP). T_hafif bütçenin %18'i.

### 2.2 Bayt – mAP karşılaştırması

Dosya: `experiments/bytes_vs_map.py`. Her 2. akış karesi (1270 kare).

| Yöntem | KB/kare | ≈ Mbit/s | r | mAP | mAP tünel |
|---|---|---|---|---|---|
| local_only (M3) | 0,03 | 0,002 | 0 | 0,446 | 0,413 |
| crop t=0,3 | 2,65 | 0,21 | 0,007 | 0,470 | 0,421 |
| crop t=0,2 | 4,09 | 0,33 | 0,011 | 0,479 | 0,434 |
| crop t=0,1 | 6,24 | 0,50 | 0,016 | 0,497 | 0,441 |
| crop t=0,05 | 8,98 | 0,72 | 0,022 | 0,519 | 0,445 |
| JPEG ½ q30 | 13,15 | 1,05 | 1 | 0,464 | 0,393 |
| crop t=0,02 | 14,09 | 1,13 | 0,033 | **0,538** | **0,463** |
| JPEG q10 | 25,63 | 2,05 | 1 | 0,549 | 0,452 |
| JPEG ½ q70 | 26,21 | 2,10 | 1 | 0,607 | 0,560 |
| JPEG q30 | 50,99 | 4,08 | 1 | 0,683 | 0,643 |
| JPEG q50 | 73,36 | 5,87 | 1 | 0,705 | 0,664 |
| JPEG q70 | 104,00 | 8,32 | 1 | 0,722 | 0,682 |
| JPEG q90 | 205,16 | 16,41 | 1 | 0,733 | 0,685 |

- Düşük bantta crop kazanıyor (~14 KB'ta +0,074), yüksek bantta JPEG. Crop'un tavanı: n'nin hiç görmediği nesneler gönderilmiyor.

### 2.3 Hibrit denemesi ve karar kapısının kapanışı

Hibrit (½ q10/q20 arka plan + crop) aynı baytta crop'tan kötü, üst uçta JPEG ½ q70'in altında. Bırakıldı.

**Zarf (Pareto sınırı):**

| Bütçe (KB/kare) | En iyi yöntem | mAP |
|---|---|---|
| ~0 | Yalnızca yerel (M3) | 0,446 |
| 2,6 – 14 | Crop, t = 0,3 → 0,02 (M2) | 0,470 → 0,538 |
| 26 | JPEG ½ q70 (M1) | 0,607 |
| 51 – 205 | JPEG tam kare q30 → q90 (M1) | 0,683 → 0,733 |

- **İddia:** "Bant ve gecikme bütçesine göre bu zarf üzerinde yöntem seçen adaptif sistem, sabit ayarlı her yöntemden iyi."
- **Karar kuralı:** "en büyük r" yerine "gecikme bütçesine sığan en yüksek mAP'li çalışma noktası". r yalnızca M2 için anlamlı.

---

## 06.12.2026 (Faz 1 sonu) — KAPANDI, etiket: `faz-1`

### 1.4 Ground-truth etiketleri

Dosya: `recorder/make_labels.py`. Instance segmentation PNG'sinden (R = semantik etiket, G+B = nesne kimliği) nesne başına 2B kutu; < 100 piksel ya da < 8 piksel yükseklik atılır. Çıktı: kayıt başına `labels.csv` ve `vis/` kontrol kareleri.

- `tunnel_s1`: 1225 kare, 4568 kutu. Kutular gözle doğru. Ego gövdesi etiketlenmiyor.
- CARLA minibüsü (VW T2) "truck" etiketliyor → **değerlendirme 3 sınıf:** person (yaya + sürücü), vehicle (car + truck + bus), cycle (motorcycle + bicycle).
- Tavan sorusu: tünel girişinden önceki siyahlık aydınlatmasız tavan. `in_tunnel` için s ∈ [28, 190] kalıyor, ağ trace'i kapsamayı ağızdan önce düşürüyor.

### 1.5 Geçişler (seed 1–5, `--after 40`, trafik karıştırmalı)

| Seed | Kare | Disk | Tünel giriş / çıkış | Kutu | Kare başına kutu (tünel / dışarı) |
|---|---|---|---|---|---|
| 2 | 1005 | 1,52 GB | 511 / 894 | 3027 | 1,35 / 4,04 |
| 3 | 981 | 1,51 GB | 511 / 894 | 3831 | 2,63 / 4,72 |
| 4 | 981 | 1,51 GB | 511 / 894 | 2305 | 1,68 / 2,78 |
| 5 | 981 | 1,50 GB | 511 / 894 | 2225 | 1,64 / 2,67 |

- Seed 1 bağlantı zaman aşımı sonrası yeniden alındı (`connect` bekleme 300 s).
- Trafik her seed'de farklı, ego'nun hareketi aynı (kontrollü değişken).

### 1.6 VPI benzeri arayüz

`vpi/recording.py`: 20 FPS kayıttan 10 FPS akış, sondaki duruş otomatik kesilir, `realtime=True` ile 100 ms aralık. `tunnel_s1`: 512 akış karesi, 191 tünel karesi. Hızlı mod 77 FPS, gerçek zamanlı 10,0 FPS, geç kare 0.

---

## 30.11.2026 (Faz 1: kayıt betiği)

- Kayıt varsayılanları: ego 30 km/s, relay ~100 m önde, 30 araç + 20 yaya. Ego/relay Traffic Manager ile sabit rotada (`set_path`).
- Etiketler sonradan instance segmentation'dan çıkarılır.
- **Trafik ışıkları:** rotadakiler yeşil, diğerleri kırmızı dondurulur (kırmızıda bekleme kareleri boşa harcıyordu).
- `recorder/record_tunnel.py`: rota tünel girişinden 170 m önce başlar, tünel (162 m), çıkıştan sonra 40 m. Çıktı: `data/recordings/tunnel_s<seed>/` (`ego/rgb`, `ego/inst`, `poses.csv`, `meta.json`).
- Performans: kare başına ~125 ms, ~1,25 MB. VRAM en yüksek **3860 MiB**.
- Sorunlar: ego kırmızı ışıkta bekleyen aracın arkasında kaldı (→ ışık kontrolü), çıkıştan sonra STOP'lu kavşakta durdu (→ `--after 40`), `main()`'e yanlış yere yapıştırılan satırlar `UnboundLocalError` verdi (→ dosya bütün olarak değiştirildi).
- `tunnel_s1` (sürüm 2): tünel 511–893. kareler (19,2 s). Relay ~300'de tünele girip ~700'de çıkıyor: ego'nun tünelde kaldığı sürenin yarısında relay dışarıda.

---

## 16.11.2026 (Faz 1: tünelin bulunması)

**Tünel = road 65, s ∈ [28, 190], yaklaşık 162 m, tek parça.** Giriş ~(194, −195), çıkış ~(233, −69). İlk ~80 m viraj.

- 1.1 `recorder/find_tunnel.py`: waypoint'lerden yukarı ışın. 446/7092 üstü kapalı; batıdaki RailTrack/Poles (metro hattı altı) ve ortadaki NONE (bina çıkıntısı) eleniyor, road 65 (Bridge, 12 m aralıklı isabet) aday. Tavanın çoğunda çarpışma yüzeyi yok.
- 1.2 `recorder/peek_road.py`: road 65 boyunca kareler. s = 30–160 tünel içi, s = 10 ve 196–215 dışarıda. Tek parça, içerisi aydınlık.

---

## 16.11.2026 (Faz 0: iskelet ve kararlar) — KAPANDI, etiket: `faz-0`

### Kararlar

- Kayıt: 1280×720, 20 FPS, senkron mod, sabit seed, kayıpsız PNG. Deneyler 10 FPS'e seyreltilir.
- Ground-truth: RGB ile aynı konumda instance segmentation kamerası, 2B kutular maskeden.
- Relay aracın kamerası kaydedilmez, yalnızca konumu.
- RL ajanı kapsam dışı (gelecek çalışma).

### Kısa notlar

- `~/bitirme` sıfırdan kuruldu, eskisi `~/bitirme-eski`. GitHub'da özel repo `bitirme`, dal `master`. Remote adı `emote=origin` olarak açılmıştı, `origin` yapıldı.
- Klasörler: `scripts/`, `recorder/`, `vpi/`, `models/`, `proto/`, `proxy/`, `mec/`, `netem/`, `experiments/`, `docs/`, `data/` (git dışı).
- Python 3.10 ortamı uv ile (`.venv`), sürümler `requirements.lock.txt`. Ortama girmek: `source ~/bitirme/.venv/bin/activate.fish`.

### CARLA başlatma

`scripts/start_carla.fish`: `carlasim/carla:0.9.16` Docker'da, `-RenderOffScreen -quality-level=Low -nosound`, Vulkan ICD bağlı, `NVIDIA_DRIVER_CAPABILITIES=all`.

- **Sorun:** `failed to fulfil mount request: open /usr/lib/libEGL_nvidia.so.615.78.08`. Neden: NVIDIA sürücüsü güncellenmiş, yeniden başlatılmamış. Çözüm: yeniden başlatma (yetmezse `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml; sudo systemctl restart docker`).
- CARLA açıkken fanlar tam hızda döner. İş bitince `docker stop carla`.
- Smoke test (`scripts/smoke_carla.py`): sunucu 0.9.16, `Town03_Opt`, VRAM 3548 MiB.
