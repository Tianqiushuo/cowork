#!/bin/bash
# 沙箱网络隔离初始化
# 创建专用 Docker 网桥并配置 iptables 规则，阻止沙箱容器访问宿主机服务
# 幂等设计：可重复执行

set -e

NETWORK_NAME="copaw-sandbox-net"
BRIDGE_NAME="copaw-sbx-br0"

# --- Docker 网络 ---
if docker network inspect "$NETWORK_NAME" >/dev/null 2>&1; then
    echo "Docker network '$NETWORK_NAME' already exists, skipping creation"
else
    echo "Creating isolated Docker network '$NETWORK_NAME'..."
    docker network create --driver bridge \
        -o "com.docker.network.bridge.enable_icc=false" \
        -o "com.docker.network.bridge.name=$BRIDGE_NAME" \
        "$NETWORK_NAME"
    echo "Docker network created (bridge: $BRIDGE_NAME)"
fi

# --- iptables 规则 ---
# 先清理旧规则（忽略不存在的情况）
iptables -D INPUT -i "$BRIDGE_NAME" -m conntrack --ctstate NEW -j DROP 2>/dev/null || true
iptables -D INPUT -i "$BRIDGE_NAME" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null || true

# 允许已建立连接的响应（端口映射回包）
iptables -I INPUT -i "$BRIDGE_NAME" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
# 拒绝容器主动发起的新连接（阻断容器→宿主机访问）
iptables -I INPUT -i "$BRIDGE_NAME" -m conntrack --ctstate NEW -j DROP

echo "iptables rules applied for $BRIDGE_NAME"
