"""Model servislerinin ortak yardimcilari."""
import numpy as np

# COCO sinif no -> degerlendirme sinifi
COCO_MAP = {0: "person", 2: "vehicle", 5: "vehicle", 7: "vehicle", 1: "cycle", 3: "cycle"}
MIN_PRED_AREA = 100
PAD = 0.5       # kirpintida kutunun her yanina boyutunun %50'si
MIN_CROP = 64


def to_boxes(res, scale=1.0, ox=0.0, oy=0.0):
    """Ultralytics sonucunu [(sinif, skor, (x1, y1, x2, y2))] listesine cevirir."""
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


def iou(b, g):
    x1, y1 = np.maximum(b[0], g[:, 0]), np.maximum(b[1], g[:, 1])
    x2, y2 = np.minimum(b[2], g[:, 2]), np.minimum(b[3], g[:, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    area_g = (g[:, 2] - g[:, 0]) * (g[:, 3] - g[:, 1])
    return inter / (area_b + area_g - inter + 1e-9)
