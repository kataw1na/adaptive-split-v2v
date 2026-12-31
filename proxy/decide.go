package main

import "math"

// Karar motoru: ag durumunu pasif olcer, her kare icin gecikme butcesine sigan
// en yuksek mAP'li calisma noktasini secer. Yapay zeka calistirmaz.

const (
	alpha       = 0.3  // EWMA katsayisi
	zDrop       = -2.5 // bu Z-skorunun altindaki bant olcumu "ani dusus" sayilir
	margin      = 5.0  // ms, her tahmine eklenen guvenlik payi
	upHold      = 3    // yukari gecis icin ust uste uygun kare sayisi
	sizeSafety  = 1.1  // M1 boyut tahminine pay
	encodeMs    = 1.5  // M1 JPEG kodlama (Faz 3 olcumu 0,7-1,3 ms)
	minBw       = 12.5 // bayt/ms = 0,1 Mbit/s taban
	restartBw   = 125  // bayt/ms = 1 Mbit/s, kopma sonrasi temkinli baslangic
	bwCap       = 2500 // bayt/ms = 20 Mbit/s, iyimser buyumenin tavani
	bwStale     = 5    // bu kadar kare bant olcumu gelmezse tahmini buyut (yukari yoklama)
	bwGrow      = 2.0  // yukari yoklamada carpan
	minBwBytes  = 1500 // bant olcumu icin en kucuk gonderim (bayt)
	minTxMs     = 2.0  // bant olcumu icin en kisa iletim suresi (ms), altinda olcum gurultu
	probeRttMax = 40.0 // ms, yoklamada bundan yuksek RTT "henuz geri gelmedi" sayilir
)

// Yukari gecis icin ek pay (ms, histerezis). Faz 7a duyarlilik analizinde 0 ms, 5 ve
// 10 ms'den iyi cikti; ust uste upHold kare kurali duruyor. -hyst ile degisir.
var hystMargin = 0.0

func ewma(old, sample float64) float64 { return (1-alpha)*old + alpha*sample }

// M1 calisma noktasi (Faz 2 zarfi). Boyut tahmini kullanildikca guncellenir.
type m1Point struct {
	name    string
	scale   float32
	quality int32
	estB    float64 // bayt
}

// mAP'e gore azalan sira. Baslangic boyutlari Faz 2 ortalamalari.
func defaultM1Points() []*m1Point {
	return []*m1Point{
		{"m1_s1_q70", 1.0, 70, 104000},
		{"m1_s1_q50", 1.0, 50, 73400},
		{"m1_s1_q30", 1.0, 30, 51000},
		{"m1_s0.5_q70", 0.5, 70, 26200},
	}
}

// ---------------------------------------------------------------------------
// Ag ve model tahmincisi (pasif: yalnizca gercek gonderimlerin surelerinden)

type estimator struct {
	bw, bwVar float64 // yukari bant (bayt/ms) ve varyansi
	nBw       int
	rtt       float64 // ms
	hFull     float64 // agir model, tam kare (ms)
	hA, hB    float64 // agir model, kirpinti: hA + hB*n (ms)
	fails     int
	offline   bool
	sinceBw   int // son bant olcumunden beri gecen kare
}

// Baslangic degerleri: 20 Mbit/s, 20 ms RTT. Agir model: kirpinti Faz 3 FP16 uyumu,
// tam kare Faz 4 sabit M1 calismalarindan (M1 karelerinde ort. ~16-17,5 ms, pay ile 18).
// Not: tam kare suresi yalnizca M1 secildiginde ogrenilir; baslangic degeri karamsar
// olursa M1 hic secilmez ve deger hic duzelmez (v2'de 34 ms ile olan buydu).
func newEstimator() *estimator {
	return &estimator{bw: 2500, rtt: 20, hFull: 18, hA: 19.3, hB: 3.78}
}

func (e *estimator) mbit() float64 { return e.bw * 8 / 1000 }

func (e *estimator) updateBw(s float64) {
	if e.nBw > 5 && e.bwVar > 0 {
		if z := (s - e.bw) / math.Sqrt(e.bwVar); z < zDrop {
			// Ani dusus (ör. tunel girisi): ortalamayi beklemeden hemen kabul et
			e.bw, e.bwVar, e.nBw = s, 0, 1
			return
		}
	}
	d := s - e.bw
	e.bw = math.Max(ewma(e.bw, s), minBw)
	e.bwVar = (1-alpha)*e.bwVar + alpha*d*d
	e.nBw++
}

