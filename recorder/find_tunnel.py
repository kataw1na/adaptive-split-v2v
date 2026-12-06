"""Town03'te ustu kapali yol kesimlerini (tunel) ray cast ile bulur."""
import csv
import time
from collections import defaultdict
from pathlib import Path

import carla
import cv2
import numpy as np

from carla_utils import connect, load_town03

STEP_M = 2.0        # waypoint araligi
RAY_FROM_M = 2.5    # isin baslangici (yol ustu)
RAY_TO_M = 25.0     # isin bitisi
MIN_POINTS = 10     # bundan kisa kesimleri raporlama
OUT = Path("data/tunnel")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    world = load_town03(connect())
    time.sleep(3.0)

    rows = []
    for wp in world.get_map().generate_waypoints(STEP_M):
        loc = wp.transform.location
        hits = world.cast_ray(
            carla.Location(loc.x, loc.y, loc.z + RAY_FROM_M),
            carla.Location(loc.x, loc.y, loc.z + RAY_TO_M),
        )
        label = str(hits[0].label) if hits else ""
        rows.append((wp.road_id, wp.lane_id, round(wp.s, 1),
                     round(loc.x, 2), round(loc.y, 2), round(loc.z, 2),
                     int(bool(hits)), label))

    with open(OUT / "tunnel_waypoints.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["road_id", "lane_id", "s", "x", "y", "z", "covered", "label"])
        w.writerows(rows)

    # Yol bazinda ozet
    stats = defaultdict(lambda: {"n": 0, "cov": 0, "labels": set(), "xy": []})
    for road, _, _, x, y, _, cov, label in rows:
        s = stats[road]
        s["n"] += 1
        s["cov"] += cov
        if cov:
            s["labels"].add(label)
            s["xy"].append((x, y))

    print(f"Toplam waypoint: {len(rows)}, ustu kapali: {sum(r[6] for r in rows)}")
    print("road_id  nokta  kapali%  etiketler")
    covered_roads = []
    for road, s in sorted(stats.items(), key=lambda kv: -kv[1]["cov"]):
        if s["cov"] < MIN_POINTS:
            continue
        oran = 100.0 * s["cov"] / s["n"]
        covered_roads.append(road)
        print(f"{road:7d}  {s['n']:5d}  {oran:6.1f}  {sorted(s['labels'])}")

    # Kus bakisi harita: gri = acik, kirmizi = ustu kapali
    xy = np.array([(r[3], r[4]) for r in rows])
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    scale = 1100.0 / (hi - lo).max()
    pad = 50
    size = ((hi - lo) * scale + 2 * pad).astype(int)
    img = np.full((size[1], size[0], 3), 255, np.uint8)

    def px(x, y):
        return int((x - lo[0]) * scale + pad), int((y - lo[1]) * scale + pad)

    for r in rows:
        cv2.circle(img, px(r[3], r[4]), 2, (0, 0, 255) if r[6] else (190, 190, 190), -1)
    for road in covered_roads:
        mx, my = np.mean(stats[road]["xy"], axis=0)
        cv2.putText(img, str(road), px(mx, my), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(OUT / "tunnel_map.png"), img)
    print("Yazildi:", OUT / "tunnel_waypoints.csv", OUT / "tunnel_map.png")


if __name__ == "__main__":
    main()
