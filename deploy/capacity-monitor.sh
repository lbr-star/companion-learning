#!/usr/bin/env bash
set -euo pipefail

read -r previous_total previous_idle < <(awk '
    /^cpu / {
        idle = $5 + $6
        total = 0
        for (i = 2; i <= NF; i++) total += $i
        print total, idle
        exit
    }
' /proc/stat)

echo 'timestamp,cpu_percent,used_memory_bytes,available_memory_bytes,used_swap_bytes,app_memory_bytes,mysql_memory_bytes'
while true; do
    sleep 5
    read -r current_total current_idle < <(awk '
        /^cpu / {
            idle = $5 + $6
            total = 0
            for (i = 2; i <= NF; i++) total += $i
            print total, idle
            exit
        }
    ' /proc/stat)
    total_delta=$((current_total - previous_total))
    idle_delta=$((current_idle - previous_idle))
    cpu_percent="$(awk -v total="$total_delta" -v idle="$idle_delta" '
        BEGIN {
            if (total > 0) printf "%.2f", 100 * (total - idle) / total
            else printf "0.00"
        }
    ')"
    printf '%s,%s,' "$(date +%s)" "$cpu_percent"
    free -b | awk '
        /Mem:/ {printf "%s,%s,", $2-$7, $7}
        /Swap:/ {printf "%s,", $3}
    '
    printf '%s,' "$(systemctl show companion -p MemoryCurrent --value)"
    ps -C mysqld -o rss= | awk '{sum += $1} END {print (sum + 0) * 1024}'
    previous_total="$current_total"
    previous_idle="$current_idle"
done
