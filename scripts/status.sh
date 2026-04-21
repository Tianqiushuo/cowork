#!/bin/bash
# 数字同事平台 - 查看服务状态

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$PROJECT_DIR/backend/.pid"

echo "=== 数字同事平台 服务状态 ==="
echo ""

# Backend
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "  后端:  ✓ 运行中 (PID: $(cat "$PID_FILE"))"
else
    echo "  后端:  ✗ 未运行"
fi

# MySQL
if systemctl is-active --quiet mysql 2>/dev/null; then
    echo "  MySQL: ✓ 运行中"
else
    echo "  MySQL: ✗ 未运行"
fi

# Redis
if systemctl is-active --quiet redis-server 2>/dev/null; then
    echo "  Redis: ✓ 运行中"
else
    echo "  Redis: ✗ 未运行"
fi

# wecom_gateway
GW_PID_FILE="$PROJECT_DIR/wecom_gateway/.pid"
if [ -f "$GW_PID_FILE" ] && kill -0 "$(cat "$GW_PID_FILE")" 2>/dev/null; then
    echo "  企微网关: ✓ 运行中 (PID: $(cat "$GW_PID_FILE"))"
else
    echo "  企微网关: ✗ 未运行"
fi

# Nginx
if systemctl is-active --quiet nginx 2>/dev/null; then
    echo "  Nginx: ✓ 运行中"
else
    echo "  Nginx: ✗ 未运行"
fi

echo ""
