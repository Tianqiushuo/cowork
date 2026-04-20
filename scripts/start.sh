#!/bin/bash
# 数字同事平台 - 启动后端服务
# 默认前台运行（日志直接打屏幕），加 -d 参数后台运行
set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR/backend"

source .env 2>/dev/null || true

# 检查 venv 是否存在
if [ ! -d venv ]; then
    echo "虚拟环境不存在，正在创建..."
    python3.12 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    cp "$PROJECT_DIR/.env" "$PROJECT_DIR/backend/.env" 2>/dev/null || true
else
    source venv/bin/activate
fi

PORT=${PORT_BACKEND:-8000}
PID_FILE="$PROJECT_DIR/backend/.pid"

# 检查是否已在运行
if [ -f "$PID_FILE" ]; then
    OLD_PID=$(cat "$PID_FILE")
    if kill -0 "$OLD_PID" 2>/dev/null; then
        echo "后端已在运行 (PID: $OLD_PID)"
        echo "如需重启，先运行: bash scripts/stop.sh"
        exit 1
    fi
    rm -f "$PID_FILE"
fi

mkdir -p "$PROJECT_DIR/backend/logs"

if [ "$1" = "-d" ]; then
    # 后台模式
    echo "启动后端服务（后台模式，端口: $PORT）..."
    nohup python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" \
        --workers 6 \
        --limit-concurrency 300 \
        --timeout-keep-alive 30 \
        >> "$PROJECT_DIR/backend/logs/app.log" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 2
    if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
        echo "✓ 后端已启动 (PID: $(cat "$PID_FILE"))"
        echo "  日志: tail -f $PROJECT_DIR/backend/logs/app.log"
    else
        echo "✗ 启动失败，查看日志: tail -50 $PROJECT_DIR/backend/logs/app.log"
        rm -f "$PID_FILE"
        exit 1
    fi
else
    # 前台模式（日志同时打屏幕和写文件，Ctrl+C 停止）
    echo "启动后端服务（前台模式，端口: $PORT，Ctrl+C 停止）..."
    echo "  日志: tail -f $PROJECT_DIR/backend/logs/app.log"
    echo "---"
    python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" \
        --workers 6 \
        --limit-concurrency 300 \
        --timeout-keep-alive 30 \
        2>&1 | tee -a "$PROJECT_DIR/backend/logs/app.log"
fi
