# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**数字同事平台**（Digital Colleague Platform）：FastAPI + React 管理层，包装 CoPaw（基于 AgentScope 的 AI 助手引擎）。平台负责多用户认证、工作空间、模板、技能/MCP、频道管理；实际推理和 Agent 执行委托给 CoPaw。

## 系统架构

6 个运行时进程，通过 HTTP/SSE/WebSocket/Redis 互联：

```
浏览器 ←→ Nginx(:80) ←→ FastAPI Backend(:8000) ←→ CoPaw Worker Pool(:8088-8092)
                                    ↕                         ↕
                                  Redis                  Docker Sandbox
                                    ↕
                          WeChat Gateway(:9000) ←→ 企微WebSocket
```

### 端口分配

| 服务 | 端口 | 说明 |
|---|---|---|
| Nginx | 80 | 反向代理（前端静态 + API） |
| Backend | 8000 | FastAPI（uvicorn 6 workers） |
| CoPaw | 8088-8092 | Worker Pool（默认 5 个） |
| WeChat Gateway | 9000 | 企微消息网关 |
| MySQL | 3306 | 数据库 |
| Redis | 6379 | 缓存/锁/连接池状态 |
| Frontend Dev | 5173 | Vite 开发服务器 |

## Repository Layout

```
cowork-sundray/
├── backend/          # FastAPI 后端（业务逻辑、认证、数据库迁移、CoPaw 代理）
├── frontend/         # React 18 + Vite 6 + Ant Design 5 SPA
├── CoPaw/            # AI Agent 引擎（agents、tools、channels、memory、providers）
├── wecom_gateway/    # 企微消息网关（aiohttp + WebSocket）
├── scripts/          # 启动/停止/初始化脚本
├── nginx/            # Nginx 配置模板
├── skills/           # 技能插件目录
├── sandbox-custom/   # 自定义沙箱 Dockerfile
├── sessions_mount_dir/ # 会话存储
└── logs/             # 应用日志
```

## Common Commands

### Backend

```bash
bash scripts/start.sh        # 前台启动
bash scripts/start.sh -d     # 后台启动
bash scripts/stop.sh          # 停止所有服务（backend + CoPaw + wecom gateway）
bash scripts/status.sh         # 检查所有服务状态
bash scripts/restart.sh        # 重启 backend
bash scripts/init.sh           # 首次初始化（生成 .env、建库、迁移、构建前端、配置 nginx）
```

```bash
cd backend
source venv/bin/activate
alembic upgrade head           # 运行迁移
alembic revision --autogenerate -m "msg"  # 模型变更后生成迁移
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### CoPaw Worker Pool

```bash
bash scripts/start_copaw_cluster.sh    # 启动 CoPaw worker 集群（默认 5 个，端口 8088-8092）
bash scripts/stop_copaw_cluster.sh     # 停止所有 CoPaw worker
```

### WeChat Gateway

```bash
bash scripts/start_wecom_gateway.sh      # 前台启动
bash scripts/start_wecom_gateway.sh -d   # 后台启动
bash scripts/stop_wecom_gateway.sh       # 停止
```

### Frontend

```bash
cd frontend
npm install
npm run dev      # Vite dev server on 0.0.0.0:5173, proxies /api to localhost:8000
npm run build    # tsc + vite build -> dist/
npm run lint     # eslint
```

### CoPaw (subproject)

```bash
cd CoPaw
pip install -e ".[dev]"
pytest                          # all tests
pytest -m "not slow"           # exclude slow tests
pre-commit run --all-files
```

---

## Backend 详细架构（`backend/app/`）

### 入口（`main.py`）

- 异步 lifespan 管理启动和关闭
- 启动时：连接 Redis → 初始化 `AgentRouter` → 通过 Redis SETNX 锁确保只有一个 worker 拉起 CoPaw 集群 → 注册 worker 到 Redis → 同步模型配置 → 启动后台 leader election
- 中间件：CORS（允许 localhost:5173/3000）、请求日志（>1s 或 status≥400）
- 异常处理：`AppException`
- 健康检查：`GET /health`

### 配置（`config.py`）

Pydantic-settings 从 `.env` 加载：

| 类别 | 关键配置 |
|---|---|
| 数据库 | `MYSQL_HOST/PORT/USER/PASSWORD/DB`，async URL: `mysql+asyncmy://...` |
| Redis | `REDIS_URL`（默认 `redis://localhost:6379/0`） |
| JWT | `JWT_SECRET_KEY`、`JWT_ACCESS_TOKEN_EXPIRE_MINUTES`(360)、`JWT_REFRESH_TOKEN_EXPIRE_DAYS`(7)、`JWT_ALGORITHM`(HS256) |
| CoPaw 连接池 | `COPAW_BASE_URL`、`COPAW_POOL_SIZE`(5)、`COPAW_MAX_AGENTS_PER_WORKER`(10)、`COPAW_WORKER_IDLE_TIMEOUT`(1800s)、`COPAW_BASE_PORT`(8088)、`COPAW_LLM_MAX_CONCURRENT_PER_WORKER`(3) |
| 加密 | `AES_ENCRYPTION_KEY`（AES-GCM，用于模型密钥加密） |
| IDTrust OAuth2 | `IDT_CLIENT_ID/SECRET`、`IDT_AUTH_URL/TOKEN_URL/USER_INFO_URL` |
| 企微 | `WECOM_GATEWAY_URL`（默认 `http://127.0.0.1:9000`） |
| 存储 | `STORAGE_ROOT`（默认 `/data/digital-colleague/storage`） |

