"""VPI benzeri sensor arayuzu: kayitli bir surusu canli sensor akisi gibi verir.
Ust katmanlar CARLA'ya degil bu arayuze baglidir."""
import argparse
import csv
import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Frame:
    index: int            # kayittaki kare no (20 FPS ekseninde)
    t: float              # akisin basindan beri gecen sim zamani (s)
    image: np.ndarray     # BGR, 720x1280x3
    in_tunnel: bool
    pose: dict = field(repr=False)


class Recording:
    def __init__(self, path, fps=10, trim_stop=True):
        self.path = Path(path)
        self.meta = json.loads((self.path / "meta.json").read_text())
        rec_fps = self.meta["fps"]
        if rec_fps % fps:
            raise ValueError(f"{fps} FPS, {rec_fps} FPS kayittan tam bolunmuyor")
        self.fps = fps
        self.stride = rec_fps // fps

        with open(self.path / "poses.csv") as f:
            self.poses = list(csv.DictReader(f))
        end = len(self.poses)
        if trim_stop:
            moving = [i for i, p in enumerate(self.poses) if float(p["ego_kmh"]) > 1.0]
            if moving:
                end = moving[-1] + 1
        self.indices = list(range(0, end, self.stride))
        self.labels = self._load_labels()

    def _load_labels(self):
        labels = defaultdict(list)
        path = self.path / "labels.csv"
        if path.exists():
            with open(path) as f:
                for r in csv.DictReader(f):
                    labels[int(r["frame"])].append(
                        (r["name"], int(r["x1"]), int(r["y1"]), int(r["x2"]), int(r["y2"])))
        return labels

    def __len__(self):
        return len(self.indices)

    def camera_stream(self, realtime=False):
        """Kareleri sirayla verir. realtime=True ise kare araligina uyar (canli akis)."""
        period = 1.0 / self.fps
        t_first = float(self.poses[self.indices[0]]["sim_time"])
        start = time.perf_counter()
        for k, i in enumerate(self.indices):
            if realtime:
                wait = start + k * period - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
            p = self.poses[i]
            img = cv2.imread(str(self.path / f"ego/rgb/{i:06d}.png"))
            yield Frame(i, float(p["sim_time"]) - t_first, img, p["ego_in_tunnel"] == "1", p)

    def pose_stream(self):
        """Yalnizca konumlar (goruntu okumadan): ag trace'i ve relay hesaplari icin."""
        for i in self.indices:
            yield self.poses[i]

    def ground_truth(self, index):
        return self.labels.get(index, [])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("rec")
    p.add_argument("--realtime", action="store_true")
    args = p.parse_args()

    rec = Recording(args.rec)
    print(f"{rec.path.name}: {len(rec.poses)} kayit karesi -> {len(rec)} akis karesi "
          f"({rec.fps} FPS, sondaki durus kesildi)")
    late, tunnel, boxes, prev = 0, 0, 0, None
    start = time.perf_counter()
    for k, fr in enumerate(rec.camera_stream(realtime=args.realtime)):
        now = time.perf_counter()
        if args.realtime and prev is not None and now - prev > 1.5 / rec.fps:
            late += 1
        prev = now
        tunnel += fr.in_tunnel
        boxes += len(rec.ground_truth(fr.index))
    wall = time.perf_counter() - start
    sim = len(rec) / rec.fps
    print(f"Sure: {wall:.1f} s gercek / {sim:.1f} s kayit -> {len(rec) / wall:.1f} FPS")
    if args.realtime:
        print(f"Gec kalan kare (>150 ms aralik): {late}")
    print(f"Tunelde {tunnel} kare, toplam {boxes} kutu")


if __name__ == "__main__":
    main()
