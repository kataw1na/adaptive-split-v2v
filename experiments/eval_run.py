"""Go proxy calismasinin log'larindan (CSV + JSONL) mAP ve gecikme ozeti cikarir.
Kullanim: python experiments/eval_run.py experiments/runs/m1_s0.5_q70.jsonl"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from vpi import Recording  # noqa: E402
from profile_models import EVAL_CLASSES, GT_MAP, average_precision, iou  # noqa: E402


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


def as_det(b):
    return (b[0], float(b[1]), tuple(float(v) for v in b[2:]))


def final_dets(r):
    """Kare icin aracin son tespitleri."""
    if r["mode"] == "m1":
        return [as_det(b) for b in r.get("full") or []]
    local = r.get("local") or []
    if r["mode"] == "m3":
        return [as_det(b) for b in local]
    crops = r.get("crops") or []
    sent = {json.dumps(c["cand"]) for c in crops}
    dets = [as_det(b) for b in local if json.dumps(b) not in sent]
    dets += [as_det(c["box"]) for c in crops if c["found"]]
    return nms(dets)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("run", help="experiments/runs/<ad>.jsonl")
    args = p.parse_args()
    run = Path(args.run)
    rows = list(csv.DictReader(open(run.with_suffix(".csv"))))
    tunnel = {(r["rec"], int(r["frame"])) for r in rows if r["in_tunnel"] == "true"}

    dets = {}
    with open(run) as f:
        for line in f:
            r = json.loads(line)
            dets[(r["rec"], r["frame"])] = final_dets(r)

    gts = defaultdict(lambda: defaultdict(list))
    for rec_name in sorted({k[0] for k in dets}):
        rec = Recording(ROOT / "data/recordings" / rec_name)
        for key in (k for k in dets if k[0] == rec_name):
            for name, x1, y1, x2, y2 in rec.ground_truth(key[1]):
                gts[GT_MAP[name]][key].append((x1, y1, x2, y2))

    def evaluate(sel):
        aps = []
        for c in EVAL_CLASSES:
            preds = [(k, s, b) for k, ds in dets.items() if sel(k) for cc, s, b in ds if cc == c]
            ap, _ = average_precision(preds, {k: v for k, v in gts[c].items() if sel(k)})
            if not np.isnan(ap):
                aps.append(ap)
        return float(np.mean(aps))

    def col(name):
        return np.array([float(r[name]) for r in rows])

    e2e = col("t_e2e_ms")
    miss = np.mean([r["miss"] == "true" for r in rows]) * 100
    kb = col("bytes").mean() / 1000
    m_all, m_tun = evaluate(lambda k: True), evaluate(lambda k: k in tunnel)
    comps = {c: col(c).mean() for c in ("t_next_ms", "t_light_ms", "t_prep_ms", "t_encode_ms",
                                        "t_rpc_ms", "t_heavy_ms", "t_mec_ms")}

    has = rows[0].keys()
    tout = np.mean([r["timeout"] == "true" for r in rows]) * 100 if "timeout" in has else 0.0
    switches = 0
    if "level" in has:
        levels = [int(r["level"]) for r in rows if int(r["level"]) >= 0]
        switches = sum(1 for a, b in zip(levels, levels[1:]) if a != b)
    dist = defaultdict(int)
    for r in rows:
        pl = r.get("plan", r["mode"])
        pre = "r_" if pl.startswith("r_") else ""  # relay yolu
        b = pl[len(pre):]
        dist[pre + ("m2" if b.startswith("m2") else b)] += 1

    print(f"== {run.stem}: {len(rows)} kare")
    print(f"  KB/kare {kb:.2f} | e2e ort {e2e.mean():.1f} ms, p95 {np.percentile(e2e, 95):.1f} ms"
          f" | ihlal %{miss:.1f}")
    print("  bilesenler (ort ms): " + ", ".join(f"{k[2:-3]} {v:.1f}" for k, v in comps.items()))
    print(f"  mAP@0.5: hepsi {m_all:.3f}, tunel {m_tun:.3f}")
    print(f"  zaman asimi %{tout:.1f}, mod gecisi {switches}, plan dagilimi: "
          + ", ".join(f"{k} {100 * v / len(rows):.0f}%" for k, v in sorted(dist.items())))

    summ = run.parent / "summary_faz4.csv"
    new = not summ.exists()
    with open(summ, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["run", "frames", "kb_per_frame", "e2e_mean", "e2e_p95", "miss_pct",
                        "map_all", "map_tunnel", "timeout_pct", "switches", *comps.keys()])
        w.writerow([run.stem, len(rows), round(kb, 3), round(e2e.mean(), 2),
                    round(np.percentile(e2e, 95), 2), round(miss, 2), round(m_all, 4),
                    round(m_tun, 4), round(tout, 2), switches,
                    *(round(v, 2) for v in comps.values())])


if __name__ == "__main__":
    main()
