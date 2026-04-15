#!/bin/bash
# 清理超时的 CoPaw 沙箱容器（cron 兜底）
# 判断逻辑：通过 workspace 目录下 session 文件的最后修改时间确认是否真的空闲。
# 只要整个系统有任何一个 session 在 TTL 内活跃，就不清理任何容器（保守策略）。
set -euo pipefail

ENV_FILE="/root/cowork-sundray/CoPaw/.env"
LOG_FILE="/root/cowork-sundray/scripts/logs/sandbox_cleanup.log"
PREFIX="runtime_sandbox_container_"
WORKSPACE_BASE="/data/workspaces/1"

# 读取 TTL（默认 600s）
TTL=600
if [ -f "$ENV_FILE" ]; then
    val=$(grep -E '^COPAW_SANDBOX_TTL=' "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2 | tr -d '[:space:]')
    if [ -n "$val" ] && [ "$val" -gt 0 ] 2>/dev/null; then
        TTL=$val
    fi
fi

mkdir -p "$(dirname "$LOG_FILE")"

now=$(date +%s)
cleaned=0
skipped_active=0

# 找所有 workspace 中最新的 session 文件 mtime（秒）
# 只遍历一次 find，不逐目录遍历
latest_activity=$(find "$WORKSPACE_BASE"/*/sessions/ -name "*.json" -printf '%T@\n' 2>/dev/null | sort -rn | head -1 | awk '{print int($1)}')

if [ -z "$latest_activity" ] || [ "$latest_activity" -eq 0 ]; then
    # 没有任何 session 文件，按全局 2 * TTL 保守清理
    latest_activity=$(( now - TTL * 2 ))
    echo "$(date '+%Y-%m-%d %H:%M:%S') WARN  No session files found, using conservative idle check" >> "$LOG_FILE"
fi

idle=$(( now - latest_activity ))

# 判断：整个系统是否空闲超过 TTL
if [ "$idle" -lt "$TTL" ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') SKIP  System active (last session ${idle}s ago < TTL ${TTL}s), no cleanup" >> "$LOG_FILE"
    echo "System active (last session ${idle}s ago), skipping cleanup"
    exit 0
fi

# 系统空闲，清理所有沙箱容器
for cid in $(docker ps --filter "name=${PREFIX}" --format "{{.ID}}"); do
    cname=$(docker inspect --format='{{.Name}}' "$cid" | sed 's/^\///')
    created=$(docker inspect --format='{{.Created}}' "$cid")
    created_ts=$(date -d "$created" +%s 2>/dev/null || echo 0)
    [ "$created_ts" -eq 0 ] && continue

    container_age=$(( now - created_ts ))

    echo "$(date '+%Y-%m-%d %H:%M:%S') STOP  $cname  (system idle=${idle}s, container_age=${container_age}s)" | tee -a "$LOG_FILE"
    docker stop "$cid" --time 10 >> "$LOG_FILE" 2>&1 || true
    cleaned=$(( cleaned + 1 ))
done

echo "$(date '+%Y-%m-%d %H:%M:%S') DONE  ttl=${TTL}s system_idle=${idle}s cleaned=$cleaned" >> "$LOG_FILE"
