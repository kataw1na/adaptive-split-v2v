"""Arac tarafi Python servisi (gRPC, port 50051).
VPI'dan kareyi alir, hafif modeli CPU'da calistirir, aday kirpintilari hazirlar,
istenirse kareyi JPEG olarak kodlar. Karar vermez: karari Go proxy verir.

Kareler arka planda onceden okunur (gercek kamerada kare bellekte hazir gelir),
boylece olculen sure diskten PNG okumayi icermez."""
import argparse
import queue
import sys
import threading
import time
from concurrent import futures
from pathlib import Path

import cv2
import grpc
import numpy as np
import torch
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "proto"))
import split_pb2 as pb  # noqa: E402
import split_pb2_grpc as rpc  # noqa: E402
from models.common import crop_region, to_boxes  # noqa: E402
from vpi import Recording  # noqa: E402

T_LOW, T_HIGH = 0.02, 0.5   # bu aralik aday (Faz 2'deki en genis crop ayari)
MAX_CROPS = 20
CROP_Q = 90


def box_pb(cls, score, box):
    return pb.Box(cls=cls, score=score, x1=box[0], y1=box[1], x2=box[2], y2=box[3])


class Vehicle(rpc.VehicleServicer):
    def __init__(self, recs, threads):
        torch.set_num_threads(threads)
        self.model = YOLO(str(ROOT / "models/yolov8n.pt"))
        self.model.predict(np.zeros((720, 1280, 3), np.uint8), device="cpu", verbose=False)
        self.recs = recs
        self.gen = 0
        self.current = None
        self._start()

    # --- arka planda kare okuma -------------------------------------------
    def _start(self):
        self.gen += 1
        self.q = queue.Queue(maxsize=4)
        threading.Thread(target=self._reader, args=(self.gen, self.q), daemon=True).start()

    def _put(self, gen, q, item):
        while gen == self.gen:
            try:
                q.put(item, timeout=0.5)
                return True
            except queue.Full:
                continue
        return False

    def _reader(self, gen, q):
        for rp in self.recs:
            rec = Recording(rp)
            for fr in rec.camera_stream():
                if not self._put(gen, q, (rec.path.name, fr)):
                    return
        self._put(gen, q, None)

    # --- RPC'ler ------------------------------------------------------------
    def Reset(self, request, context):
        self._start()
        self.current = None
        return pb.FrameInfo()

    def Next(self, request, context):
        item = self.q.get()
        if item is None:
            self.q.put(None)
            return pb.FrameInfo(end=True)
        name, fr = item
        img = fr.image
        self.current = img
        h, w = img.shape[:2]

        t0 = time.perf_counter()
        res = self.model.predict(img, device="cpu", conf=0.001, verbose=False)[0]
        local = to_boxes(res)
        t1 = time.perf_counter()

        cands = sorted((b for b in local if T_LOW <= b[1] < T_HIGH), key=lambda b: -b[1])
        crops = []
        for cls, s, box in cands[:MAX_CROPS]:
            x1, y1, x2, y2 = crop_region(box, w, h)
            _, enc = cv2.imencode(".jpg", img[y1:y2, x1:x2], [cv2.IMWRITE_JPEG_QUALITY, CROP_Q])
            crops.append(pb.Crop(x1=x1, y1=y1, x2=x2, y2=y2, jpeg=enc.tobytes(),
                                 cand=box_pb(cls, s, box)))
        t2 = time.perf_counter()

        return pb.FrameInfo(
            rec=name, frame=fr.index, sim_time=fr.t, in_tunnel=fr.in_tunnel,
            ego_x=float(fr.pose["ego_x"]), ego_y=float(fr.pose["ego_y"]),
            width=w, height=h,
            local=[box_pb(*b) for b in local], candidates=crops,
            t_light_ms=(t1 - t0) * 1000, t_prep_ms=(t2 - t1) * 1000)

    def EncodeFull(self, request, context):
        img = self.current
        if img is None:
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, "once Next cagrilmali")
        t0 = time.perf_counter()
        sc = request.scale if request.scale > 0 else 1.0
        if sc < 0.999:
            h, w = img.shape[:2]
            img = cv2.resize(img, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
        _, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, request.quality])
        return pb.Payload(jpeg=enc.tobytes(), t_encode_ms=(time.perf_counter() - t0) * 1000)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--recs", nargs="+",
                   default=[f"data/recordings/tunnel_s{i}" for i in range(1, 6)])
    p.add_argument("--port", type=int, default=50051)
    p.add_argument("--threads", type=int, default=6, help="hafif modelin CPU thread sayisi")
    args = p.parse_args()

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=1),
                         options=[("grpc.max_send_message_length", 16 << 20),
                                  ("grpc.max_receive_message_length", 16 << 20)])
    rpc.add_VehicleServicer_to_server(Vehicle(args.recs, args.threads), server)
    server.add_insecure_port(f"0.0.0.0:{args.port}")
    server.start()
    print(f"Vehicle servisi :{args.port} hazir ({len(args.recs)} kayit)", flush=True)
    server.wait_for_termination()


if __name__ == "__main__":
    main()
