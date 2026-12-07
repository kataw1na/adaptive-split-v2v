#!/usr/bin/env fish
# Faz 3 uctan uca calismalari (sabit mod). Once ayakta olmali:
#   python models/vehicle_server.py, python models/mec_server.py, bin/mec
cd (dirname (status filename))/..
go build -o bin/proxy ./proxy; or exit 1
rm -f experiments/runs/summary.csv
for args in "-mode m3" "-mode m1 -scale 0.5 -quality 70" "-mode m1 -scale 1.0 -quality 30" "-mode m2 -t 0.02"
    bin/proxy (string split " " -- $args); or exit 1
end
for f in experiments/runs/m3.jsonl experiments/runs/m1_s0.5_q70.jsonl experiments/runs/m1_s1_q30.jsonl experiments/runs/m2_t0.02.jsonl
    python experiments/eval_run.py $f; or exit 1
end
