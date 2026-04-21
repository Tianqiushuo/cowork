#!/bin/bash
# 数字同事平台 - 停止后端服务

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$PROJECT_DIR/backend/.pid"
PORT="${PORT_BACKEND:-8001}"

# 停止企微网关
echo "Stopping wecom gateway..."
bash "$PROJECT_DIR/scripts/stop_wecom_gateway.sh"

# 停止所有 CoPaw worker 进程（不管环境变量是否设置）
echo "Stopping CoPaw workers..."
bash "$PROJECT_DIR/scripts/stop_copaw_cluster.sh"

# 也清理可能残留的其他 copaw 进程
echo "Cleaning up residual copaw processes..."
pkill -f "copaw app --host" 2>/dev/null && sleep 1 || true

# 杀后端进程（如果 PID 文件存在）
if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        echo "停止后端 (PID: $PID)..."
        kill "$PID" 2>/dev/null
        sleep 3
        if kill -0 "$PID" 2>/dev/null; then
            echo "强制停止后端 (PID: $PID)..."
            kill -9 "$PID" 2>/dev/null
            sleep 1
        fi
    fi
    rm -f "$PID_FILE"
fi

# 确保端口彻底释放（kill 残留的 worker 子进程）
if fuser "$PORT/tcp" > /dev/null 2>&1; then
    echo "释放端口 $PORT..."
    fuser -k "$PORT/tcp" 2>/dev/null
    sleep 2
fi

echo "✓ 后端已停止"
