#!/usr/bin/env fish
# Arac-MEC baglantisinin kosullarini ayarlar (tc netem, iki yon ayri).
# Ornek: sudo netem/link.fish 5 20 10 0     (yukari 5, asagi 20 Mbit/s, tek yon 10 ms, kayip %0)
#        sudo netem/link.fish off
if test "$argv[1]" = off
    tc qdisc del dev veth-ego root 2>/dev/null
    ip netns exec mec tc qdisc del dev veth-mec root 2>/dev/null
    # Faz 6 relay baglantilari (varsa)
    tc qdisc del dev veth-sl root 2>/dev/null
    ip netns exec relay tc qdisc del dev veth-slr root 2>/dev/null
    ip netns exec relay tc qdisc del dev veth-ru root 2>/dev/null
    ip netns exec mec tc qdisc del dev veth-rm root 2>/dev/null
    echo "kosullar kaldirildi"
    exit 0
end
if test (count $argv) -lt 3
    echo "kullanim: link.fish <yukari_mbit> <asagi_mbit> <tek_yon_gecikme_ms> [kayip_yuzde]"
    exit 1
end
set loss 0
if test (count $argv) -ge 4
    set loss $argv[4]
end
tc qdisc replace dev veth-ego root netem delay $argv[3]ms rate $argv[1]mbit loss $loss%; or exit 1
ip netns exec mec tc qdisc replace dev veth-mec root netem delay $argv[3]ms rate $argv[2]mbit loss $loss%; or exit 1
echo "yukari $argv[1] Mbit/s, asagi $argv[2] Mbit/s, tek yon gecikme $argv[3] ms, kayip %$loss"
