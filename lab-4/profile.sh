#!/bin/sh
set -eu
cpu0=${1:?usage: sh profile.sh CPU0 CPU1 [line_bytes]}
cpu1=${2:?usage: sh profile.sh CPU0 CPU1 [line_bytes]}
line_size=${3:-}
if [ -z "$line_size" ]; then
    line_size=$(cat "/sys/devices/system/cpu/cpu$cpu0/cache/index0/coherency_line_size")
fi
out=$(mktemp -d "${TMPDIR:-/tmp}/lab4-c2c.XXXXXX")
printf 'profile directory: %s\n' "$out"
c++ -O3 -g -std=c++20 -pthread "-DCACHE_LINE_BYTES=$line_size" sharing.cpp -o "$out/sharing"
perf c2c record -o "$out/perf.data" -- "$out/sharing" adjacent "$cpu0" "$cpu1" > "$out/addresses.csv"
perf c2c report -i "$out/perf.data" --stdio > "$out/report.txt"
cat "$out/addresses.csv"
cat "$out/report.txt"
