"""M2'de agir model suresinin kirpinti sayisina bagliligi: T_agir(n) = a + b*n"""
import csv
import sys

import numpy as np

path = sys.argv[1] if len(sys.argv) > 1 else "experiments/runs/m2_t0.02.csv"
rows = list(csv.DictReader(open(path)))
sel = [r for r in rows if int(r["n_crops"]) > 0]
n = np.array([int(r["n_crops"]) for r in sel])
t = np.array([float(r["t_heavy_ms"]) for r in sel])
kb = np.array([int(r["bytes"]) for r in sel]) / 1000

b, a = np.polyfit(n, t, 1)
pred = a + b * n
r2 = 1 - ((t - pred) ** 2).sum() / ((t - t.mean()) ** 2).sum()
print(f"{len(rows)} kare, {len(sel)} tanesinde kirpinti var (kare basina ort {n.mean():.1f})")
print(f"T_agir(n) = {a:.1f} + {b:.2f} * n  ms   (R^2 = {r2:.3f})")
print(f"Kirpinti basina ort {(kb / n).mean():.2f} KB")
print(f"{'n':>7s} {'kare':>5s} {'ort ms':>7s} {'p95 ms':>7s}")
for lo, hi in ((1, 2), (3, 5), (6, 10), (11, 15), (16, 20)):
    m = (n >= lo) & (n <= hi)
    if m.any():
        print(f"{lo:2d}-{hi:2d}  {m.sum():5d} {t[m].mean():7.1f} {np.percentile(t[m], 95):7.1f}")
