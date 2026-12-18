// Arac tarafi Go proxy: kare zamanlamasi, karar, MEC'e gonderim ve olcum.
// Yapay zeka calistirmaz: modeller Python servislerinde (Vehicle, Heavy).
//
// Modlar: auto (adaptif karar motoru) | m1 | m2 | m3 (sabit, karsilastirma icin).
// Tum modlarda ayni guvenlik kurali gecerli: MEC sonucu D icinde gelmezse kare
// yerel sonucla kapanir; iki ardisik hatada baglanti birakilir ve yoklamaya gecilir.
// -trace verilirse ag kosullari her karede tc netem ile degistirilir (sudo gerekir).
package main

import (
	"context"
	"encoding/csv"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"time"

	pb "bitirme/proto/splitpb"

	"google.golang.org/grpc"
	"google.golang.org/grpc/backoff"
	"google.golang.org/grpc/credentials/insecure"
)

const (
	maxMsg       = 16 << 20
	tHigh        = 0.5 // bunun ustu aracta kesin kabul
	msgHeader    = 16  // cikarim mesaji basligi (bayt)
	detBytes     = 12  // cikarim mesajinda tespit basina (bayt)
	probeTimeout = 300 * time.Millisecond
)

type cropOut struct {
	Cand  []any `json:"cand"`
	Found bool  `json:"found"`
	Box   []any `json:"box,omitempty"`
}

type frameOut struct {
	Rec   string    `json:"rec"`
	Frame int32     `json:"frame"`
	Mode  string    `json:"mode"` // sonucu belirleyen mod: m1 | m2 | m3 (zaman asiminda m3)
	Local [][]any   `json:"local"`
	Full  [][]any   `json:"full,omitempty"`
	Crops []cropOut `json:"crops,omitempty"`
}

func round(v float32, d float64) float64 { return math.Round(float64(v)*d) / d }

func box(b *pb.Box) []any {
	return []any{b.Cls, round(b.Score, 1000), round(b.X1, 10), round(b.Y1, 10),
		round(b.X2, 10), round(b.Y2, 10)}
}

func ms(d time.Duration) float64 { return float64(d.Microseconds()) / 1000 }

func f2(v float64) string { return strconv.FormatFloat(v, 'f', 2, 64) }

func dial(addr string) *grpc.ClientConn {
	conn, err := grpc.NewClient(addr,
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithConnectParams(grpc.ConnectParams{
			Backoff: backoff.Config{BaseDelay: 100 * time.Millisecond, Multiplier: 1.6,
				Jitter: 0.2, MaxDelay: time.Second},
			MinConnectTimeout: probeTimeout,
		}),
		grpc.WithDefaultCallOptions(grpc.MaxCallRecvMsgSize(maxMsg), grpc.MaxCallSendMsgSize(maxMsg)))
	if err != nil {
		log.Fatalf("%s: %v", addr, err)
	}
	return conn
}

// MEC baglantisi. Kopma sonrasi takilan TCP baglantisi birakilip yenisi acilir.
type mecConn struct {
	addr string
	conn *grpc.ClientConn
	cli  pb.MecClient
}

func newMecConn(addr string) *mecConn {
	m := &mecConn{addr: addr}
	m.reset()
	return m
}

func (m *mecConn) reset() {
	if m.conn != nil {
		m.conn.Close()
	}
	m.conn = dial(m.addr)
	m.cli = pb.NewMecClient(m.conn)
}

// Yoklama: yeni bir baglantiyla bos istek. Sure TCP + HTTP/2 kurulumunu da icerir (~3 RTT).
func probe(addr string) (float64, bool) {
	conn := dial(addr)
	defer conn.Close()
	ctx, cancel := context.WithTimeout(context.Background(), probeTimeout)
	defer cancel()
	t0 := time.Now()
	_, err := pb.NewMecClient(conn).Offload(ctx, &pb.OffloadRequest{})
	return ms(time.Since(t0)), err == nil
}

// Bir kare icin yapilacak is
type plan struct {
	kind  int // 1: M1, 2: M2, 3: M3
	name  string
	level int // auto modda karar seviyesi, sabit modlarda -1
	point *m1Point
	crops []*pb.Crop
	pred  float64
}

