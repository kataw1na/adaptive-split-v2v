#!/usr/bin/env fish
# Faz 4.4 bant taramasi: sabit baglanti seviyelerinde adaptif sistem ve sabit modlar.
# Her calisma ilk 600 kare (~1 dk, tunnel_s1 + tunnel_s2 basi). 7 seviye x 4 calisma ~30 dk.
# Once ayakta olmali: vehicle_server (disarida), mec_server ve bin/mec ("mec" ad alaninda).
# Kullanim: sudo -v; and scripts/run_faz4_sweep.fish
cd (dirname (status filename))/..
go build -o bin/proxy ./proxy; or exit 1
set N 600
set M -mec 10.10.0.2:50060 -max-frames $N
for bw in 1 2 3 5 8 12 20
    set down (math "min($bw * 4, 50)")
    sudo netem/link.fish $bw $down 10 0; or exit 1
    for args in "-mode auto -name sw_auto_$bw" \
                "-mode m1 -scale 0.5 -quality 70 -name sw_m1_s0.5_q70_$bw" \
                "-mode m1 -scale 1 -quality 30 -name sw_m1_s1_q30_$bw" \
                "-mode m2 -t 0.02 -name sw_m2_t0.02_$bw"
        bin/proxy $M (string split " " -- $args); or exit 1
    end
    sudo -v
end
sudo netem/link.fish off
for f in experiments/runs/sw_*.jsonl
    python experiments/eval_run.py $f > /dev/null; or exit 1
end
python experiments/sweep_table.py
