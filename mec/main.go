// MEC alicisi: aga acik gRPC yuzu. Araçtan gelen istegi yerel Python agir model
// servisine (Heavy) iletir, sonucu ve kendi toplam suresini araca dondurur.
package main

import (
	"context"
	"flag"
	"log"
	"net"
	"time"

	pb "bitirme/proto/splitpb"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
)

const maxMsg = 16 << 20

type mecServer struct {
	pb.UnimplementedMecServer
	heavy pb.HeavyClient
}

func (s *mecServer) Offload(ctx context.Context, req *pb.OffloadRequest) (*pb.OffloadReply, error) {
	t0 := time.Now()
	rep, err := s.heavy.Detect(ctx, req)
	if err != nil {
		return nil, err
	}
	rep.TMecMs = float64(time.Since(t0).Microseconds()) / 1000
	return rep, nil
}

func main() {
	listen := flag.String("listen", "0.0.0.0:50060", "aga acik adres")
	heavyAddr := flag.String("heavy", "localhost:50052", "Python agir model servisi")
	flag.Parse()

	conn, err := grpc.NewClient(*heavyAddr,
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithDefaultCallOptions(grpc.MaxCallRecvMsgSize(maxMsg), grpc.MaxCallSendMsgSize(maxMsg)))
	if err != nil {
		log.Fatalf("heavy baglantisi: %v", err)
	}
	defer conn.Close()

	lis, err := net.Listen("tcp", *listen)
	if err != nil {
		log.Fatalf("dinleme: %v", err)
	}
	srv := grpc.NewServer(grpc.MaxRecvMsgSize(maxMsg), grpc.MaxSendMsgSize(maxMsg))
	pb.RegisterMecServer(srv, &mecServer{heavy: pb.NewHeavyClient(conn)})
	log.Printf("MEC alici %s hazir, agir model: %s", *listen, *heavyAddr)
	if err := srv.Serve(lis); err != nil {
		log.Fatal(err)
	}
}
