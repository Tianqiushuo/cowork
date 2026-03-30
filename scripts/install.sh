#!/bin/bash
# 数字同事平台 - Ubuntu 系统依赖安装（root 执行，仅需运行一次）
set -e

echo "=== 安装系统依赖 ==="

# 1. 基础工具
apt-get update
apt-get install -y curl wget git build-essential software-properties-common

# 2. Python 3.12
echo "安装 Python 3.12..."
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update
apt-get install -y python3.12 python3.12-venv python3.12-dev
# pip
curl -sS https://bootstrap.pypa.io/get-pip.py | python3.12

# 3. Node.js 20（构建前端用）
echo "安装 Node.js 20..."
curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
apt-get install -y nodejs

# 4. MySQL 8.0
echo "安装 MySQL 8.0..."
apt-get install -y mysql-server
systemctl start mysql
systemctl enable mysql

# 5. Redis
echo "安装 Redis..."
apt-get install -y redis-server
systemctl start redis-server
systemctl enable redis-server

# 6. Nginx
echo "安装 Nginx..."
apt-get install -y nginx
systemctl start nginx
systemctl enable nginx

echo ""
echo "=== 系统依赖安装完成 ==="
echo "  Python: $(python3.12 --version)"
echo "  Node:   $(node --version)"
echo "  MySQL:  $(mysql --version)"
echo "  Redis:  $(redis-cli --version)"
echo "  Nginx:  $(nginx -v 2>&1)"
echo ""
echo "下一步: 配置 MySQL 密码，然后运行 bash scripts/init.sh"
echo ""
