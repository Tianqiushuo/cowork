#!/bin/bash
# 停止所有 CoPaw worker 进程

set -e

BASE_PORT=${COPAW_BASE_PORT:-8088}
MAX_PORT=$((BASE_PORT + 20))

echo "Stopping all CoPaw workers (ports $BASE_PORT-$MAX_PORT)..."

for port in $(seq $BASE_PORT $MAX_PORT); do
    pid=$(fuser "$port/tcp" 2>/dev/null | tr -d ' ')
    if [ -n "$pid" ]; then
        cmdline=$(cat "/proc/$pid/cmdline" 2>/dev/null)
        if echo "$cmdline" | grep -q "copaw"; then
            echo "Killing CoPaw worker on port $port (PID $pid)..."
            kill "$pid" 2>/dev/null
            sleep 0.5
        else
            echo "Port $port occupied by non-CoPaw process (PID $pid), skipping"
        fi
    fi
done

echo "All CoPaw workers stopped"
