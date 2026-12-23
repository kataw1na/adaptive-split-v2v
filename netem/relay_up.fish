#!/usr/bin/env fish
# Relay arac icin ikinci ag ad alani ("relay") ve iki sanal kablo kurar:
#   sidelink   ego (bu makine) 10.20.0.1  <->  relay 10.20.0.2
#   relay yukari  relay 10.30.0.1  <->  MEC ("mec" ad alani) 10.30.0.2
# Ego'nun relay uzerinden MEC'e IP yolu yok: iletim uygulama seviyesinde (relay servisi).
# Once "mec" ad alani kurulu olmali (netem/ns_up.fish). Kullanim: sudo netem/relay_up.fish
if not ip netns list | string match -q -r '^mec\b'
    echo "once mec ad alani: sudo netem/ns_up.fish"
    exit 1
end
if ip netns list | string match -q -r '^relay\b'
    echo "relay ad alani zaten var"
    exit 0
end
ip netns add relay; or exit 1
ip netns exec relay ip link set lo up

ip link add veth-sl type veth peer name veth-slr; or exit 1
ip link set veth-slr netns relay
ip addr add 10.20.0.1/24 dev veth-sl
ip link set veth-sl up
ip netns exec relay ip addr add 10.20.0.2/24 dev veth-slr
ip netns exec relay ip link set veth-slr up

ip link add veth-ru type veth peer name veth-rm; or exit 1
ip link set veth-ru netns relay
ip link set veth-rm netns mec
ip netns exec relay ip addr add 10.30.0.1/24 dev veth-ru
ip netns exec relay ip link set veth-ru up
ip netns exec mec ip addr add 10.30.0.2/24 dev veth-rm
ip netns exec mec ip link set veth-rm up
echo "hazir: sidelink ego 10.20.0.1 <-> relay 10.20.0.2, relay 10.30.0.1 <-> MEC 10.30.0.2"
