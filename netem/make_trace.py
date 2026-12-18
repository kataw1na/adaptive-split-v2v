"""Ego konumuna gore ag kosullari (trace) uretir: tunele yaklasirken dusus, icerde kopma,
cikista toparlanma. Satir sirasi Vehicle servisinin akis sirasiyla aynidir
(tunnel_s1..s5, 10 FPS, sondaki durus kesilmis), boylece proxy k. karede k. satiri uygular.

Kosul, ego'nun en yakin tunel agzina (portal) uzakligina gore belirlenir. Portal konumlari
her kayitta ego'nun tunele ilk girdigi ve son ciktigi karelerden alinir."""
import argparse
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vpi import Recording  # noqa: E402

# Varsayimlar (raporda tablo olarak verilir)
UP_OK, DELAY_OK = 20.0, 10.0      # iyi kapsama: yukari 20 Mbit/s, tek yon 10 ms
UP_EDGE, DELAY_EDGE = 1.0, 30.0   # tunel agzinda
UP_DEEP = 0.2                     # icerde kapsama bitmeden hemen once
RAMP_OUT = 40.0                   # agizdan bu kadar disarida dusus baslar (m)
RAMP_IN = 20.0                    # agizdan bu kadar iceride kapsama tamamen biter (m)
DOWN_FACTOR, DOWN_MAX = 4.0, 50.0  # asagi = 4 x yukari, en cok 50 Mbit/s
NO_COV = (0.1, 0.1, 60.0, 100.0)  # kapsama yok: yukari, asagi, gecikme, kayip %


def condition(d_out, inside):
    """d_out: en yakin agza uzaklik (m). inside: ego tunelde mi.
    Donus: (yukari Mbit/s, asagi Mbit/s, tek yon gecikme ms, kayip %)"""
    if not inside:
        if d_out >= RAMP_OUT:
            up, delay, loss = UP_OK, DELAY_OK, 0.0
        else:
            f = d_out / RAMP_OUT                      # agizda 0, rampanin basinda 1
            up = UP_EDGE * (UP_OK / UP_EDGE) ** f     # logaritmik gecis
            delay = DELAY_EDGE + (DELAY_OK - DELAY_EDGE) * f
            loss = 0.0
    else:
        if d_out >= RAMP_IN:
            return NO_COV
        f = d_out / RAMP_IN                            # agizda 0, rampanin sonunda 1
        up = UP_EDGE * (UP_DEEP / UP_EDGE) ** f
        delay = DELAY_EDGE + 20.0 * f
        loss = 20.0 * f
    down = min(up * DOWN_FACTOR, DOWN_MAX)
    return round(up, 2), round(down, 2), round(delay, 1), round(loss, 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--recs", nargs="+",
                   default=[f"data/recordings/tunnel_s{i}" for i in range(1, 6)])
    p.add_argument("--out", default="netem/traces/tunnel.csv")
    args = p.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = {"iyi": 0, "rampa_disari": 0, "rampa_iceri": 0, "kapsama_yok": 0}
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rec", "frame", "up_mbit", "down_mbit", "delay_ms", "loss_pct",
                    "d_portal_m", "in_tunnel"])
        for rp in args.recs:
            rec = Recording(rp)
            inside_rows = [r for r in rec.poses if r["ego_in_tunnel"] == "1"]
            portals = [(float(r["ego_x"]), float(r["ego_y"]))
                       for r in (inside_rows[0], inside_rows[-1])]
            for pose in rec.pose_stream():
                x, y = float(pose["ego_x"]), float(pose["ego_y"])
                inside = pose["ego_in_tunnel"] == "1"
                d = min(math.hypot(x - px, y - py) for px, py in portals)
                up, down, delay, loss = condition(d, inside)
                if loss >= 100:
                    counts["kapsama_yok"] += 1
                elif inside:
                    counts["rampa_iceri"] += 1
                elif d < RAMP_OUT:
                    counts["rampa_disari"] += 1
                else:
                    counts["iyi"] += 1
                w.writerow([rec.path.name, pose["frame"], up, down, delay, loss,
                            round(d, 1), int(inside)])
    total = sum(counts.values())
    print(f"{out}: {total} kare")
    for k, v in counts.items():
        print(f"  {k:13s} {v:5d} kare (%{100 * v / total:.1f})")


if __name__ == "__main__":
    main()
