#!/bin/bash
# 启动保底 CoPaw worker 集群
# 由 backend start.sh 调用，或直接运行

set -e

BASE_PORT=${COPAW_BASE_PORT:-8088}
POOL_SIZE=${COPAW_POOL_SIZE:-5}
MAX_AGENTS=${COPAW_MAX_AGENTS_PER_WORKER:-10}

bash "$(dirname "$0")/setup_sandbox_network.sh"

echo "Starting CoPaw worker cluster: pool_size=$POOL_SIZE, base_port=$BASE_PORT"

COPAW_PYTHON="/root/cowork-sundray/CoPaw/venv/bin/python"

for i in $(seq 0 $((POOL_SIZE - 1))); do
    port=$((BASE_PORT + i))
    working_dir="/root/.copaw_instance_$i"
    mkdir -p "$working_dir"

    # 清理残留端口
    pid=$(fuser "$port/tcp" 2>/dev/null | tr -d ' ')
    if [ -n "$pid" ]; then
        cmdline=$(cat "/proc/$pid/cmdline" 2>/dev/null)
        if echo "$cmdline" | grep -q "copaw"; then
            echo "Killing stale CoPaw worker on port $port (PID $pid)..."
            kill "$pid" 2>/dev/null
            sleep 1
        fi
    fi

    env_vars="COPAW_WORKING_DIR=$working_dir"
    env_vars="$env_vars COPAW_LOOPBACK_API_BASE=http://127.0.0.1:${PORT_BACKEND:-8000}/api/v1/internal/copaw-route"
    env_vars="$env_vars COPAW_LLM_MAX_CONCURRENT=${COPAW_LLM_MAX_CONCURRENT_PER_WORKER:-3}"

    echo "Starting CoPaw worker #$i on port $port..."
    env $env_vars $COPAW_PYTHON -m copaw app --host 127.0.0.1 --port "$port" &
    COPAW_PID=$!

    # 等待就绪
    for attempt in $(seq 1 60); do
        if curl -s "http://127.0.0.1:$port/api/version" > /dev/null 2>&1; then
            echo "  Worker #$i ready (PID $COPAW_PID)"
            break
        fi
        sleep 1
    done

    if ! curl -s "http://127.0.0.1:$port/api/version" > /dev/null 2>&1; then
        echo "  Worker #$i FAILED to start within 60s"
        exit 1
    fi
done

echo "CoPaw worker cluster started ($POOL_SIZE workers)"
