package main

// Faz 6: iki yol (dogrudan ve V2V relay) ve relay beacon alicisi.

import (
	"encoding/json"
	"log"
	"math"
	"net"
	"sync"
	"time"
)

// Bir MEC yolu: kendi baglantisi, kendi pasif tahmincisi ve kendi karar durumu.
type path struct {
	name  string // "direct" | "relay"
	mc    *mecConn
	est   *estimator
	dec   *decider
	relay bool
}

// Relay'in sidelink uzerinden yayinladigi durum (relay/main.go ile ayni bicim).
type beacon struct {
	Seq    int     `json:"seq"`
	OK     bool    `json:"ok"`
	RttMs  float64 `json:"rtt_ms"`
	UpMbit float64 `json:"up_mbit"`
}

type beaconRx struct {
	mu   sync.Mutex
	last beacon
	at   time.Time
	n    int
}

const sidelinkRtt = 10.0 // ms, sidelink gidis-donus baslangic tahmini (sonra mesajlarla olculur)

const beaconMaxAge = 300 * time.Millisecond // bundan eski beacon: relay erisilemez

func listenBeacons(addr string) *beaconRx {
	conn, err := net.ListenPacket("udp", addr)
	if err != nil {
		log.Fatalf("beacon %s: %v", addr, err)
	}
	b := &beaconRx{}
	go func() {
		buf := make([]byte, 512)
		for {
			n, _, err := conn.ReadFrom(buf)
			if err != nil {
				log.Printf("beacon: %v", err)
				return
			}
			var m beacon
			if json.Unmarshal(buf[:n], &m) != nil {
				continue
			}
			b.mu.Lock()
			b.last, b.at = m, time.Now()
			b.n++
			b.mu.Unlock()
		}
	}()
	return b
}

// Taze ve "MEC'e erisim var" diyen beacon varsa relay yolu kullanilabilir.
func (b *beaconRx) get() (beacon, bool) {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.last, b.n > 0 && time.Since(b.at) < beaconMaxAge && b.last.OK
}

// Relay yolunun tahmincisini beacon'a gore sinirla: B_relay = min(sidelink, relay yukari).
// Sidelink'i pasif tahminci olcer; relay'in yukari hizi beacon'dan gelir.
func capRelay(e *estimator, bc beacon) {
	e.bw = math.Max(math.Min(e.bw, bc.UpMbit*125), minBw) // Mbit/s -> bayt/ms
}