func main() {
	vehAddr := flag.String("vehicle", "localhost:50051", "Python arac servisi")
	mecAddr := flag.String("mec", "localhost:50060", "Go MEC alicisi")
	mode := flag.String("mode", "auto", "auto | m1 | m2 | m3")
	scale := flag.Float64("scale", 0.5, "sabit M1: gonderilen karenin olcegi")
	quality := flag.Int("quality", 70, "sabit M1: JPEG kalitesi")
	thr := flag.Float64("t", 0.02, "sabit M2: bu skorun ustundeki adaylar gonderilir")
	fps := flag.Float64("fps", 10, "kare hizi")
	deadline := flag.Float64("deadline", 100, "gecikme butcesi D (ms)")
	maxFrames := flag.Int("max-frames", 0, "en fazla kare (0: hepsi)")
	tracePath := flag.String("trace", "", "ag kosullari trace'i (CSV); sudo gerekir")
	probeEvery := flag.Int("probe-every", 5, "cevrimdisiyken kac karede bir yoklama")
	outDir := flag.String("out", "experiments/runs", "log klasoru")
	name := flag.String("name", "", "calisma adi (bos: mod ve ayardan)")
	flag.Parse()

	fixedM1 := &m1Point{fmt.Sprintf("m1_s%g_q%d", *scale, *quality), float32(*scale),
		int32(*quality), 0}
	if *name == "" {
		switch *mode {
		case "m1":
			*name = fixedM1.name
		case "m2":
			*name = fmt.Sprintf("m2_t%g", *thr)
		default:
			*name = *mode
		}
	}
	if *mode != "auto" && *mode != "m1" && *mode != "m2" && *mode != "m3" {
		log.Fatalf("bilinmeyen mod: %s", *mode)
	}

	var trace []netCond
	var emu *emulator
	if *tracePath != "" {
		if os.Geteuid() != 0 {
			log.Fatal("-trace icin root gerekir: sudo bin/proxy ... ile calistir")
		}
		var err error
		if trace, err = loadTrace(*tracePath); err != nil {
			log.Fatal(err)
		}
		emu = &emulator{}
		log.Printf("trace: %s (%d kare)", *tracePath, len(trace))
	}
	applyNet := func(k int) netCond {
		if emu == nil || k >= len(trace) {
			return netCond{}
		}
		if err := emu.apply(trace[k]); err != nil {
			log.Fatal(err)
		}
		return trace[k]
	}

	if err := os.MkdirAll(*outDir, 0o755); err != nil {
		log.Fatal(err)
	}
	vconn := dial(*vehAddr)
	defer vconn.Close()
	veh := pb.NewVehicleClient(vconn)
	mc := newMecConn(*mecAddr)
	bg := context.Background()
	if _, err := veh.Reset(bg, &pb.NextRequest{}); err != nil {
		log.Fatalf("Reset: %v", err)
	}

	base := filepath.Join(*outDir, *name)
	cf, err := os.Create(base + ".csv")
	if err != nil {
		log.Fatal(err)
	}
	w := csv.NewWriter(cf)
	w.Write([]string{"rec", "frame", "sim_time", "in_tunnel", "mode", "plan", "level", "bytes",
		"n_conf", "n_crops", "t_next_ms", "t_light_ms", "t_prep_ms", "t_encode_ms", "t_rpc_ms",
		"t_heavy_ms", "t_mec_ms", "t_e2e_ms", "miss", "timeout", "offline", "bw_est_mbit",
		"rtt_est_ms", "pred_ms", "net_up_mbit", "net_delay_ms", "net_loss_pct"})
	jf, err := os.Create(base + ".jsonl")
	if err != nil {
		log.Fatal(err)
	}
	enc := json.NewEncoder(jf)

	est := newEstimator()
	dec := &decider{est: est, m1: defaultM1Points(), D: *deadline}
	dec.cur = dec.m2Level()
	budget := time.Duration(*deadline * float64(time.Millisecond))

	ticker := time.NewTicker(time.Duration(float64(time.Second) / *fps))
	defer ticker.Stop()

	var e2es []float64
	totalBytes, misses, timeouts, switches, lastLevel := 0, 0, 0, 0, -1
	msgFails := 0 // M3 cikarim mesaji hatalari (kare ihlali sayilmaz)
	warned := false
	cond := applyNet(0)
	for k := 0; *maxFrames == 0 || k < *maxFrames; k++ {
		<-ticker.C
		t0 := time.Now()
		info, err := veh.Next(bg, &pb.NextRequest{})
		if err != nil {
			log.Fatalf("Next: %v", err)
		}
		if info.End {
			break
		}
		tNext := ms(time.Since(t0))
		if emu != nil && !warned && k < len(trace) &&
			(trace[k].rec != info.Rec || trace[k].frame != info.Frame) {
			log.Printf("UYARI: trace sirasi akisla uyusmuyor (%s/%d, akis %s/%d)",
				trace[k].rec, trace[k].frame, info.Rec, info.Frame)
			warned = true
		}

		nConf := 0
		out := frameOut{Rec: info.Rec, Frame: info.Frame, Mode: "m3", Local: [][]any{}}
		for _, b := range info.Local {
			if b.Score >= tHigh {
				nConf++
			}
			out.Local = append(out.Local, box(b))
		}
		msgBytes := msgHeader + detBytes*nConf
		dec.msg = msgBytes

		// --- karar ---------------------------------------------------------
		est.tick()
		wasOffline := est.offline
		pl := plan{kind: 3, name: "m3", level: -1, pred: ms(time.Since(t0))}
		switch {
		case est.offline:
			pl.name = "m3_offline"
			if *mode == "auto" {
				dec.choose(pl.pred, nil) // seviyeyi M3'e ceker
				pl.level = dec.m3Level()
			}
		case *mode == "auto":
			sizes := make([]int, len(info.Candidates))
			for i, c := range info.Candidates {
				sizes[i] = len(c.Jpeg)
			}
			ch := dec.choose(ms(time.Since(t0)), sizes)
			pl.level, pl.pred = ch.level, ch.pred
			switch {
			case ch.level < dec.m2Level():
				pl.kind, pl.point, pl.name = 1, dec.m1[ch.level], dec.m1[ch.level].name
			case ch.level == dec.m2Level():
				pl.kind, pl.crops, pl.name = 2, info.Candidates[:ch.n], fmt.Sprintf("m2_n%d", ch.n)
			}
		case *mode == "m1":
			pl.kind, pl.point, pl.name = 1, fixedM1, fixedM1.name
		case *mode == "m2":
			for _, c := range info.Candidates {
				if float64(c.Cand.Score) >= *thr {
					pl.crops = append(pl.crops, c)
				}
			}
			pl.kind, pl.name = 2, fmt.Sprintf("m2_n%d", len(pl.crops))
		}
		if pl.level >= 0 {
			if lastLevel >= 0 && pl.level != lastLevel {
				switches++
			}
			lastLevel = pl.level
		}

		// --- yurutme -------------------------------------------------------
		sent, nCrops, timeout := msgBytes, 0, false
		var tEnc, tRPC, tHeavy, tMec float64
		ctx, cancel := context.WithDeadline(bg, t0.Add(budget))
		switch pl.kind {
		case 1:
			payload, err := veh.EncodeFull(bg, &pb.EncodeRequest{Scale: pl.point.scale,
				Quality: pl.point.quality})
			if err != nil {
				log.Fatalf("EncodeFull: %v", err)
			}
			tEnc, sent = payload.TEncodeMs, len(payload.Jpeg)
			if pl.point.estB == 0 {
				pl.point.estB = float64(sent)
			} else {
				pl.point.estB = ewma(pl.point.estB, float64(sent))
			}
			t1 := time.Now()
			rep, err := mc.cli.Offload(ctx, &pb.OffloadRequest{Rec: info.Rec, Frame: info.Frame,
				Mode: pb.Mode_FULL, Jpeg: payload.Jpeg, Scale: pl.point.scale})
			tRPC = ms(time.Since(t1))
			if err != nil {
				timeout = true
			} else {
				tHeavy, tMec = rep.THeavyMs, rep.TMecMs
				est.observe(sent, tRPC-tMec, tHeavy, true, 0)
				out.Mode = "m1"
				for _, b := range rep.Boxes {
					out.Full = append(out.Full, box(b))
				}
			}
		case 2:
			nCrops = len(pl.crops)
			for _, c := range pl.crops {
				sent += len(c.Jpeg)
			}
			if nCrops > 0 {
				t1 := time.Now()
				rep, err := mc.cli.Offload(ctx, &pb.OffloadRequest{Rec: info.Rec,
					Frame: info.Frame, Mode: pb.Mode_CROPS, Crops: pl.crops})
				tRPC = ms(time.Since(t1))
				if err != nil {
					timeout = true
				} else {
					tHeavy, tMec = rep.THeavyMs, rep.TMecMs
					est.observe(sent, tRPC-tMec, tHeavy, false, nCrops)
					out.Mode = "m2"
					for i, cr := range rep.CropResults {
						co := cropOut{Cand: box(pl.crops[i].Cand), Found: cr.Found}
						if cr.Found && cr.Box != nil {
							co.Box = box(cr.Box)
						}
						out.Crops = append(out.Crops, co)
					}
				}
			}
		}
		// M3 (ya da gonderecek kirpintisi olmayan M2): yalnizca cikarim mesaji gider.
		// Kare yerel sonucla burada kapanir; mesaj sonucu beklemez ama agi olcer
		// (RTT, kopma tespiti). Mesajin hatasi kare ihlali sayilmaz.
		e2eLocal := -1.0
		if !est.offline && (pl.kind == 3 || (pl.kind == 2 && nCrops == 0)) {
			e2eLocal = ms(time.Since(t0))
			t1 := time.Now()
			rep, err := mc.cli.Offload(ctx, &pb.OffloadRequest{Rec: info.Rec, Frame: info.Frame})
			tRPC = ms(time.Since(t1))
			if err != nil {
				msgFails++
				est.fail()
			} else {
				tMec = rep.TMecMs
				est.observe(msgBytes, tRPC-tMec, 0, false, 0)
			}
		}
		cancel()
		if timeout {
			timeouts++
			est.fail()
		}
		if est.offline && (timeout || e2eLocal >= 0) && !wasOffline {
			mc.reset() // takilan baglantiyi birak
		}

		e2e := ms(time.Since(t0))
		if e2eLocal >= 0 {
			e2e = e2eLocal
		}
		miss := e2e > *deadline || timeout
		if miss {
			misses++
		}
		e2es = append(e2es, e2e)
		totalBytes += sent

		w.Write([]string{info.Rec, strconv.Itoa(int(info.Frame)), f2(info.SimTime),
			strconv.FormatBool(info.InTunnel), out.Mode, pl.name, strconv.Itoa(pl.level),
			strconv.Itoa(sent), strconv.Itoa(nConf), strconv.Itoa(nCrops), f2(tNext),
			f2(info.TLightMs), f2(info.TPrepMs), f2(tEnc), f2(tRPC), f2(tHeavy), f2(tMec),
			f2(e2e), strconv.FormatBool(miss), strconv.FormatBool(timeout),
			strconv.FormatBool(est.offline), f2(est.mbit()), f2(est.rtt), f2(pl.pred),
			f2(cond.up), f2(cond.delay), f2(cond.loss)})
		if err := enc.Encode(out); err != nil {
			log.Fatal(err)
		}
		if (k+1)%250 == 0 {
			log.Printf("%s: %d kare, %s, bant tahmini %.1f Mbit/s, son e2e %.1f ms",
				*name, k+1, pl.name, est.mbit(), e2e)
		}

		// Cevrimdisiyken yoklama (olcum disinda, kare kapandiktan sonra)
		if est.offline && k%*probeEvery == 0 {
			if rtt, ok := probe(*mecAddr); ok && rtt/3 <= probeRttMax {
				est.recovered(rtt / 3)
				mc.reset()
				dec.cur = dec.m2Level()
				log.Printf("%s: baglanti geri geldi (kare %d, yoklama %.1f ms)", *name, k, rtt)
			}
		}
		cond = applyNet(k + 1)
	}
	w.Flush()
	if err := w.Error(); err != nil {
		log.Fatal(err)
	}
	cf.Close()
	jf.Close()
	chownToSudoUser(*outDir, base+".csv", base+".jsonl")

	n := len(e2es)
	if n == 0 {
		log.Fatal("hic kare islenmedi")
	}
	sorted := append([]float64(nil), e2es...)
	sort.Float64s(sorted)
	sum := 0.0
	for _, v := range e2es {
		sum += v
	}
	p95 := sorted[int(math.Ceil(0.95*float64(n)))-1]
	fmt.Printf("%s: %d kare, %.2f KB/kare, e2e ort %.1f ms, p95 %.1f ms, ihlal %%%.1f, "+
		"zaman asimi %d, mesaj hatasi %d, mod gecisi %d (D=%.0f ms)\n",
		*name, n, float64(totalBytes)/float64(n)/1000, sum/float64(n), p95,
		100*float64(misses)/float64(n), timeouts, msgFails, switches, *deadline)
}
