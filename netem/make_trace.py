"""Ego ve relay aracin konumlarina gore ag kosullari (trace) uretir: tunele yaklasirken
dusus, icerde kopma, cikista toparlanma. Uc baglanti:
  dogrudan  ego -> baz istasyonu (ego'nun konumundan)
  sidelink  ego <-> relay (iki arac arasi mesafeden)
  relay     relay -> baz istasyonu (relay'in konumundan, dogrudan ile ayni kural)
Ilk 8 kolon eski bicimle ayni (eski proxy surumleri de okuyabilir). Satir sirasi Vehicle servisinin akis sirasiyla aynidir
(tunnel_s1..s5, 10 FPS, sondaki durus kesilmis), boylece proxy k. karede k. satiri uygular.

Kosul, ego'nun en yakin tunel agzina (portal) uzakligina gore belirlenir. Portal konumlari
her kayitta ego'nun tunele ilk girdigi ve son ciktigi karelerden alinir."""
import argparse
import csv
import math
import sys
from collections import defaultdict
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

# Sidelink (ego <-> relay) varsayimi: mesafe kurali, tunel ici/disi fark etmez
SL_FULL, SL_MAX_D = 50.0, 150.0   # 50 m'ye kadar tam hiz, 150 m'den sonra baglanti yok
SL_HI, SL_LO = 20.0, 5.0          # Mbit/s (her iki yon ayni)
SL_DELAY = 3.0                    # ms, tek yon
SL_NONE = (0.1, SL_DELAY, 100.0)  # baglanti yok: hiz, gecikme, kayip %


def sidelink(d):
    """d: iki arac arasi mesafe (m). Donus: (Mbit/s, tek yon gecikme ms, kayip %)"""
    if d > SL_MAX_D:
        return SL_NONE
    if d <= SL_FULL:
        return SL_HI, SL_DELAY, 0.0
    f = (d - SL_FULL) / (SL_MAX_D - SL_FULL)          # 50 m'de 0, 150 m'de 1
    return round(SL_HI * (SL_LO / SL_HI) ** f, 2), SL_DELAY, 0.0


def pick(pose, *names):
    for n in names:
        if n in pose:
            return pose[n]
    sys.exit(f"poses kolonlari arasinda {names} yok. Kolonlar: {sorted(pose)}")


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
    relay_help = defaultdict(int)  # ego'nun dogrudan baglantisi zayifken relay yolu
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rec", "frame", "up_mbit", "down_mbit", "delay_ms", "loss_pct",
                    "d_portal_m", "in_tunnel",
                    "sl_mbit", "sl_delay_ms", "sl_loss_pct", "d_sl_m",
                    "r_up_mbit", "r_down_mbit", "r_delay_ms", "r_loss_pct",
                    "r_d_portal_m", "r_in_tunnel"])
        for rp in args.recs:
            rec = Recording(rp)
            inside_rows = [r for r in rec.poses if r["ego_in_tunnel"] == "1"]
            portals = [(float(r["ego_x"]), float(r["ego_y"]))
                       for r in (inside_rows[0], inside_rows[-1])]
            # Relay icin "tunelde mi": kayitta kolon yoksa ego'nun gectigi en yakin noktanin
            # bayragi (relay ayni rotada, ~100 m onde gidiyor)
            ego_path = [(float(r["ego_x"]), float(r["ego_y"]), r["ego_in_tunnel"] == "1")
                        for r in rec.poses]

            def relay_inside(pose, rx, ry):
                if "relay_in_tunnel" in pose:
                    return pose["relay_in_tunnel"] == "1"
                return min(ego_path, key=lambda q: (q[0] - rx) ** 2 + (q[1] - ry) ** 2)[2]

            for pose in rec.pose_stream():
                x, y = float(pose["ego_x"]), float(pose["ego_y"])
                inside = pose["ego_in_tunnel"] == "1"
                d = min(math.hypot(x - px, y - py) for px, py in portals)
                up, down, delay, loss = condition(d, inside)

                rx = float(pick(pose, "relay_x", "rel_x"))
                ry = float(pick(pose, "relay_y", "rel_y"))
                r_in = relay_inside(pose, rx, ry)
                rd = min(math.hypot(rx - px, ry - py) for px, py in portals)
                r_up, r_down, r_delay, r_loss = condition(rd, r_in)
                d_sl = math.hypot(x - rx, y - ry)
                sl, sl_delay, sl_loss = sidelink(d_sl)

                if loss >= 100:
                    counts["kapsama_yok"] += 1
                elif inside:
                    counts["rampa_iceri"] += 1
                elif d < RAMP_OUT:
                    counts["rampa_disari"] += 1
                else:
                    counts["iyi"] += 1
                if up < 5:  # dogrudan baglanti zayif ya da yok
                    path = min(sl, r_up) if sl_loss < 100 and r_loss < 100 else 0.0
                    key = ("yok" if path == 0 else "< 1" if path < 1 else "1-5" if path < 5
                           else ">= 5")
                    relay_help[("kapsama_yok" if loss >= 100 else "zayif", key)] += 1
                w.writerow([rec.path.name, pose["frame"], up, down, delay, loss,
                            round(d, 1), int(inside),
                            sl, sl_delay, sl_loss, round(d_sl, 1),
                            r_up, r_down, r_delay, r_loss, round(rd, 1), int(r_in)])
    total = sum(counts.values())
    print(f"{out}: {total} kare")
    for k, v in counts.items():
        print(f"  {k:13s} {v:5d} kare (%{100 * v / total:.1f})")
    print("Dogrudan baglanti < 5 Mbit/s olan karelerde relay yolu (min(sidelink, relay yukari)):")
    for grp in ("zayif", "kapsama_yok"):
        n = sum(v for (g, _), v in relay_help.items() if g == grp)
        if n == 0:
            continue
        parts = ", ".join(f"{k} Mbit/s: {relay_help[(grp, k)]}"
                          for k in ("yok", "< 1", "1-5", ">= 5"))
        print(f"  {grp:11s} ({n} kare) -> {parts}")


if __name__ == "__main__":
    main()
