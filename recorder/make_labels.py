"""Instance segmentation karelerinden 2B ground-truth kutulari cikarir."""
import argparse
import csv
import random
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

# CARLA semantik etiketi -> (COCO sinif no, ad). Rider (13) person sayilir.
CLASSES = {
    12: (0, "person"), 13: (0, "person"), 14: (2, "car"), 15: (7, "truck"),
    16: (5, "bus"), 18: (3, "motorcycle"), 19: (1, "bicycle"),
}
TAG_NAMES = {
    0: "unlabeled", 1: "road", 2: "sidewalk", 3: "building", 4: "wall", 5: "fence",
    6: "pole", 7: "traffic_light", 8: "traffic_sign", 9: "vegetation", 10: "terrain",
    11: "sky", 12: "pedestrian", 13: "rider", 14: "car", 15: "truck", 16: "bus",
    17: "train", 18: "motorcycle", 19: "bicycle", 20: "static", 21: "dynamic",
    22: "other", 23: "water", 24: "road_line", 25: "ground", 26: "bridge",
    27: "rail_track", 28: "guard_rail",
}
COLORS = {"person": (0, 0, 255), "car": (0, 255, 0), "truck": (255, 128, 0),
          "bus": (255, 0, 255), "motorcycle": (0, 255, 255), "bicycle": (255, 255, 0)}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("rec", help="ornek: data/recordings/tunnel_s1")
    p.add_argument("--min-px", type=int, default=100)
    p.add_argument("--min-h", type=int, default=8)
    p.add_argument("--vis", default="", help="cizilecek kareler, ornek: 471,516")
    p.add_argument("--vis-random", type=int, default=6)
    return p.parse_args()


def boxes_from_inst(img, min_px, min_h):
    """img: BGR(A). R = semantik etiket, G+B = nesne kimligi."""
    tag = img[..., 2]
    ys, xs = np.nonzero(np.isin(tag, list(CLASSES)))
    if ys.size == 0:
        return []
    key = ((tag[ys, xs].astype(np.int64) << 16)
           | (img[ys, xs, 1].astype(np.int64) << 8)
           | img[ys, xs, 0].astype(np.int64))
    order = np.argsort(key, kind="stable")
    key, ys, xs = key[order], ys[order], xs[order]
    starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    counts = np.diff(np.r_[starts, key.size])
    x1, x2 = np.minimum.reduceat(xs, starts), np.maximum.reduceat(xs, starts)
    y1, y2 = np.minimum.reduceat(ys, starts), np.maximum.reduceat(ys, starts)
    out = []
    for k, n, a, b, c, d in zip(key[starts], counts, x1, y1, x2, y2):
        if n < min_px or d - b + 1 < min_h:
            continue
        cls, name = CLASSES[int(k >> 16)]
        out.append((cls, name, int(a), int(b), int(c) + 1, int(d) + 1, int(n), int(k & 0xFFFF)))
    return out


def print_tag_histogram(img):
    tags, counts = np.unique(img[..., 2], return_counts=True)
    total = counts.sum()
    print("Ilk karede semantik etiketler (cozumleme kontrolu):")
    for t, c in sorted(zip(tags, counts), key=lambda x: -x[1])[:10]:
        print(f"  {int(t):3d} {TAG_NAMES.get(int(t), '?'):14s} %{100 * c / total:5.1f}")


def main():
    args = parse_args()
    rec = Path(args.rec)
    files = sorted((rec / "ego/inst").glob("*.png"))
    if not files:
        raise SystemExit(f"{rec}/ego/inst bos")

    in_tunnel = {}
    with open(rec / "poses.csv") as f:
        for row in csv.DictReader(f):
            in_tunnel[int(row["frame"])] = int(row["ego_in_tunnel"])

    vis = {int(x) for x in args.vis.split(",") if x.strip()}
    vis |= set(random.Random(0).sample(range(len(files)), min(args.vis_random, len(files))))
    (rec / "vis").mkdir(exist_ok=True)

    per_class, boxes_in, boxes_out, frames_in, frames_out, empty = Counter(), 0, 0, 0, 0, 0
    with open(rec / "labels.csv", "w", newline="") as fo:
        w = csv.writer(fo)
        w.writerow(["frame", "cls", "name", "x1", "y1", "x2", "y2", "pixels", "inst_id"])
        for n, path in enumerate(files):
            i = int(path.stem)
            img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            if n == 0:
                print_tag_histogram(img)
            boxes = boxes_from_inst(img, args.min_px, args.min_h)
            for b in boxes:
                w.writerow([i, *b])
                per_class[b[1]] += 1
            if in_tunnel.get(i, 0):
                boxes_in += len(boxes)
                frames_in += 1
            else:
                boxes_out += len(boxes)
                frames_out += 1
            empty += not boxes

            if i in vis:
                rgb = cv2.imread(str(rec / f"ego/rgb/{i:06d}.png"))
                for _, name, a, b_, c, d, _, _ in boxes:
                    col = COLORS[name]
                    cv2.rectangle(rgb, (a, b_), (c, d), col, 2)
                    cv2.putText(rgb, name, (a, max(b_ - 4, 12)), cv2.FONT_HERSHEY_SIMPLEX,
                                0.5, col, 1, cv2.LINE_AA)
                tag = "TUNEL" if in_tunnel.get(i, 0) else "disari"
                cv2.putText(rgb, f"kare {i} {tag} {len(boxes)} kutu", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
                cv2.imwrite(str(rec / f"vis/{i:06d}.jpg"), rgb)

    total = boxes_in + boxes_out
    print(f"\n{len(files)} kare, {total} kutu, kutusuz kare: {empty}")
    print("Sinif dagilimi:", dict(per_class.most_common()))
    print(f"Kare basina kutu: tunel {boxes_in / max(frames_in, 1):.2f} "
          f"({frames_in} kare), disari {boxes_out / max(frames_out, 1):.2f} ({frames_out} kare)")
    print(f"Cizilen kareler: {sorted(vis)} -> {rec / 'vis'}")


if __name__ == "__main__":
    main()
