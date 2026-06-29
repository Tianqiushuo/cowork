# CoPaw Cowork - AI 数字协作平台

> 企业级 AI Agent 协作平台，支持多工作区、多渠道（Web / 企业微信）智能对话，技能扩展，MCP 集成，定时任务与模板广场。

[![Python](https://img.shields.io/badge/Python-3.12-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61dafb)](https://react.dev/)
[![License](https://img.shields.io/badge/License-Private-red)]()

## 项目简介

CoPaw Cowork（数字同事平台 / digital-colleague）是一个基于 AI Agent 的企业级协作平台。平台提供多工作区管理、多渠道接入、智能对话、技能绑定、MCP 集成、定时任务、模板广场等能力。平台本身作为业务中枢负责租户管理、权限控制与数据持久化，AI 对话与 Agent 执行能力由内置的 **CoPaw 引擎** 提供。

## 核心特性

- **多工作区** -- 每个工作区对应一个独立 Agent，支持技能 / MCP / 模型 / 频道 / 定时任务等维度的自定义配置
- **多渠道接入** -- Web SPA + 企业微信 Bot，消息通过统一网关路由
- **技能系统** -- 按需加载的可执行技能（CRM、销售报表、MySQL 查询、日报等），支持版本管理
- **MCP 集成** -- 工作区级别 MCP 服务绑定，扩展 Agent 工具能力
- **定时任务** -- Cron 表达式驱动的定时执行，支持 once / daily / interval / weekly / monthly 调度
- **模板广场** -- 预置工作区模板，一键创建标准化工作区
- **沙箱隔离** -- 每个 Agent 独立 Docker 容器，网络隔离 + 能力限制，空闲自动回收
- **Worker 池化** -- 多 CoPaw Worker 实例，Redis Lua 原子分配，健康检查与故障转移
- **企业 SSO** -- 集成 IDTrust / 深信服 aTrust 统一身份认证，JWT 鉴权

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | React 18 + TypeScript 5.8 + Vite 6 + Ant Design 5 + Zustand + i18next |
| 后端 | FastAPI + SQLAlchemy 2 (async) + asyncmy + Redis + Alembic |
| Agent 引擎 | AgentScope 1.0 + AgentScope Runtime 1.1 + APScheduler + Docker 沙箱 |
| 企微网关 | aiohttp + wecom-aibot-python-sdk |
| 数据库 | MySQL 8.0 + Redis |
| 反向代理 | Nginx |

## 系统架构

```
┌─────────────────────────────────────────────────────────┐
│                    Nginx (Port 80)                      │
│         静态文件服务 + API 反向代理 + SSE 支持           │
├─────────────────────────────────────────────────────────┤
│  Frontend (SPA)          Backend (FastAPI, Port 8000)   │
│  React + Ant Design       JWT Auth + AgentRouter        │
│                           SQLAlchemy ORM + Redis        │
├─────────────────────────────────────────────────────────┤
│  CoPaw Worker Pool (Ports 8088-8092, 默认 5 Workers)    │
│  ┌──────────┬──────────┬──────────┬──────────┐          │
│  │ Worker 0 │ Worker 1 │ Worker 2 │  ...     │          │
│  │ (8088)   │ (8089)   │ (8090)   │          │          │
│  └──────────┴──────────┴──────────┴──────────┘          │
│  每个 Worker 管理多个 Agent（工作区）                      │
├─────────────────────────────────────────────────────────┤
│  Docker Sandbox Containers                               │
│  每个 Agent 独立沙箱容器，懒加载 + TTL 回收               │
├─────────────────────────────────────────────────────────┤
│  wecom_gateway (Port 9000)                               │
│  企业微信 Bot WebSocket 连接 + 消息路由                   │
├─────────────────────────────────────────────────────────┤
│  MySQL 8.0 + Redis                                       │
└─────────────────────────────────────────────────────────┘
```

## 目录结构

```
cowork/
├── backend/              # FastAPI 后端服务（业务中枢）
│   └── app/
│       ├── api/v1/       #   API 路由（auth / user / admin / internal）
│       ├── models/       #   SQLAlchemy 数据模型
│       ├── services/     #   核心服务（AgentRouter, CoPawClient, Cron, Model...）
│       └── main.py       #   启动入口
├── frontend/             # React + TypeScript 前端应用
│   └── src/
│       ├── api/          #   API 调用封装（SSE 流式支持）
│       ├── pages/        #   页面（Admin / Chat / Workspaces / Plaza）
│       ├── components/   #   可复用组件
│       └── stores/       #   Zustand 状态管理
├── CoPaw/                # Agent 执行引擎（沙箱运行时）
│   └── src/copaw/app/
│       ├── multi_agent_manager.py  # 多 Agent 管理（懒加载 / 生命周期 / 热重载）
│       ├── runner/                 # Agent 执行引擎
│       ├── sandbox/                # Docker 硬化沙箱
│       └── agents/                 # ReAct Agent / Skills / Model Factory
├── wecom_gateway/        # 企业微信网关服务
│   └── main.py           #   Bot WebSocket + 消息路由
├── sandbox-custom/       # 自定义 Docker 沙箱镜像（中文字体 / PDF / Office 支持）
├── skills/               # 技能库（CRM / 报表 / MySQL / 日报等）
├── scripts/              # 部署脚本（install / init / start / stop / restart）
├── nginx/                # Nginx 配置模板
└── docs/                 # 项目文档
```

## 快速部署

### 环境要求

- Ubuntu 20.04+
- Python 3.12
- Node.js 20
- MySQL 8.0
- Redis
- Docker

### 一键安装

```bash
# 1. 安装系统依赖
bash scripts/install.sh

# 2. 初始化（生成 .env、建库、迁移、种子数据、构建前端、配置 Nginx）
bash scripts/init.sh

# 3. 启动所有服务
bash scripts/start.sh

# 4. 查看服务状态
bash scripts/status.sh
```

### 手动启动

```bash
# 启动 CoPaw Worker 集群（默认 5 个，端口 8088-8092）
bash scripts/start_copaw_cluster.sh

# 启动后端（uvicorn, 6 workers, port 8000）
bash scripts/start.sh

# 启动企微网关（可选）
bash scripts/start_wecom_gateway.sh

# 启动 Nginx
sudo systemctl start nginx
```

### 配置

编辑 `.env` 文件（由 `scripts/init.sh` 自动生成，基于 `.env.example`）：

```ini
# === 密钥（必须修改）===
JWT_SECRET_KEY=<your-random-32-hex>
AES_ENCRYPTION_KEY=<your-random-16-hex>

# === MySQL 配置 ===
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=<your-password>
MYSQL_DB=digital_colleague

# === Redis 配置 ===
REDIS_URL=redis://127.0.0.1:6379/0

# === CoPaw 配置 ===
COPAW_BASE_URL=http://127.0.0.1:8088

# === 端口配置 ===
PORT_NGINX=80
PORT_BACKEND=8000
```

## 使用指南

### 1. 管理员后台

访问 `/admin/login` 登录管理员账号，可管理：

- **Dashboard** -- 平台数据看板
- **Templates** -- 模板管理
- **Skills** -- 全局技能管理与版本发布
- **MCPs** -- MCP 服务注册
- **Models** -- LLM 模型提供商配置
- **Users / Departments** -- 用户与部门管理
- **Reviews** -- 审核管理

### 2. 用户端

- **模板广场** (`/user/plaza`) -- 浏览并选择模板创建工作区
- **工作区列表** (`/user/workspaces`) -- 管理我的工作区
- **聊天** (`/user/chat/:workspaceId`) -- 与 Agent 对话（支持 SSE 流式）
- **工作区详情** -- 配置基本信息、技能、MCP、模型、定时任务、频道、记忆等

### 3. 企业微信接入

通过企微网关，企业微信用户可直接与 Agent 对话，消息自动路由到 CoPaw 引擎。

## API 概览

| 模块 | 路径前缀 | 说明 |
|------|----------|------|
| 认证 | `/api/v1/auth` | OAuth2 / JWT / 企微绑定 |
| 用户 | `/api/v1/user/*` | 工作区 / 聊天 / 会话 / 技能 / MCP / 定时任务 / 广场 |
| 管理 | `/api/v1/admin/*` | 模板 / 技能 / MCP / 模型 / 用户 / 部门 / 审核 / 池状态 |
| 内部 | `/api/v1/internal/*` | CoPaw 路由代理 / Cron 触发 / 企微 IM 认证 |

## 数据模型

| 模型 | 表名 | 说明 |
|------|------|------|
| User | `user` | 平台用户（SSO + 企微绑定） |
| BusinessWorkspace | `business_workspace` | 工作区（对应 CoPaw Agent） |
| Session | `session` | 聊天会话（多渠道） |
| Skill | `skill` | 技能定义 |
| SkillVersion | `skill_version` | 技能版本 |
| Mcp | `mcp` | MCP 服务 |
| ModelProvider | `model_provider` | LLM 模型提供商 |
| ModelEntry | `model_entry` | 模型条目 |
| PlazaTemplate | `plaza_template` | 广场模板 |
| TemplateVersion | `template_version` | 模板版本 |
| ScheduledTask | `scheduled_task` | 定时任务 |
| Permission | `permission` | 资源权限（ACL） |

## 开发

### 前端开发

```bash
cd frontend
npm install
npm run dev          # 启动开发服务器 (port 5173)
npm run build        # 构建生产产物
npm run type-check   # TypeScript 类型检查
```

### 后端开发

```bash
cd backend
pip install -e ".[dev]"
# 启动开发服务器
uvicorn app.main:app --reload --port 8000
# 数据库迁移
alembic revision --autogenerate -m "description"
alembic upgrade head
```

### 添加技能

在 `skills/` 目录下新建目录，包含 `SKILL.md`（定义 + 指令）、`scripts/`（可执行脚本）、`references/`（参考文档），通过管理后台注册后即可使用。

## 贡献指南

本项目为内部项目，仅限授权团队成员开发。

## License

私有项目，保留所有权利。
