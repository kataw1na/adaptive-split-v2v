// Arac tarafi Go proxy: kare zamanlamasi, mod secimi, MEC'e gonderim ve olcum.
// Yapay zeka calistirmaz: modeller Python servislerinde (Vehicle, Heavy).
//
// Faz 3: mod sabit secilir (m1 | m2 | m3). Adaptif secim Faz 4'te eklenecek.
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
	"google.golang.org/grpc/credentials/insecure"
)

const (
	maxMsg    = 16 << 20
	tHigh     = 0.5 // bunun ustu aracta kesin kabul
	msgHeader = 16  // cikarim mesaji basligi (bayt)
	detBytes  = 12  // cikarim mesajinda tespit basina (bayt)
)

type cropOut struct {
	Cand  []any `json:"cand"`
	Found bool  `json:"found"`
	Box   []any `json:"box,omitempty"`
}

type frameOut struct {
	Rec   string    `json:"rec"`
	Frame int32     `json:"frame"`
	Mode  string    `json:"mode"`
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
		grpc.WithDefaultCallOptions(grpc.MaxCallRecvMsgSize(maxMsg), grpc.MaxCallSendMsgSize(maxMsg)))
	if err != nil {
		log.Fatalf("%s: %v", addr, err)
	}
	return conn
}

