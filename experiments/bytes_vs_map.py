"""Faz 2 / adim 2 (karar kapisi): ayni bayt butcesinde tam kare JPEG mi, cascade + crop mu,
yoksa ikisinin karisimi (dusuk kaliteli arka plan + yuksek kaliteli kirpinti) mi?"""
import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import matplotlib
import numpy as np
from ultralytics import YOLO

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vpi import Recording  # noqa: E402
from profile_models import (COCO_MAP, EVAL_CLASSES, GT_MAP, MIN_PRED_AREA,  # noqa: E402
                            average_precision, iou)

OUT = Path("experiments/out")
JPEG_CONFIGS = [(1.0, q) for q in (10, 30, 50, 70, 90)] + [(0.5, q) for q in (10, 20, 30, 70)]
HYBRID_BG = [(0.5, 10), (0.5, 20)]  # hibritte arka plan olarak giden kare
T_HIGH = 0.5                        # bunun ustu arac tarafinda kesin kabul
T_LOWS = [0.3, 0.2, 0.1, 0.05, 0.02]
MAX_CROPS = 20
CROP_Q = 90
PAD = 0.5                           # kutunun her yanina boyutunun %50'si
MIN_CROP = 64
MSG_HEADER, DET_BYTES = 16, 12      # cikarim mesaji: baslik + tespit basina


def load_n_preds(path):
    d = defaultdict(list)
    with open(path) as f:
        for r in csv.DictReader(f):
            d[(r["rec"], int(r["frame"]))].append(
                (r["cls"], float(r["score"]),
                 (float(r["x1"]), float(r["y1"]), float(r["x2"]), float(r["y2"]))))
    return d


def to_dets(res, scale=1.0, ox=0.0, oy=0.0):
    out = []
    b = res.boxes
    for box, s, c in zip(b.xyxy.cpu().numpy(), b.conf.cpu().numpy(),
                         b.cls.cpu().numpy().astype(int)):
        ec = COCO_MAP.get(int(c))
        if ec is None:
            continue
        x1, y1, x2, y2 = (float(v) * scale for v in box)
        x1, x2, y1, y2 = x1 + ox, x2 + ox, y1 + oy, y2 + oy
        if (x2 - x1) * (y2 - y1) < MIN_PRED_AREA:
            continue
        out.append((ec, float(s), (x1, y1, x2, y2)))
    return out


def crop_region(box, w_img, h_img):
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    pw, ph = max(w * PAD, (MIN_CROP - w) / 2), max(h * PAD, (MIN_CROP - h) / 2)
    return (int(max(0, x1 - pw)), int(max(0, y1 - ph)),
            int(min(w_img, x2 + pw)), int(min(h_img, y2 + ph)))