### 路由层（`api/v1/`）

```
/api/v1/
├── auth/                    # 登录、刷新 token、IDTrust OAuth2
├── upload/                  # 文件上传
├── common/                  # sys_dict、hrm_sys_user、hrm_sys_dept
├── admin/
│   ├── templates/           # 模板 CRUD + 版本管理
│   ├── models/              # 模型供应商 + 模型条目管理
│   ├── skills/              # 技能管理
│   ├── mcps/                # MCP 工具管理
│   ├── users/               # 用户管理（角色、禁用）
│   ├── departments/         # 部门管理
│   ├── reviews/             # 审核管理
│   ├── permissions/         # 资产权限管理
│   ├── dashboard/           # 仪表盘统计
│   ├── sandbox/             # 沙箱管理
│   └── pool_status/         # CoPaw worker 池状态
├── user/
│   ├── plaza/               # 模板广场
│   ├── workspaces/          # 工作空间 CRUD
│   ├── chat/                # 聊天（SSE 流式）
│   ├── sessions/            # 会话管理
│   ├── workspace_skills/    # 工作空间技能配置
│   ├── workspace_mcps/      # 工作空间 MCP 配置
│   ├── workspace_channels/  # 工作空间频道配置
│   ├── workspace_config/    # 工作空间基础配置
│   ├── workspace_crons/     # 定时任务
│   ├── workspace_memory/    # 记忆管理
│   ├── workspace_models/    # 工作空间模型配置
│   ├── workspace_files/     # 文件管理
│   ├── notifications/       # 通知
│   └── reviews/             # 用户审核
├── internal/                # 内部接口（CoPaw 清理、企微集成）
└── internal_scheduled_tasks/ # 定时任务触发
```

### 核心 Service

| Service | 文件 | 职责 |
|---|---|---|
| `AgentRouter` | `agent_router.py` | CoPaw worker 连接池管理、请求路由、负载均衡、健康检查、leader election |
| `ChatService` | `chat_service.py` | 接收用户消息 → 通过 AgentRouter 转发到 CoPaw → 返回 SSE 流 |
| `WorkspaceService` | `workspace_service.py` | 工作空间 CRUD，创建时调用 CoPaw 创建 agent |
| `TemplateService` | `template_service.py` | 模板管理，实例化时创建工作空间 + agent |
| `CronService` | `cron_service.py` | 定时任务，生成 cron 表达式并同步到宿主机 crontab |
| `IdentityService` | `identity_service.py` | JWT 认证（access + refresh token）、IDTrust OAuth2 |
| `PermissionService` | `permission_service.py` | 资产权限（技能/MCP/模型）的授权、撤销、检查 |
| `SkillService` | `skill_service.py` | 技能 CRUD + 安全扫描 |
| `MCPService` | `mcp_service.py` | MCP 工具 CRUD + 连接测试 |
| `ModelService` | `model_service.py` | 模型供应商/条目管理，密钥 AES-GCM 加密 |
| `UserService` | `user_service.py` | 用户列表、角色变更、禁用 |

