#!/bin/bash
# 企微网关服务 - 停止脚本

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$PROJECT_DIR/wecom_gateway/.pid"
PORT="${WECOM_GATEWAY_PORT:-9000}"

if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        echo "停止企微网关 (PID: $PID)..."
        kill "$PID" 2>/dev/null
        sleep 2
        if kill -0 "$PID" 2>/dev/null; then
            echo "强制停止企微网关 (PID: $PID)..."
            kill -9 "$PID" 2>/dev/null
            sleep 1
        fi
    fi
    rm -f "$PID_FILE"
fi

if fuser "$PORT/tcp" > /dev/null 2>&1; then
    echo "释放端口 $PORT..."
    fuser -k "$PORT/tcp" 2>/dev/null
    sleep 1
fi

echo "✓ 企微网关已停止"