func main() {
	vehAddr := flag.String("vehicle", "localhost:50051", "Python arac servisi")
	mecAddr := flag.String("mec", "localhost:50060", "Go MEC alicisi")
	mode := flag.String("mode", "m1", "m1 (tam kare) | m2 (kirpinti) | m3 (yerel)")
	scale := flag.Float64("scale", 0.5, "M1: gonderilen karenin olcegi")
	quality := flag.Int("quality", 70, "M1: JPEG kalitesi")
	thr := flag.Float64("t", 0.02, "M2: bu skorun ustundeki adaylar gonderilir")
	fps := flag.Float64("fps", 10, "kare hizi")
	deadline := flag.Float64("deadline", 100, "gecikme butcesi D (ms)")
	maxFrames := flag.Int("max-frames", 0, "en fazla kare (0: hepsi)")
	outDir := flag.String("out", "experiments/runs", "log klasoru")
	name := flag.String("name", "", "calisma adi (bos: mod ve ayardan)")
	flag.Parse()

	switch *mode {
	case "m1":
		if *name == "" {
			*name = fmt.Sprintf("m1_s%g_q%d", *scale, *quality)
		}
	case "m2":
		if *name == "" {
			*name = fmt.Sprintf("m2_t%g", *thr)
		}
	case "m3":
		if *name == "" {
			*name = "m3"
		}
	default:
		log.Fatalf("bilinmeyen mod: %s", *mode)
	}
	if err := os.MkdirAll(*outDir, 0o755); err != nil {
		log.Fatal(err)
	}

	vconn, mconn := dial(*vehAddr), dial(*mecAddr)
	defer vconn.Close()
	defer mconn.Close()
	veh, mec := pb.NewVehicleClient(vconn), pb.NewMecClient(mconn)
	ctx := context.Background()

	if _, err := veh.Reset(ctx, &pb.NextRequest{}); err != nil {
		log.Fatalf("Reset: %v", err)
	}

	base := filepath.Join(*outDir, *name)
	cf, err := os.Create(base + ".csv")
	if err != nil {
		log.Fatal(err)
	}
	defer cf.Close()
	w := csv.NewWriter(cf)
	w.Write([]string{"rec", "frame", "sim_time", "in_tunnel", "mode", "bytes", "n_conf",
		"n_crops", "t_next_ms", "t_light_ms", "t_prep_ms", "t_encode_ms", "t_rpc_ms",
		"t_heavy_ms", "t_mec_ms", "t_e2e_ms", "miss"})
	jf, err := os.Create(base + ".jsonl")
	if err != nil {
		log.Fatal(err)
	}
	defer jf.Close()
	enc := json.NewEncoder(jf)

	ticker := time.NewTicker(time.Duration(float64(time.Second) / *fps))
	defer ticker.Stop()

	var e2es []float64
	totalBytes, misses := 0, 0
	for *maxFrames == 0 || len(e2es) < *maxFrames {
		<-ticker.C
		t0 := time.Now()
		info, err := veh.Next(ctx, &pb.NextRequest{})
		if err != nil {
			log.Fatalf("Next: %v", err)
		}
		if info.End {
			break
		}
		tNext := ms(time.Since(t0))

		nConf := 0
		out := frameOut{Rec: info.Rec, Frame: info.Frame, Mode: *mode, Local: [][]any{}}
		for _, b := range info.Local {
			if b.Score >= tHigh {
				nConf++
			}
			out.Local = append(out.Local, box(b))
		}
		msgBytes := msgHeader + detBytes*nConf

		var sent, nCrops int
		var tEnc, tRPC, tHeavy, tMec float64
		switch *mode {
		case "m3":
			sent = msgBytes

		case "m1":
			pl, err := veh.EncodeFull(ctx, &pb.EncodeRequest{Scale: float32(*scale),
				Quality: int32(*quality)})
			if err != nil {
				log.Fatalf("EncodeFull: %v", err)
			}
			tEnc = pl.TEncodeMs
			sent = len(pl.Jpeg)
			t1 := time.Now()
			rep, err := mec.Offload(ctx, &pb.OffloadRequest{Rec: info.Rec, Frame: info.Frame,
				Mode: pb.Mode_FULL, Jpeg: pl.Jpeg, Scale: float32(*scale)})
			if err != nil {
				log.Fatalf("Offload: %v", err)
			}
			tRPC = ms(time.Since(t1))
			tHeavy, tMec = rep.THeavyMs, rep.TMecMs
			for _, b := range rep.Boxes {
				out.Full = append(out.Full, box(b))
			}

		case "m2":
			sent = msgBytes
			var crops []*pb.Crop
			for _, c := range info.Candidates {
				if float64(c.Cand.Score) >= *thr {
					crops = append(crops, c)
					sent += len(c.Jpeg)
				}
			}
			nCrops = len(crops)
			if nCrops > 0 {
				t1 := time.Now()
				rep, err := mec.Offload(ctx, &pb.OffloadRequest{Rec: info.Rec,
					Frame: info.Frame, Mode: pb.Mode_CROPS, Crops: crops})
				if err != nil {
					log.Fatalf("Offload: %v", err)
				}
				tRPC = ms(time.Since(t1))
				tHeavy, tMec = rep.THeavyMs, rep.TMecMs
				for i, cr := range rep.CropResults {
					co := cropOut{Cand: box(crops[i].Cand), Found: cr.Found}
					if cr.Found && cr.Box != nil {
						co.Box = box(cr.Box)
					}
					out.Crops = append(out.Crops, co)
				}
			}
		}

		e2e := ms(time.Since(t0))
		miss := e2e > *deadline
		if miss {
			misses++
		}
		e2es = append(e2es, e2e)
		totalBytes += sent

		w.Write([]string{info.Rec, strconv.Itoa(int(info.Frame)), f2(info.SimTime),
			strconv.FormatBool(info.InTunnel), *mode, strconv.Itoa(sent), strconv.Itoa(nConf),
			strconv.Itoa(nCrops), f2(tNext), f2(info.TLightMs), f2(info.TPrepMs), f2(tEnc),
			f2(tRPC), f2(tHeavy), f2(tMec), f2(e2e), strconv.FormatBool(miss)})
		if err := enc.Encode(out); err != nil {
			log.Fatal(err)
		}
		if len(e2es)%250 == 0 {
			log.Printf("%s: %d kare, son e2e %.1f ms", *name, len(e2es), e2e)
		}
	}
	w.Flush()
	if err := w.Error(); err != nil {
		log.Fatal(err)
	}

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
	fmt.Printf("%s: %d kare, %.2f KB/kare, e2e ort %.1f ms, p95 %.1f ms, ihlal %%%.1f (D=%.0f ms)\n",
		*name, n, float64(totalBytes)/float64(n)/1000, sum/float64(n), p95,
		100*float64(misses)/float64(n), *deadline)
}
