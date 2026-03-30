#!/bin/bash
# 数字同事平台 - 停止后端服务

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$PROJECT_DIR/backend/.pid"

if [ ! -f "$PID_FILE" ]; then
    echo "后端未在运行（无 PID 文件）"
    exit 0
fi

PID=$(cat "$PID_FILE")

if kill -0 "$PID" 2>/dev/null; then
    echo "停止后端 (PID: $PID)..."
    kill "$PID"
    sleep 2

    # 如果还没停，强制杀
    if kill -0 "$PID" 2>/dev/null; then
        kill -9 "$PID"
    fi

    echo "✓ 后端已停止"
else
    echo "进程 $PID 已不存在"
fi

rm -f "$PID_FILE"