### 数据模型（SQLAlchemy 2 async，MySQL）

| 模型 | 表 | 说明 |
|---|---|---|
| `User` | `users` | 用户（角色 admin/user、部门、IDTrust 关联） |
| `Workspace` | `workspaces` | 工作空间（关联 user + template，存 `copaw_agent_id`） |
| `Template` | `templates` | 模板（系统提示词、模型配置、技能/MCP 列表） |
| `Skill` | `skills` | 技能定义 |
| `MCP` | `mcps` | MCP 工具定义 |
| `ModelProvider` | `model_providers` | 模型供应商 |
| `ModelEntry` | `model_entries` | 模型条目（密钥加密存储） |
| `ScheduledTask` | `scheduled_tasks` | 定时任务 |
| `Review` | `reviews` | 审核记录 |
| `WorkspaceChannel` | `workspace_channels` | 频道配置（企微/飞书/钉钉/Telegram/Discord/API） |
| `AssetPermission` | `asset_permissions` | 资产权限关联 |

---

## CoPaw 详细架构（`CoPaw/src/copaw/`）

### 核心依赖

- `agentscope==1.0.18` — Agent 框架（提供 `ReActAgent` 基类、消息类型）
- `agentscope-runtime==1.1.2` — 运行时引擎（提供 `Runner` 基类、`AgentApp`、流式响应）

### 入口

- CLI：`copaw app` 命令（`cli/app_cmd.py`）→ uvicorn 启动 `copaw.app._app:app`
- FastAPI app（`app/_app.py`）：基于 `agentscope_runtime.engine.app.AgentApp`，包装 `DynamicMultiAgentRunner`

### API 路由（`app/routers/`）

```
/api/
├── chats/       # 聊天执行（runner.py）
├── agents/      # 多 Agent 管理（agents.py）
├── agent/files  # Agent 文件管理（agent.py）
├── skills/      # 技能管理（skills.py）
├── providers/   # LLM Provider 配置（providers.py）
├── tools/       # 工具执行（tools.py）
├── mcp/         # MCP 客户端管理（mcp.py）
└── workspace/   # 工作空间操作（workspace.py）
```

### AgentRunner（`app/runner/runner.py`）

- 继承 `agentscope_runtime.engine.runner.Runner`
- `async_run()` 处理 `AgentRequest` → `AgentResponse`
- Session 持久化：`SafeJSONSession`（JSON 文件存储）
- Tool-guard 审批流程：危险命令拦截 → 等待用户审批 → 超时自动拒绝（`TOOL_GUARD_APPROVAL_TIMEOUT_SECONDS`）
- 沙箱懒加载：首次需要时通过 `_global_sandbox_init_lock` 初始化 Docker 容器

### CoPawAgent（`agents/react_agent.py`）

- 继承 `agentscope.agent.ReActAgent` + `ToolGuardMixin`
- 初始化时加载系统提示词、技能工具、MCP 工具
- 通过 `ModelFactory`（`agents/model_factory.py`）创建 LLM 实例
- `ToolGuardMixin` 实现危险命令拦截

### Provider 体系（`providers/`）

- `ProviderManager` 管理所有 LLM 供应商
- 每个 provider 实现 `chat()`、`stream_chat()`、`list_models()` 接口
- 支持：OpenAI、Anthropic、Gemini、Ollama、Kimi、DeepSeek、Qwen、Zhipu、Minimax、Spark、Baichuan、Hunyuan、Doubao、SiliconFlow、Volcengine 等

### 技能系统（`agents/skills/`）

- `SkillsManager` 管理技能加载
- `SkillsHub` 提供技能注册中心
- 内置技能：web_search、image_gen、code_interpreter 等
- 技能本质是 Python 函数，被包装为 agent 可调用的 tool

