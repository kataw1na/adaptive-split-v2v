"""Faz 4.4 bant taramasi ozeti: summary_faz4.csv'deki sw_* satirlarindan tablo."""
import csv
import re
from pathlib import Path

summ = Path(__file__).parent / "runs" / "summary_faz4.csv"
rows = {}
for r in csv.DictReader(open(summ)):
    m = re.fullmatch(r"sw_(.+)_(\d+)", r["run"])
    if m:
        rows[(m.group(1), int(m.group(2)))] = r  # ayni ad tekrar varsa sonuncusu

methods = ["auto", "m1_s0.5_q70", "m1_s1_q30", "m2_t0.02"]
bws = sorted({b for _, b in rows})
for title, key, fmt in [("mAP@0.5", "map_all", "{:.3f}"), ("ihlal %", "miss_pct", "{:.1f}"),
                        ("e2e p95 ms", "e2e_p95", "{:.0f}"), ("KB/kare", "kb_per_frame", "{:.1f}")]:
    print(f"\n{title}")
    print(f"{'Mbit/s':>7} " + " ".join(f"{m:>12}" for m in methods))
    for b in bws:
        cells = [fmt.format(float(rows[(m, b)][key])) if (m, b) in rows else "-" for m in methods]
        print(f"{b:>7} " + " ".join(f"{c:>12}" for c in cells))