// Basarili gonderim: bytes yukari giden, netMs = rpc - mec (ag + gRPC suresi).
func (e *estimator) observe(bytes int, netMs, heavyMs float64, full bool, nCrops int) {
	e.fails = 0
	switch tx := netMs - e.rtt; {
	case bytes >= minBwBytes && tx >= minTxMs:
		e.updateBw(float64(bytes) / tx)
		e.sinceBw = 0
	case bytes < 2000 || tx <= 0.5:
		e.rtt = ewma(e.rtt, netMs) // kucuk mesaj ya da RTT tahmini fazla yuksek
	}
	if full {
		e.hFull = ewma(e.hFull, heavyMs)
	} else if nCrops > 0 {
		e.hA += 0.5 * alpha * (heavyMs - (e.hA + e.hB*float64(nCrops)))
	}
}

// Her karede bir kez. Uzun sure bant olcumu gelmezse (M3'te ya da kucuk kirpintilarda
// hic buyuk gonderim yok) tahmini adim adim buyut: sistem yukari seviyeyi denesin.
// Deneme basarisiz olursa fail() bandi yariya indirir; kare yine yerel sonucla kapanir.
func (e *estimator) tick() {
	if e.offline {
		return
	}
	e.sinceBw++
	if e.sinceBw >= bwStale && e.bw < bwCap {
		e.bw = math.Min(e.bw*bwGrow, bwCap)
		e.sinceBw = 0
	}
}

// Zaman asimi ya da hata: bandi yariya indir, iki ardisik hatada cevrimdisi say.
func (e *estimator) fail() {
	e.fails++
	e.sinceBw = 0
	e.bw = math.Max(e.bw*0.5, minBw)
	if e.fails >= 2 {
		e.offline = true
	}
}

// Yoklama basarili: temkinli bant ve olculen RTT ile yeniden basla.
func (e *estimator) recovered(rttMs float64) {
	e.offline, e.fails = false, 0
	e.rtt = rttMs
	e.bw = math.Max(e.bw, restartBw)
	e.nBw, e.bwVar, e.sinceBw = 0, 0, 0
}

// ---------------------------------------------------------------------------
// Karar

type choice struct {
	level int // 0..len(m1)-1: M1 noktasi, m2Level: M2, m3Level: M3
	n     int // M2: gonderilecek kirpinti sayisi
	pred  float64
}

type decider struct {
	est   *estimator
	m1    []*m1Point
	cur   int
	upCnt int
	D     float64
	msg   int // bu karenin cikarim mesaji (bayt)
}

func (d *decider) m2Level() int { return len(d.m1) }
func (d *decider) m3Level() int { return len(d.m1) + 1 }

// Bir seviyenin tahmini uctan uca suresi. M2'de butceye sigan en buyuk n secilir.
// crops: adaylarin boyutlari (bayt), skora gore azalan sirada.
func (d *decider) evalLevel(level int, elapsed, extra float64, crops []int) (bool, int, float64) {
	e := d.est
	budget := d.D - margin - extra
	switch {
	case level < len(d.m1):
		s := d.m1[level].estB * sizeSafety
		p := elapsed + encodeMs + s/e.bw + e.rtt + e.hFull
		return p <= budget, 0, p
	case level == d.m2Level():
		if len(crops) == 0 {
			return true, 0, elapsed // gonderecek aday yok: yerel sonuc yeterli
		}
		sum, bestN, bestP := d.msg, 0, 0.0
		for i, b := range crops {
			sum += b
			p := elapsed + float64(sum)/e.bw + e.rtt + e.hA + e.hB*float64(i+1)
			if p > budget {
				break // bayt ve sure n ile artiyor: sonrakiler de sigmaz
			}
			bestN, bestP = i+1, p
		}
		return bestN > 0, bestN, bestP
	}
	return true, 0, elapsed
}

func (d *decider) best(elapsed, extra float64, crops []int) choice {
	for l := 0; l <= d.m2Level(); l++ {
		if ok, n, p := d.evalLevel(l, elapsed, extra, crops); ok {
			return choice{l, n, p}
		}
	}
	return choice{d.m3Level(), 0, elapsed}
}

// Asagi gecis hemen, yukari gecis histerezisle (ek pay + ust uste upHold kare, adim adim).
func (d *decider) choose(elapsed float64, crops []int) choice {
	if d.est.offline {
		d.cur, d.upCnt = d.m3Level(), 0
		return choice{d.m3Level(), 0, elapsed}
	}
	b := d.best(elapsed, 0, crops)
	if b.level >= d.cur {
		d.cur, d.upCnt = b.level, 0
		return b
	}
	if hb := d.best(elapsed, hystMargin, crops); hb.level < d.cur {
		d.upCnt++
	} else {
		d.upCnt = 0
	}
	if d.upCnt >= upHold {
		d.cur, d.upCnt = d.cur-1, 0
	}
	if ok, n, p := d.evalLevel(d.cur, elapsed, 0, crops); ok {
		return choice{d.cur, n, p}
	}
	d.cur = b.level
	return b
}