### MCP 集成（`app/mcp/`）

- `MCPClientManager` 管理 MCP 服务器连接
- 支持 stdio 和 SSE 两种传输方式
- MCP 工具被转换为 agent 可调用的 `ServiceToolkit` 函数

### 安全层

- `ToolGuard`（`security/tool_guard/engine.py`）— 规则引擎，匹配危险命令模式
- `SkillScanner`（`security/skill_scanner/`）— 技能代码安全扫描（正则模式匹配，超时 30s）

### 沙箱（Docker）

- 每个工作空间一个 Docker 容器
- TTL 机制：空闲超时自动销毁（`COPAW_SANDBOX_TTL` 默认 300s）
- `sandbox_tools.py` 提供容器内代码执行能力
- 自定义镜像：`sandbox-custom/Dockerfile`

### 频道系统（`app/channels/`）

- `ChannelManager` 管理所有频道
- 支持：钉钉、飞书、Discord、QQ、Telegram、微信、API
- 每个频道实现消息收发和格式转换

### 多 Agent（`app/workspace/`）

- `WorkspaceManager` 管理工作空间内多个 agent
- `MultiAgentManager` 协调 agent 间交互

---

## Frontend 详细架构（`frontend/src/`）

### 技术栈

React 18 + Vite 6 + Ant Design 5 + Zustand 5 + React Router 7 + i18next + `@agentscope-ai/chat`

### Vite 配置（`vite.config.ts`）

- API 代理：`/api` → `http://localhost:8000`
- 静态代理：`/static/` → `http://itminio.sangfor.com`
- 自定义插件 `forceChatEmbedMessage`：替换 AgentScope Chat 组件内部 Message.js
- 路径别名：`@` → `src/`

### 路由结构

```
/ (root)
├── /login                          # 用户登录
├── /admin/login                    # 管理员登录
└── AuthGuard (protected)
    ├── / → RoleRedirect → /user/plaza
    ├── /admin/* (RoleGuard: admin only)
    │   ├── /admin/dashboard        # 仪表盘
    │   ├── /admin/templates        # 模板管理
    │   ├── /admin/templates/:id/edit # 模板编辑
    │   ├── /admin/skills           # 技能管理
    │   ├── /admin/mcps             # MCP 管理
    │   ├── /admin/users            # 用户管理
    │   ├── /admin/departments      # 部门管理
    │   ├── /admin/models           # 模型管理
    │   └── /admin/reviews          # 审核管理
    └── /user/* (RoleGuard: user or admin)
        ├── /user/plaza             # 模板广场
        ├── /user/workspaces        # 我的工作空间
        ├── /user/assets            # 我的资产
        ├── /user/reviews           # 我的审核
        ├── /user/chat/:workspaceId # 独立聊天界面（ChatLayout）
        └── /user/workspaces/:id/*  # 工作空间详情（WorkspaceLayout）
            ├── /chat               # 聊天
            ├── /basic              # 基础配置
            ├── /workspace          # 工作空间配置
            ├── /skills             # 技能配置
            ├── /mcps               # MCP 配置
            ├── /channels           # 频道配置
            ├── /config             # 高级配置
            ├── /crons              # 定时任务
            ├── /memory             # 记忆管理
            ├── /models             # 模型配置
            └── /sessions           # 会话管理
```

### 状态管理（Zustand stores）

- `authStore` — 用户认证状态、token 管理、自动刷新
- `workspaceStore` — 当前工作空间状态
- `appStore` — 全局应用状态

### API 层（`api/modules/`）

- 按 `admin/` 和 `user/` 分模块
- 通过 axios 调用 backend `/api/v1/*`
- 聊天使用 SSE 流式传输
- Base URL：`import.meta.env.VITE_API_BASE_URL`，前缀 `/api/v1`

### 布局组件（`layouts/`）

| Layout | 用途 |
|---|---|
| `SharedLayout` | 公共页面（登录） |
| `AdminLayout` | 管理后台（可折叠侧边栏） |
| `UserLayout` | 用户门户（顶部导航） |
| `ChatLayout` | 聊天界面 |
| `WorkspaceLayout` | 工作空间详情（侧边栏导航） |

