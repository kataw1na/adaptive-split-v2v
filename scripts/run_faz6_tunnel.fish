#!/usr/bin/env fish
# Faz 6 tunel deneyi: ayni trace altinda adaptif sistem, relay kapali ve acik.
# Once ayakta olmali: vehicle_server (disarida), mec_server ve bin/mec ("mec" ad alaninda),
# bin/relay ("relay" ad alaninda). Kullanim: sudo -v; and scripts/run_faz6_tunnel.fish
cd (dirname (status filename))/..
go build -o bin/proxy ./proxy; or exit 1
set M -mec 10.10.0.2:50060 -trace netem/traces/tunnel.csv -mode auto
sudo bin/proxy $M -name tun6_auto; or exit 1
sudo bin/proxy $M -relay 10.20.0.2:50070 -name tun6_auto_relay; or exit 1
sudo netem/link.fish off
for n in tun6_auto tun6_auto_relay
    python experiments/eval_run.py experiments/runs/$n.jsonl; or exit 1
end
