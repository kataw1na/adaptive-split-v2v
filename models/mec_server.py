"""MEC tarafi Python servisi (gRPC, port 50052): agir model (YOLOv8x, GPU).
FULL: JPEG kareyi isler. CROPS: her kirpintida aday kutuyu dogrular (IoU >= 0.3).
Varsayilan FP16 (yari hassasiyet); --fp32 ile tam hassasiyet."""
import argparse
import sys
import time
from concurrent import futures
from pathlib import Path

import cv2
import grpc
import numpy as np
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "proto"))
import split_pb2 as pb  # noqa: E402
import split_pb2_grpc as rpc  # noqa: E402
from models.common import iou, to_boxes  # noqa: E402

VERIFY_IOU = 0.3


def box_pb(cls, score, box):
    return pb.Box(cls=cls, score=score, x1=box[0], y1=box[1], x2=box[2], y2=box[3])


def decode(data):
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


class Heavy(rpc.HeavyServicer):
    def __init__(self, device, half):
        self.device = device
        self.prec = {"quantize": 16} if half else {}   # FP16 (eski adi: half=True)
        self.model = YOLO(str(ROOT / "models/yolov8x.pt"))
        for shape in ((720, 1280, 3), (360, 640, 3)):   # tam ve yarim cozunurluk
            for _ in range(3):
                self.model.predict(np.zeros(shape, np.uint8), device=device, **self.prec, verbose=False)
        for _ in range(3):
            self.model.predict([np.zeros((96, 96, 3), np.uint8)] * 4, device=device, imgsz=320,
                               **self.prec, verbose=False)

    def Detect(self, request, context):
        t0 = time.perf_counter()
        reply = pb.OffloadReply()
        if request.mode == pb.FULL:
            sc = request.scale if request.scale > 0 else 1.0
            res = self.model.predict(decode(request.jpeg), device=self.device, conf=0.001,
                                     **self.prec, verbose=False)[0]
            reply.boxes.extend(box_pb(*b) for b in to_boxes(res, scale=1.0 / sc))
        elif request.mode == pb.CROPS and request.crops:
            imgs = [decode(c.jpeg) for c in request.crops]
            results = self.model.predict(imgs, device=self.device, imgsz=320, conf=0.001,
                                         **self.prec, verbose=False)
            for c, res in zip(request.crops, results):
                cand = np.array([c.cand.x1, c.cand.y1, c.cand.x2, c.cand.y2])
                best, best_s = None, 0.0
                for d in to_boxes(res, ox=c.x1, oy=c.y1):
                    v = iou(cand, np.array([d[2]]))[0]
                    if v >= VERIFY_IOU and d[1] * v > best_s:
                        best, best_s = d, d[1] * v
                cr = pb.CropResult(found=best is not None)
                if best is not None:
                    cr.box.CopyFrom(box_pb(*best))
                reply.crop_results.append(cr)
        reply.t_heavy_ms = (time.perf_counter() - t0) * 1000
        return reply


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=50052)
    p.add_argument("--device", default="0")
    p.add_argument("--fp32", action="store_true", help="FP16 yerine tam hassasiyet")
    args = p.parse_args()
    half = not args.fp32
    device = int(args.device) if args.device.isdigit() else args.device

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=1),
                         options=[("grpc.max_send_message_length", 16 << 20),
                                  ("grpc.max_receive_message_length", 16 << 20)])
    rpc.add_HeavyServicer_to_server(Heavy(device, half), server)
    server.add_insecure_port(f"0.0.0.0:{args.port}")
    server.start()
    print(f"Heavy servisi :{args.port} hazir (cihaz {device}, {'FP16' if half else 'FP32'})",
          flush=True)
    server.wait_for_termination()


if __name__ == "__main__":
    main()
