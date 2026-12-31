"""Raporun ana grafikleri (PNG 300 dpi + PDF), faz7_table.csv'den.
Kullanim: python experiments/plots.py [experiments/runs/faz7/faz7_table.csv] [docs/figs]"""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, NullLocator

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "experiments/runs/faz7/faz7_table.csv")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/figs")
OUT.mkdir(parents=True, exist_ok=True)
T = {r["config"]: r for r in csv.DictReader(open(SRC))}

INK, INK2, GRID, BASE = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE, GRAY = "#257de0", "#9c9c9c"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "text.color": INK, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.edgecolor": BASE, "axes.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "xtick.major.size": 0,
    "ytick.major.size": 0, "pdf.fonttype": 42})


def tr(v, p):
    return f"{v:.{p}f}".replace(".", ",")


def get(cfg, key):
    r = T[cfg]
    sd = float(r[f"{key}_sd"])
    return float(r[f"{key}_mean"]), 0.0 if sd != sd else sd


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(OUT / f"{name}.png")


# 1) Bant taramasi: mAP ve ihlal
BWS = [1, 2, 3, 5, 8, 12, 20]
SERIES = [("sw_auto_h0", "Adaptif (önerilen)", BLUE, "o"),
          ("sw_m1_s0.5_q70", "Sabit M1, ½ q70", "#f47230", "s"),
          ("sw_m1_s1_q30", "Sabit M1, tam q30", "#00b894", "^"),
          ("sw_m2_t0.02", "Sabit M2, t = 0,02", "#f2a600", "D")]
fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1))
for ax, key, title, p in ((axes[0], "map_all", "Doğruluk (mAP@0.5)", 2),
                          (axes[1], "miss_pct", "Bütçe ihlali (% kare)", 0)):
    for i, (cfg, label, color, mk) in enumerate(SERIES):
        m, sd = zip(*(get(f"{cfg}_{b}", key) for b in BWS))
        z = 10 if i == 0 else 5 - i
        ax.errorbar(BWS, m, yerr=sd, color=color, lw=2, marker=mk, ms=7, mec="white", mew=1.2,
                    elinewidth=1, capsize=2, label=label, zorder=z, clip_on=False)
    ax.set_xscale("log")
    ax.set_xticks(BWS, [str(b) for b in BWS])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _, p=p: tr(v, p)))
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="x", pad=7)
    ax.set_xlabel("Yukarı bant genişliği (Mbit/s)")
    ax.set_title(title)
axes[0].set_ylim(0.40, 0.72)
axes[1].set_ylim(0, 42)
h, lab = axes[0].get_legend_handles_labels()
fig.legend(h, lab, loc="upper center", ncol=4, frameon=False, bbox_to_anchor=(0.5, 1.07),
           handletextpad=0.4, columnspacing=1.4, fontsize=8.5)
fig.tight_layout(w_pad=2.5)
save(fig, "bant_taramasi")

# 2) Tunel gecisi: genel mAP, tunel mAP, ihlal
ROWS = [("tun_m3", "Yalnızca araç (M3)"), ("tun_m2_t0.02", "Sabit M2, t = 0,02"),
        ("tun_m1_s0.5_q70", "Sabit M1, ½ q70"), ("tun_m1_s1_q30", "Sabit M1, tam q30"),
        ("tun_auto_h0", "Adaptif"), ("tun_auto_relay_h0", "Adaptif + V2V relay")]
fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.5), sharey=True)
for ax, key, title, p, xmax in ((axes[0], "map_all", "mAP@0.5, tüm kareler", 3, 0.8),
                                (axes[1], "map_tunnel", "mAP@0.5, tünel içi", 3, 0.65),
                                (axes[2], "miss_pct", "Bütçe ihlali (% kare)", 1, 11.5)):
    for y, (cfg, _) in enumerate(ROWS):
        m, sd = get(cfg, key)
        ax.barh(y, m, height=0.58, color=BLUE if cfg.startswith("tun_auto") else GRAY)
        if sd:
            ax.errorbar(m, y, xerr=sd, color=INK, elinewidth=1, capsize=2)
        ax.text(m + sd + xmax * 0.025, y, tr(m, p), va="center", fontsize=8.5)
    ax.set_xlim(0, xmax)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.set_title(title, fontsize=9)
axes[0].set_yticks(range(len(ROWS)), [r[1] for r in ROWS], color=INK)
axes[0].invert_yaxis()
fig.tight_layout(w_pad=1.5)
save(fig, "tunel_karsilastirma")

# 3) Histerezis payi
fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.2))
CF = [("0", "tun_auto_h0", "sw_auto_h0_8"), ("5", "tun_auto_h5", "sw_auto_h5_8"),
      ("10", "tun_auto", "sw_auto_8")]
for ax, idx, key, title, p in ((axes[0], 2, "map_all", "mAP@0.5, 8 Mbit/s", 3),
                               (axes[1], 1, "map_all", "mAP@0.5, tünel", 3),
                               (axes[2], 1, "switches", "Mod geçişi, tünel", 0)):
    top = max(sum(get(c[idx], key)) for c in CF)
    for x, c in enumerate(CF):
        m, sd = get(c[idx], key)
        ax.bar(x, m, width=0.5, color=BLUE if c[0] == "0" else GRAY)
        ax.errorbar(x, m, yerr=sd, color=INK, elinewidth=1, capsize=2)
        ax.text(x, m + sd + top * 0.03, tr(m, p), ha="center", fontsize=8.5)
    ax.set_xticks(range(3), [c[0] for c in CF])
    ax.set_ylim(0, top * 1.18)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Histerezis payı (ms)")
    ax.set_title(title, fontsize=9)
fig.tight_layout(w_pad=2)
save(fig, "histerezis")