---

## WeChat Gateway 详细架构（`wecom_gateway/`）

### 技术栈

aiohttp HTTP 服务 + `wecom-aibot-python-sdk` WebSocket 客户端

### 核心流程

1. 启动时从 backend `GET /internal/wecom/agents` 拉取所有企微 bot 配置
2. 为每个 bot 创建 `BotConnection`，通过 SDK 建立 WebSocket 连接
3. 收到企微消息 → 调用 backend `POST /api/v1/user/chat` SSE 流 → 将响应分块发回企微
4. 支持消息聚合（`MESSAGE_AGGREGATE_MS`）、文件上传（512KB 分块）、图片压缩（1.9MB 限制）
5. 用户认证通过 backend `/internal/wecom/im-auth`

### 模块

| 文件 | 职责 |
|---|---|
| `main.py` | aiohttp HTTP 服务入口 |
| `manager.py` | `ConnectionManager`：管理多个 BotConnection，支持热重载 |
| `connection.py` | `BotConnection`：WebSocket 连接、消息收发、文件处理 |
| `chat_client.py` | Backend API 集成（SSE 聊天流、文件上传下载） |
| `auth.py` | 企微用户认证（调用 backend im-auth） |
| `media.py` | 媒体工具（markdown 表格转换、图片压缩） |
| `config.py` | 配置加载 |

### API

- `GET /health` — 健康检查
- `GET /connections` — 查看所有 bot 连接状态
- `POST /connections/reload` — 热重载 bot 配置
- `POST /messages/send` — 主动发送消息

---

## 模块间交互

| 交互路径 | 协议 | 说明 |
|---|---|---|
| Frontend → Backend | HTTP/SSE | 所有业务请求，聊天走 SSE 流 |
| Backend → CoPaw | HTTP/SSE | 通过 `AgentRouter` 路由到 worker pool，聊天走 SSE |
| Backend → Redis | TCP | session、分布式锁、worker 注册、连接池状态、leader election |
| Backend → MySQL | TCP | 所有业务数据持久化（asyncmy 异步驱动） |
| WeChat Gateway → Backend | HTTP/SSE | 认证（im-auth）+ 聊天代理 |
| WeChat Gateway → 企微 | WebSocket | 消息收发（wecom-aibot-python-sdk） |
| CoPaw → Docker | Docker API | 沙箱容器创建/销毁/执行 |
| CoPaw → LLM APIs | HTTP | 各厂商大模型调用（通过 Provider 体系） |
| CoPaw → MCP Servers | stdio/SSE | MCP 工具调用 |
| Nginx → Frontend/Backend | HTTP | 反向代理 + 静态文件托管 + SSE 支持 |

## Environment & Configuration

- `.env` at repo root is copied into `backend/.env` during `scripts/init.sh`. Backend loads from its local `.env`.
- `COPAW_BASE_URL` defaults to `http://127.0.0.1:8088` in `.env` and `http://copaw:8088` in `config.py` fallback.
- CoPaw sandbox is controlled by `COPAW_SANDBOX_ENABLED` (1/true enables Docker sandbox per workspace).
- `COPAW_SANDBOX_TTL` defaults to 300s (idle container cleanup).
- WeChat Gateway 配置在 `wecom_gateway/.env`，通过 `SERVICE_SECRET` 与 backend 互信。

## Testing

- **Backend**: no dedicated test suite; validation through CoPaw tests and manual/API testing.
- **CoPaw**: tests in `CoPaw/tests/` (pytest). Use `pytest -m "not slow"` for a fast run.
- **Frontend**: no test script; lint with `npm run lint`.

## Notable Conventions

- Backend line-length target is 79 for Black/Flake8 (see `CoPaw/.pre-commit-config.yaml`).
- Frontend uses `@/` path alias mapping to `frontend/src/`.
- When modifying `backend/` code, run `alembic revision --autogenerate -m "msg"` if models change.
- CoPaw frontend (console) lives inside `CoPaw/console/`, but the **platform frontend** is `frontend/`; do not confuse the two.