def nms(dets, thr=0.5):
    out = []
    for c in EVAL_CLASSES:
        keep = []
        for d in sorted((d for d in dets if d[0] == c), key=lambda d: -d[1]):
            if keep and iou(np.array(d[2]), np.array([k[2] for k in keep])).max() >= thr:
                continue
            keep.append(d)
        out += keep
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--recs", nargs="+",
                   default=[f"data/recordings/tunnel_s{i}" for i in range(1, 6)])
    p.add_argument("--stride", type=int, default=2, help="her N. akis karesi")
    p.add_argument("--limit", type=int, default=0, help="kayit basina en fazla kare (test)")
    args = p.parse_args()

    heavy = YOLO("models/yolov8x.pt")
    npreds = load_n_preds(OUT / "preds_n_cpu.csv")
    dets = defaultdict(dict)
    nbytes, ratio = defaultdict(list), defaultdict(list)
    gts = defaultdict(lambda: defaultdict(list))
    tunnel, frame_rows = set(), []

    for rp in args.recs:
        rec = Recording(rp)
        done = 0
        for n, fr in enumerate(rec.camera_stream()):
            if n % args.stride:
                continue
            if args.limit and done >= args.limit:
                break
            done += 1
            key = (rec.path.name, fr.index)
            if fr.in_tunnel:
                tunnel.add(key)
            for name, x1, y1, x2, y2 in rec.ground_truth(fr.index):
                gts[GT_MAP[name]][key].append((x1, y1, x2, y2))
            img = fr.image
            h_img, w_img = img.shape[:2]

            # A) Tam kare JPEG -> x
            frame_jpeg = {}
            for sc, q in JPEG_CONFIGS:
                src = img if sc == 1.0 else cv2.resize(
                    img, (int(w_img * sc), int(h_img * sc)), interpolation=cv2.INTER_AREA)
                _, enc = cv2.imencode(".jpg", src, [cv2.IMWRITE_JPEG_QUALITY, q])
                res = heavy.predict(cv2.imdecode(enc, cv2.IMREAD_COLOR), device=0,
                                    conf=0.001, verbose=False)[0]
                m = f"jpeg_s{sc}_q{q}"
                jd = to_dets(res, scale=1.0 / sc)
                dets[m][key] = jd
                nbytes[m].append(len(enc))
                ratio[m].append(1.0)
                frame_jpeg[(sc, q)] = (jd, len(enc))

            # B) Cascade + crop
            nd = npreds.get(key, [])
            n_local = sum(1 for d in nd if d[1] >= T_HIGH)
            msg = MSG_HEADER + DET_BYTES * n_local
            cand = sorted((i for i, d in enumerate(nd) if T_LOWS[-1] <= d[1] < T_HIGH),
                          key=lambda i: -nd[i][1])[:MAX_CROPS]
            crops, info = [], []
            for i in cand:
                cx1, cy1, cx2, cy2 = crop_region(nd[i][2], w_img, h_img)
                _, enc = cv2.imencode(".jpg", img[cy1:cy2, cx1:cx2],
                                      [cv2.IMWRITE_JPEG_QUALITY, CROP_Q])
                crops.append(cv2.imdecode(enc, cv2.IMREAD_COLOR))
                info.append((i, (cx1, cy1, cx2, cy2), len(enc)))
            verified = {}
            if crops:
                results = heavy.predict(crops, device=0, imgsz=320, conf=0.001, verbose=False)
                for (i, (cx1, cy1, _, _), _), res in zip(info, results):
                    best, best_s = None, 0.0
                    for d in to_dets(res, ox=cx1, oy=cy1):
                        v = iou(np.array(nd[i][2]), np.array([d[2]]))[0]
                        if v >= 0.3 and d[1] * v > best_s:
                            best, best_s = d, d[1] * v
                    verified[i] = best

            for t in T_LOWS:
                sent = [(i, reg, nb) for i, reg, nb in info if nd[i][1] >= t]
                sent_ids = {i for i, _, _ in sent}
                combined = [d for j, d in enumerate(nd) if j not in sent_ids]
                combined += [verified[i] for i in sent_ids if verified[i] is not None]
                m = f"crop_t{t}"
                dets[m][key] = nms(combined)
                b = msg + sum(nb for _, _, nb in sent)
                area = sum((r[2] - r[0]) * (r[3] - r[1]) for _, r, _ in sent)
                nbytes[m].append(b)
                ratio[m].append(min(area / (w_img * h_img), 1.0))
                frame_rows.append([m, rec.path.name, fr.index, b,
                                   round(area / (w_img * h_img), 4), len(sent)])

                # D) Hibrit: dusuk kaliteli arka plan + yuksek kaliteli kirpintilar
                for sc, q in HYBRID_BG:
                    bg_dets, bg_bytes = frame_jpeg[(sc, q)]
                    mh = f"hybrid_q{q}_t{t}"
                    dets[mh][key] = nms(combined + bg_dets)
                    nbytes[mh].append(b + bg_bytes)
                    ratio[mh].append(1.0)

            # C) Yalnizca yerel (M3)
            dets["local_only"][key] = nd
            nbytes["local_only"].append(msg)
            ratio["local_only"].append(0.0)
        print(f"{rec.path.name}: {done} kare")

    def evaluate(dmap, sel):
        aps = []
        for c in EVAL_CLASSES:
            preds = [(k, s, b) for k, ds in dmap.items() if sel(k) for cc, s, b in ds if cc == c]
            ap, _ = average_precision(preds, {k: v for k, v in gts[c].items() if sel(k)})
            if not np.isnan(ap):
                aps.append(ap)
        return float(np.mean(aps))

    results = []
    for m in dets:
        results.append((m, np.mean(nbytes[m]) / 1000, np.mean(ratio[m]),
                        evaluate(dets[m], lambda k: True),
                        evaluate(dets[m], lambda k: k in tunnel)))
    results.sort(key=lambda r: r[1])

    print(f"\n{'yontem':18s} {'KB/kare':>9s} {'r':>6s} {'mAP':>6s} {'tunel':>6s}")
    for m, kb, r, a, t in results:
        print(f"{m:18s} {kb:9.2f} {r:6.3f} {a:6.3f} {t:6.3f}")

    with open(OUT / "bytes_vs_map.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["method", "kb_per_frame", "r", "map_all", "map_tunnel"])
        w.writerows([[m, round(kb, 3), round(r, 4), round(a, 4), round(t, 4)]
                     for m, kb, r, a, t in results])
    with open(OUT / "crop_frames.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["method", "rec", "frame", "bytes", "r", "n_crops"])
        w.writerows(frame_rows)

    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    for prefix, label, style in (("jpeg_s1.0", "Tam kare JPEG", "o-"),
                                 ("jpeg_s0.5", "Yarim cozunurluk JPEG", "s-"),
                                 ("crop", "Cascade + crop", "^-"),
                                 ("hybrid_q10", "Hibrit (arka plan q10 + crop)", "d-"),
                                 ("hybrid_q20", "Hibrit (arka plan q20 + crop)", "v-")):
        pts = [(kb, a) for m, kb, _, a, _ in results if m.startswith(prefix)]
        if pts:
            ax.plot(*zip(*pts), style, label=label)
    loc = [(kb, a) for m, kb, _, a, _ in results if m == "local_only"]
    ax.plot(*zip(*loc), "k*", markersize=12, label="Yalnizca yerel (n)")
    ax.set_xscale("log")
    ax.set_xlabel("Kare basina gonderilen veri (KB, log)")
    ax.set_ylabel("mAP@0.5")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "bytes_vs_map.png", dpi=150)
    print(f"\nKaydedildi: {OUT}/bytes_vs_map.csv, crop_frames.csv, bytes_vs_map.png")


if __name__ == "__main__":
    main()
