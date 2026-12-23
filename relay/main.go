// Relay arac servisi ("relay" ag ad alaninda calisir). Yapay zeka calistirmaz.
//
//  1. Iletim: ego'dan sidelink uzerinden gelen Mec.Offload istegini kendi yukari
//     baglantisiyla MEC'e aktarir, cevabi geri dondurur. Ego'nun suresi (deadline)
//     gRPC ile birlikte tasinir; sure dolarsa istek MEC'te de iptal olur.
//  2. Beacon: her 100 ms'de bir sidelink uzerinden ego'ya UDP ile kendi yukari
//     baglantisinin durumunu yayinlar: erisilebilir mi, RTT, yukari hiz.
//     Erisilebilirlik ve RTT, MEC'e gonderilen kucuk yoklamalarla olculur.
//     Yukari hiz, aracin modeminin bildirdigi hiz yerine arayuzdeki tc hizindan okunur
//     (emulasyonda modem bildirimi = tc rate).
//
// Uctan uca sifreleme (ego <-> MEC) tasarimda anlatilir, burada uygulanmaz.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"log"
	"net"
	"os/exec"
	"regexp"
	"strconv"
	"sync"
	"time"

	pb "bitirme/proto/splitpb"

	"google.golang.org/grpc"
	"google.golang.org/grpc/backoff"
	"google.golang.org/grpc/credentials/insecure"
)

const maxMsg = 16 << 20

type beacon struct {
	Seq    int     `json:"seq"`
	OK     bool    `json:"ok"`      // MEC'e erisim var mi (son yoklamalar basarili)
	RttMs  float64 `json:"rtt_ms"`  // relay <-> MEC
	UpMbit float64 `json:"up_mbit"` // relay'in yukari hizi (modem bildirimi)
}

type relay struct {
	pb.UnimplementedMecServer
	addr string

	mu      sync.Mutex
	conn    *grpc.ClientConn
	cli     pb.MecClient
	lastOK  time.Time
	rtt     float64
	fails   int
	forward int
}

func dial(addr string) *grpc.ClientConn {
	conn, err := grpc.NewClient(addr,
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithConnectParams(grpc.ConnectParams{
			Backoff: backoff.Config{BaseDelay: 100 * time.Millisecond, Multiplier: 1.6,
				Jitter: 0.2, MaxDelay: time.Second},
			MinConnectTimeout: 300 * time.Millisecond,
		}),
		grpc.WithDefaultCallOptions(grpc.MaxCallRecvMsgSize(maxMsg), grpc.MaxCallSendMsgSize(maxMsg)))
	if err != nil {
		log.Fatalf("%s: %v", addr, err)
	}
	return conn
}

func (r *relay) client() pb.MecClient {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.cli
}

// Takilan baglantiyi birakip yenisini ac (kopma sonrasi TCP yeniden iletim beklemesinden kacin).
func (r *relay) reset() {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.conn != nil {
		r.conn.Close()
	}
	r.conn = dial(r.addr)
	r.cli = pb.NewMecClient(r.conn)
}

func (r *relay) Offload(ctx context.Context, req *pb.OffloadRequest) (*pb.OffloadReply, error) {
	rep, err := r.client().Offload(ctx, req)
	r.mu.Lock()
	r.forward++
	if err == nil {
		r.lastOK = time.Now()
	}
	r.mu.Unlock()
	return rep, err
}

// MEC'e kucuk yoklama: RTT ve erisilebilirlik.
func (r *relay) heartbeat(timeout time.Duration) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	t0 := time.Now()
	_, err := r.client().Offload(ctx, &pb.OffloadRequest{})
	d := float64(time.Since(t0).Microseconds()) / 1000
	r.mu.Lock()
	if err == nil {
		r.lastOK, r.fails = time.Now(), 0
		if r.rtt == 0 {
			r.rtt = d
		} else {
			r.rtt = 0.7*r.rtt + 0.3*d
		}
	} else {
		r.fails++
	}
	reset := r.fails == 2
	r.mu.Unlock()
	if reset {
		r.reset()
	}
}

var rateRe = regexp.MustCompile(`rate (\d+(?:\.\d+)?)([KMG]?)bit`)

// Arayuzun netem hizi (Mbit/s). Kisit yoksa "sinirsiz" kabul: 1000.
func upRate(dev string) float64 {
	out, err := exec.Command("tc", "qdisc", "show", "dev", dev).Output()
	if err != nil {
		return 1000
	}
	m := rateRe.FindStringSubmatch(string(out))
	if m == nil {
		return 1000
	}
	v, _ := strconv.ParseFloat(m[1], 64)
	switch m[2] {
	case "K":
		v /= 1000
	case "G":
		v *= 1000
	case "":
		v /= 1e6
	}
	return v
}

func main() {
	listen := flag.String("listen", "10.20.0.2:50070", "ego'ya (sidelink) acik adres")
	mec := flag.String("mec", "10.30.0.2:50060", "MEC alicisi (relay'in yukari baglantisi)")
	beaconTo := flag.String("beacon-to", "10.20.0.1:50080", "beacon hedefi (ego)")
	dev := flag.String("dev", "veth-ru", "relay'in yukari arayuzu (hiz bildirimi icin)")
	every := flag.Duration("every", 100*time.Millisecond, "beacon ve yoklama araligi")
	flag.Parse()

	r := &relay{addr: *mec}
	r.reset()

	udp, err := net.Dial("udp", *beaconTo)
	if err != nil {
		log.Fatal(err)
	}
	go func() {
		t := time.NewTicker(*every)
		defer t.Stop()
		seq := 0
		for range t.C {
			r.heartbeat(150 * time.Millisecond)
			r.mu.Lock()
			b := beacon{Seq: seq, OK: time.Since(r.lastOK) < 3**every, RttMs: r.rtt,
				UpMbit: upRate(*dev)}
			n := r.forward
			r.mu.Unlock()
			seq++
			msg, _ := json.Marshal(b)
			udp.Write(msg) // sidelink kopuksa kaybolur: ego beacon alamaz
			if seq%100 == 0 {
				log.Printf("beacon %d: ok=%v rtt=%.1f ms up=%.2f Mbit/s, iletilen istek %d",
					seq, b.OK, b.RttMs, b.UpMbit, n)
			}
		}
	}()

	lis, err := net.Listen("tcp", *listen)
	if err != nil {
		log.Fatal(err)
	}
	s := grpc.NewServer(grpc.MaxRecvMsgSize(maxMsg), grpc.MaxSendMsgSize(maxMsg))
	pb.RegisterMecServer(s, r)
	log.Printf("relay %s hazir: MEC %s, beacon -> %s", *listen, *mec, *beaconTo)
	log.Fatal(s.Serve(lis))
}
