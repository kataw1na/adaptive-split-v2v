"""Python servislerinin smoke testi: Vehicle (50051) ve Heavy (50052) ayakta olmali."""
import sys
import time
from pathlib import Path

import grpc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "proto"))
import split_pb2 as pb  # noqa: E402
import split_pb2_grpc as rpc  # noqa: E402

OPTS = [("grpc.max_send_message_length", 16 << 20), ("grpc.max_receive_message_length", 16 << 20)]


def main():
    veh = rpc.VehicleStub(grpc.insecure_channel("localhost:50051", options=OPTS))
    heavy = rpc.HeavyStub(grpc.insecure_channel("localhost:50052", options=OPTS))

    for _ in range(3):
        t0 = time.perf_counter()
        f = veh.Next(pb.NextRequest())
        rt = (time.perf_counter() - t0) * 1000
        sure = sum(1 for b in f.local if b.score >= 0.5)
        crop_kb = sum(len(c.jpeg) for c in f.candidates) / 1000
        print(f"{f.rec} kare {f.frame}: tunel={f.in_tunnel} yerel(>=0.5)={sure} "
              f"aday={len(f.candidates)} ({crop_kb:.1f} KB) t_light={f.t_light_ms:.1f} ms "
              f"t_prep={f.t_prep_ms:.1f} ms rpc={rt:.1f} ms")

    for sc, q in ((0.5, 70), (1.0, 30)):
        pl = veh.EncodeFull(pb.EncodeRequest(scale=sc, quality=q))
        t0 = time.perf_counter()
        r = heavy.Detect(pb.OffloadRequest(rec=f.rec, frame=f.frame, mode=pb.FULL,
                                           jpeg=pl.jpeg, scale=sc))
        rt = (time.perf_counter() - t0) * 1000
        sure = sum(1 for b in r.boxes if b.score >= 0.5)
        print(f"FULL s{sc} q{q}: {len(pl.jpeg) / 1000:.1f} KB, kodlama {pl.t_encode_ms:.1f} ms, "
              f"x>=0.5: {sure}, t_heavy={r.t_heavy_ms:.1f} ms, rpc={rt:.1f} ms")

    if f.candidates:
        t0 = time.perf_counter()
        r = heavy.Detect(pb.OffloadRequest(rec=f.rec, frame=f.frame, mode=pb.CROPS,
                                           crops=f.candidates))
        rt = (time.perf_counter() - t0) * 1000
        ok = sum(1 for c in r.crop_results if c.found)
        print(f"CROPS: {len(f.candidates)} kirpinti, {ok} dogrulandi, "
              f"t_heavy={r.t_heavy_ms:.1f} ms, rpc={rt:.1f} ms")
    else:
        print("CROPS: bu karede aday yok")


if __name__ == "__main__":
    main()
