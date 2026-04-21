#!/bin/bash
# 企微网关服务 - 启动脚本
# 默认前台运行，加 -d 参数后台运行
set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
GW_DIR="$PROJECT_DIR/wecom_gateway"

source "$GW_DIR/.env" 2>/dev/null || true

# 检查 venv
if [ ! -d "$GW_DIR/venv" ]; then
    echo "虚拟环境不存在，正在创建..."
    python3.12 -m venv "$GW_DIR/venv"
    source "$GW_DIR/venv/bin/activate"
    pip install -r "$GW_DIR/requirements.txt"
else
    source "$GW_DIR/venv/bin/activate"
fi

cd "$PROJECT_DIR"

PID_FILE="$PROJECT_DIR/wecom_gateway/.pid"
PORT=${WECOM_GATEWAY_PORT:-9000}

# 检查是否已在运行
if [ -f "$PID_FILE" ]; then
    OLD_PID=$(cat "$PID_FILE")
    if kill -0 "$OLD_PID" 2>/dev/null; then
        echo "企微网关已在运行 (PID: $OLD_PID)"
        echo "如需重启，先运行: kill $(cat "$PID_FILE")"
        exit 1
    fi
    rm -f "$PID_FILE"
fi

mkdir -p "$PROJECT_DIR/wecom_gateway/logs"

if [ "$1" = "-d" ]; then
    echo "启动企微网关（后台模式，端口: $PORT）..."
    nohup python -m wecom_gateway \
        >> "$PROJECT_DIR/wecom_gateway/logs/gateway.log" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 2
    if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
        echo "✓ 企微网关已启动 (PID: $(cat "$PID_FILE"))"
        echo "  日志: tail -f $PROJECT_DIR/wecom_gateway/logs/gateway.log"
    else
        echo "✗ 启动失败，查看日志: tail -50 $PROJECT_DIR/wecom_gateway/logs/gateway.log"
        rm -f "$PID_FILE"
        exit 1
    fi
else
    echo "启动企微网关（前台模式，端口: $PORT，Ctrl+C 停止）..."
    echo "---"
    python -m wecom_gateway 2>&1 | tee -a "$PROJECT_DIR/wecom_gateway/logs/gateway.log"
fi
