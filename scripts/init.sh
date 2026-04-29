#!/bin/bash
# 数字同事平台 - 初始化（生成配置、建库、迁移、种子数据、构建前端、配置 Nginx）
set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

echo "=== 数字同事平台 初始化 ==="
echo "项目目录: $PROJECT_DIR"

# ========== 1. 生成 .env ==========
if [ ! -f .env ]; then
    echo "[1/7] 生成 .env 文件..."
    JWT_SECRET_KEY=$(openssl rand -hex 32)
    AES_ENCRYPTION_KEY=$(openssl rand -hex 16)

    cat > .env << EOF
# === 密钥 ===
JWT_SECRET_KEY=${JWT_SECRET_KEY}
AES_ENCRYPTION_KEY=${AES_ENCRYPTION_KEY}

# === MySQL 配置 ===
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=请修改为你的MySQL密码
MYSQL_DB=digital_colleague

# === Redis 配置 ===
REDIS_URL=redis://127.0.0.1:6379/0

# === CoPaw 配置 ===
COPAW_BASE_URL=http://127.0.0.1:8088
COPAW_SERVICE_SECRET=
# CoPaw 池化配置（多 Worker 架构）
COPAW_POOL_SIZE=5
COPAW_MAX_AGENTS_PER_WORKER=10
COPAW_WORKER_IDLE_TIMEOUT=1800
COPAW_BASE_PORT=8088
COPAW_LLM_MAX_CONCURRENT_PER_WORKER=3

# === 存储路径 ===
STORAGE_ROOT=/data/digital-colleague/storage

# === 端口配置 ===
PORT_NGINX=80
PORT_BACKEND=8000
EOF
    echo "✓ .env 已生成"
    echo ""
    echo "!!! 请先编辑 .env 文件，至少修改 MYSQL_PASSWORD !!!"
    echo "    vim $PROJECT_DIR/.env"
    echo ""
    echo "修改完成后重新运行: bash scripts/init.sh"
    exit 0
else
    echo "[1/7] .env 已存在，跳过"
fi

source .env

# ========== 2. 创建存储目录 ==========
echo "[2/7] 创建存储目录..."
mkdir -p "$STORAGE_ROOT"
echo "✓ $STORAGE_ROOT"

# ========== 2.5 初始化沙箱隔离网络 ==========
bash "$PROJECT_DIR/scripts/setup_sandbox_network.sh"

# ========== 3. 创建 MySQL 数据库 ==========
echo "[3/7] 创建 MySQL 数据库..."
mysql -h "$MYSQL_HOST" -P "$MYSQL_PORT" -u "$MYSQL_USER" -p"$MYSQL_PASSWORD" -e \
    "CREATE DATABASE IF NOT EXISTS \`$MYSQL_DB\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;" 2>/dev/null
echo "✓ 数据库 $MYSQL_DB 就绪"

# ========== 4. Python 虚拟环境 + 依赖 ==========
echo "[4/7] 配置 Python 环境..."
cd "$PROJECT_DIR/backend"

if [ ! -d venv ]; then
    python3.12 -m venv venv
fi
source venv/bin/activate
pip install -q -r requirements.txt

# 复制 .env 到后端目录（后端从自身目录读 .env）
cp "$PROJECT_DIR/.env" "$PROJECT_DIR/backend/.env"

echo "✓ Python 虚拟环境就绪"

# ========== 5. 数据库迁移 + 种子数据 ==========
echo "[5/7] 执行数据库迁移..."
cd "$PROJECT_DIR/backend"
source venv/bin/activate
alembic upgrade head
echo "✓ 迁移完成"

deactivate

# ========== 6. 构建前端 ==========
echo "[6/7] 构建前端..."
cd "$PROJECT_DIR/frontend"
npm install
npm run build
echo "✓ 前端构建完成"

# ========== 7. 配置 Nginx ==========
echo "[7/7] 配置 Nginx..."
cat > /etc/nginx/sites-available/digital-colleague << NGINX_EOF
server {
    listen ${PORT_NGINX:-80};
    server_name _;

    # Frontend SPA
    location / {
        root $PROJECT_DIR/frontend/dist;
        try_files \$uri \$uri/ /index.html;
    }

    # Backend API proxy
    location /api/ {
        proxy_pass http://127.0.0.1:${PORT_BACKEND:-8000};
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;

        # SSE support
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }

    # Health check
    location /health {
        proxy_pass http://127.0.0.1:${PORT_BACKEND:-8000}/health;
    }
}
NGINX_EOF

ln -sf /etc/nginx/sites-available/digital-colleague /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
echo "✓ Nginx 配置完成"

echo ""
echo "=== 初始化完成 ==="
echo "请访问页面注册第一个账号，该账号将自动成为管理员"
echo "访问地址:   http://服务器IP:${PORT_NGINX:-80}"
echo ""
echo "启动后端:   bash scripts/start.sh"
echo ""
