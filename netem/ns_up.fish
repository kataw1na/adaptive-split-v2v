#!/usr/bin/env fish
# Arac (bu makine) <-> MEC (ag ad alani "mec") arasinda sanal kablo (veth) kurar.
# Kullanim: sudo netem/ns_up.fish
if ip netns list | string match -q -r '^mec\b'
    echo "mec ad alani zaten var"
    exit 0
end
ip netns add mec; or exit 1
ip link add veth-ego type veth peer name veth-mec; or exit 1
ip link set veth-mec netns mec
ip addr add 10.10.0.1/24 dev veth-ego
ip link set veth-ego up
ip netns exec mec ip addr add 10.10.0.2/24 dev veth-mec
ip netns exec mec ip link set veth-mec up
ip netns exec mec ip link set lo up
echo "hazir: arac 10.10.0.1 <-> MEC 10.10.0.2"
