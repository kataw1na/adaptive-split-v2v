"""Faz 2 / adim 1: YOLO n (CPU, arac) ve x (GPU, MEC) icin sure ve mAP@0.5."""
import argparse
import csv
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from ultralytics import YOLO

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vpi import Recording  # noqa: E402

GT_MAP = {"person": "person", "car": "vehicle", "truck": "vehicle", "bus": "vehicle",
          "motorcycle": "cycle", "bicycle": "cycle"}
COCO_MAP = {0: "person", 2: "vehicle", 5: "vehicle", 7: "vehicle", 1: "cycle", 3: "cycle"}
EVAL_CLASSES = ["person", "vehicle", "cycle"]
MIN_PRED_AREA = 100  # GT'deki 100 piksel esigiyle tutarli
MODELS = {"n_cpu": ("models/yolov8n.pt", "cpu"), "x_gpu": ("models/yolov8x.pt", 0)}
OUT = Path("experiments/out")


def iou(b, g):
    x1, y1 = np.maximum(b[0], g[:, 0]), np.maximum(b[1], g[:, 1])
    x2, y2 = np.minimum(b[2], g[:, 2]), np.minimum(b[3], g[:, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    area_g = (g[:, 2] - g[:, 0]) * (g[:, 3] - g[:, 1])
    return inter / (area_b + area_g - inter + 1e-9)


def average_precision(preds, gts, thr=0.5):
    """VOC tarzi AP. preds: [(key, skor, kutu)], gts: {key: [kutu]}"""
    g = {k: np.array(v, dtype=float) for k, v in gts.items() if v}
    n_gt = sum(len(v) for v in g.values())
    if n_gt == 0:
        return float("nan"), 0
    preds = sorted(preds, key=lambda p: -p[1])
    used = {k: np.zeros(len(v), bool) for k, v in g.items()}
    tp = np.zeros(len(preds))
    for j, (k, _, box) in enumerate(preds):
        if k in g:
            ious = iou(np.array(box), g[k])
            m = int(ious.argmax())
            if ious[m] >= thr and not used[k][m]:
                tp[j], used[k][m] = 1, True
    ctp, cfp = np.cumsum(tp), np.cumsum(1 - tp)
    rec = ctp / n_gt
    prec = ctp / np.maximum(ctp + cfp, 1e-9)
    mrec, mpre = np.r_[0.0, rec, 1.0], np.r_[0.0, prec, 0.0]
    for i in range(len(mpre) - 2, -1, -1):
        mpre[i] = max(mpre[i], mpre[i + 1])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    return float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1])), n_gt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--recs", nargs="+",
                   default=[f"data/recordings/tunnel_s{i}" for i in range(1, 6)])
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--limit", type=int, default=0, help="kayit basina en fazla kare (test)")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"CPU thread: {torch.get_num_threads()}, GPU: {torch.cuda.get_device_name(0)}")

    models = {k: YOLO(path) for k, (path, _) in MODELS.items()}
    dummy = np.zeros((720, 1280, 3), np.uint8)
    for k, (_, dev) in MODELS.items():
        for _ in range(3):
            models[k].predict(dummy, device=dev, imgsz=args.imgsz, verbose=False)

    preds = {k: defaultdict(list) for k in MODELS}
    gts = defaultdict(lambda: defaultdict(list))
    times = {k: [] for k in MODELS}
    rows = {k: [] for k in MODELS}
    tunnel = set()

    for rp in args.recs:
        rec = Recording(rp)
        for n, fr in enumerate(rec.camera_stream()):
            if args.limit and n >= args.limit:
                break
            key = (rec.path.name, fr.index)
            if fr.in_tunnel:
                tunnel.add(key)
            for name, x1, y1, x2, y2 in rec.ground_truth(fr.index):
                gts[GT_MAP[name]][key].append((x1, y1, x2, y2))
            for k, (_, dev) in MODELS.items():
                t0 = time.perf_counter()
                res = models[k].predict(fr.image, device=dev, imgsz=args.imgsz,
                                        conf=0.001, verbose=False)[0]
                times[k].append((time.perf_counter() - t0) * 1000)
                bx = res.boxes
                for box, s, c in zip(bx.xyxy.cpu().numpy(), bx.conf.cpu().numpy(),
                                     bx.cls.cpu().numpy().astype(int)):
                    ec = COCO_MAP.get(int(c))
                    a, b, cc, d = (float(v) for v in box)
                    if ec is None or (cc - a) * (d - b) < MIN_PRED_AREA:
                        continue
                    preds[k][ec].append((key, float(s), (a, b, cc, d)))
                    rows[k].append([rec.path.name, fr.index, ec, round(float(s), 4),
                                    round(a, 1), round(b, 1), round(cc, 1), round(d, 1)])
        print(f"{rec.path.name}: tamam")

    scopes = {"hepsi": lambda k: True, "tunel": lambda k: k in tunnel,
              "disari": lambda k: k not in tunnel}
    summary = []
    print()
    for k in MODELS:
        t = np.array(times[k])
        print(f"== {k}: ort {t.mean():.1f} ms, p95 {np.percentile(t, 95):.1f} ms, "
              f"{len(t)} kare")
        for scope, sel in scopes.items():
            aps = []
            parts = []
            for c in EVAL_CLASSES:
                ap, ng = average_precision([q for q in preds[k][c] if sel(q[0])],
                                           {kk: v for kk, v in gts[c].items() if sel(kk)})
                parts.append(f"{c} {ap:.3f} ({ng})")
                if not np.isnan(ap):
                    aps.append(ap)
                summary.append([k, scope, c, round(ap, 4), ng])
            m = float(np.mean(aps)) if aps else float("nan")
            summary.append([k, scope, "mAP", round(m, 4), ""])
            print(f"  {scope:6s} mAP@0.5 {m:.3f} | " + ", ".join(parts))
        summary.append([k, "sure", "ort_ms", round(t.mean(), 1), ""])
        summary.append([k, "sure", "p95_ms", round(np.percentile(t, 95), 1), ""])
        with open(OUT / f"preds_{k}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["rec", "frame", "cls", "score", "x1", "y1", "x2", "y2"])
            w.writerows(rows[k])

    with open(OUT / "profile_summary.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "scope", "metric", "value", "n_gt"])
        w.writerows(summary)
    print(f"\nKaydedildi: {OUT}/profile_summary.csv, preds_*.csv")


if __name__ == "__main__":
    main()
