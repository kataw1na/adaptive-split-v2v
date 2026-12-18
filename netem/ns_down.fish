#!/usr/bin/env fish
# "mec" ad alanini ve sanal kabloyu siler. Kullanim: sudo netem/ns_down.fish
ip netns del mec; and echo "mec ad alani silindi"
