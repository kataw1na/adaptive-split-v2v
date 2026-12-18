#!/usr/bin/env fish
# Faz 4 tunel deneyi: ayni trace altinda adaptif sistem ve sabit modlar.
# Once ayakta olmali: vehicle_server (disarida), mec_server ve bin/mec ("mec" ad alaninda).
# Kullanim: sudo -v; and scripts/run_faz4_tunnel.fish
cd (dirname (status filename))/..
go build -o bin/proxy ./proxy; or exit 1
set T netem/traces/tunnel.csv
set M -mec 10.10.0.2:50060 -trace $T
for args in "-mode auto -name tun_auto" \
            "-mode m1 -scale 0.5 -quality 70 -name tun_m1_s0.5_q70" \
            "-mode m1 -scale 1 -quality 30 -name tun_m1_s1_q30" \
            "-mode m2 -t 0.02 -name tun_m2_t0.02"
    sudo bin/proxy $M (string split " " -- $args); or exit 1
end
sudo netem/link.fish off
for n in tun_auto tun_m1_s0.5_q70 tun_m1_s1_q30 tun_m2_t0.02
    python experiments/eval_run.py experiments/runs/$n.jsonl; or exit 1
end
