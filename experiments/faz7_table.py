"""Faz 7a: tekrarlarin ortalama +- standart sapma tablosu (faz7_table.csv olarak da yazar).
Kullanim: python experiments/faz7_table.py [experiments/runs/faz7]"""
import csv
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

d = Path(sys.argv[1] if len(sys.argv) > 1 else "experiments/runs/faz7")
last = {r["run"]: r for r in csv.DictReader(open(d / "summary_faz4.csv"))}
KEYS = [("map_all", "mAP", 3), ("map_tunnel", "mAP tunel", 3), ("miss_pct", "ihlal %", 1),
        ("e2e_mean", "e2e ort", 1), ("e2e_p95", "e2e p95", 1), ("kb_per_frame", "KB/kare", 1),
        ("relay_pct", "relay %", 1), ("switches", "gecis", 0)]
groups = defaultdict(list)
for name, r in last.items():
    if "__r" not in name:
        continue
    rows = list(csv.DictReader(open(d / f"{name}.csv")))
    r["relay_pct"] = 100 * sum(x["path"] == "relay" for x in rows) / len(rows)
    groups[name.split("__r")[0]].append(r)


def order(k):
    tail = k.rsplit("_", 1)[-1]
    return (not k.startswith("tun"), int(tail) if k.startswith("sw") else 0, k)


print(f"{'calisma':22s} n " + " ".join(f"{t:>14s}" for _, t, _ in KEYS))
with open(d / "faz7_table.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["config", "n"] + [f"{k}_{s}" for k, _, _ in KEYS for s in ("mean", "sd")])
    for k in sorted(groups, key=order):
        rs, cells, out = groups[k], [], []
        for key, _, p in KEYS:
            v = [float(r[key]) for r in rs]
            m, sd = st.mean(v), st.stdev(v) if len(v) > 1 else float("nan")
            cells.append(f"{m:.{p}f}" + (f" ±{sd:.{p}f}" if len(v) > 1 else ""))
            out += [round(m, 4), round(sd, 4)]
        print(f"{k:22s} {len(rs)} " + " ".join(f"{c:>14s}" for c in cells))
        w.writerow([k, len(rs)] + out)
