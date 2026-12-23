#!/usr/bin/env fish
# "relay" ad alanini ve iki sanal kablosunu siler. Kullanim: sudo netem/relay_down.fish
ip netns del relay; and echo "relay ad alani silindi"
