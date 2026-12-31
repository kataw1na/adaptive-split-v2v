#!/usr/bin/env bash
# Faz 7a: raporun butun deneyleri, tekrarli. Gece kosmasi icin: yarida kalirsa ayni komutla
# kaldigi yerden devam eder (biten calismalarin .done dosyasi var).
# Once: T1-T4 servisleri ayakta, "go build -o bin/proxy ./proxy" yapilmis olmali.
# Kullanim: sudo systemd-inhibit --what=idle:sleep:handle-lid-switch scripts/run_faz7_all.sh [tekrar=3] [set=all]
#   set: all   = ilk tam set (histerezis 10 ms)
#        final = secilen ayar (histerezis 0 ms) + duzeltilmis relay, eksik calismalar
cd "$(dirname "$0")/.." || exit 1
REPS=${1:-3}
SET=${2:-all}
OUT=${OUT:-experiments/runs/faz7}
TRACE=netem/traces/tunnel.csv
FRAMES=${FRAMES:-0}          # 0: butun kareler
NET=${NET:-netem/link.fish}
PROXY=${PROXY:-bin/proxy}
RELAY="-relay 10.20.0.2:50070"

[ "$(id -u)" = 0 ] && [ -n "$SUDO_UID" ] || { echo "sudo ile calistir"; exit 1; }
as_user() { sudo -u "#$SUDO_UID" "$@"; }
[ -x "$PROXY" ] || { echo "once: go build -o bin/proxy ./proxy"; exit 1; }
"$PROXY" -h 2>&1 | grep -q -- "-hyst" || { echo "bin/proxy eski, once: go build -o bin/proxy ./proxy"; exit 1; }
as_user mkdir -p "$OUT"
trap '"$NET" off >/dev/null; echo "durduruldu, ayni komutla kaldigi yerden devam eder"; exit 130' INT TERM

"$NET" off >/dev/null
if [ -z "$SKIP_CHECK" ]; then
    python3 - <<'PY' || { echo "relay hazir degil: T2, T3, T4 acik mi, T4'te ok=true mu?"; exit 1; }
import json, socket, sys, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("10.20.0.1", 50080)); s.settimeout(5)
end = time.time() + 5
try:
    while time.time() < end:
        if json.loads(s.recvfrom(512)[0])["ok"]:
            sys.exit(0)
except socket.timeout:
    print("beacon gelmiyor")
sys.exit(1)
PY
fi

fails=0 n=0 ran=0
case $SET in
    all) TOTAL=$((REPS * 37 + 1)) ;;
    final) TOTAL=$((REPS * 7)) ;;
    *) echo "set: all | final"; exit 1 ;;
esac
START=$SECONDS

# run <ad> <hiz|trace> <proxy secenekleri...>
run() {
    local name=$1 net=$2; shift 2
    local base="$OUT/$name"
    n=$((n + 1))
    if [ ! -e "$base.done" ]; then
        if [ "$net" = trace ]; then
            set -- "$@" -trace "$TRACE"
        else
            local down=$((net * 4 > 50 ? 50 : net * 4))
            "$NET" "$net" "$down" 10 0 >/dev/null || { echo "ag ayarlanamadi"; exit 1; }
        fi
        if "$PROXY" -mec 10.10.0.2:50060 -max-frames "$FRAMES" -out "$OUT" -name "$name" "$@" \
                >"$base.log" 2>&1; then
            as_user touch "$base.done"
            fails=0 ran=$((ran + 1))
        else
            fails=$((fails + 1))
            echo "[$n/$TOTAL] $name HATA: $(tail -n 1 "$base.log")"
        fi
        "$NET" off >/dev/null
        [ $fails -ge 3 ] && { echo "ust uste 3 hata, durduruldu (servisler acik mi?)"; exit 1; }
        [ -e "$base.done" ] || return
        local left=$(((SECONDS - START) * (TOTAL - n) / ran / 60))
        echo "[$n/$TOTAL] $(date +%H:%M) $name bitti, kalan ~$((left / 60)) sa $((left % 60)) dk"
    fi
    if [ ! -e "$base.eval" ]; then
        as_user .venv/bin/python experiments/eval_run.py "$base.jsonl" >"$base.eval.tmp" 2>&1 &&
            mv "$base.eval.tmp" "$base.eval" || echo "  $name degerlendirilemedi: $base.eval.tmp"
    fi
}

if [ "$SET" = final ]; then
    for r in $(seq 1 "$REPS"); do
        run "tun_auto_relay_h0__r$r" trace -mode auto -hyst 0 $RELAY
    done
    for r in $(seq 1 "$REPS"); do
        for bw in 20 12 5 3 2 1; do
            run "sw_auto_h0_${bw}__r$r" "$bw" -mode auto -hyst 0
        done
    done
else
for r in $(seq 1 "$REPS"); do
    # Tunel
    [ "$r" = 1 ] && run tun_m3__r1 trace -mode m3
    run "tun_auto__r$r"        trace -mode auto -hyst 10
    run "tun_auto_relay__r$r"  trace -mode auto -hyst 10 $RELAY
    run "tun_m1_s0.5_q70__r$r" trace -mode m1 -scale 0.5 -quality 70
    run "tun_m1_s1_q30__r$r"   trace -mode m1 -scale 1 -quality 30
    run "tun_m2_t0.02__r$r"    trace -mode m2 -t 0.02
    # Bant taramasi
    for bw in 1 2 3 5 8 12 20; do
        run "sw_auto_${bw}__r$r"        "$bw" -mode auto -hyst 10
        run "sw_m1_s0.5_q70_${bw}__r$r" "$bw" -mode m1 -scale 0.5 -quality 70
        run "sw_m1_s1_q30_${bw}__r$r"   "$bw" -mode m1 -scale 1 -quality 30
        run "sw_m2_t0.02_${bw}__r$r"    "$bw" -mode m2 -t 0.02
    done
    # Histerezis duyarliligi (10 ms: yukaridaki auto calismalari)
    for h in 0 5; do
        run "tun_auto_h${h}__r$r"  trace -mode auto -hyst "$h"
        run "sw_auto_h${h}_8__r$r" 8 -mode auto -hyst "$h"
    done
    echo "== tekrar $r tamam =="
done
fi
chown -R "$SUDO_UID:$SUDO_GID" "$OUT"
as_user .venv/bin/python experiments/faz7_table.py "$OUT"
