# CoPaw Cowork 项目架构文档

## 项目概述

CoPaw Cowork 是一个基于 AI Agent 的协作平台，支持多工作区、多渠道（Web/企微/飞书）的智能对话系统。

---

## 1. 整体架构

```
┌─────────────────────────────────────────────────────────┐
│                    Nginx (Port 80)                      │
├─────────────────────────────────────────────────────────┤
│  Frontend (Port 5173)  │  Backend (Port 8000)           │
├─────────────────────────────────────────────────────────┤
│  Backend (FastAPI)                                      │
│  - AgentRouter (Redis + Lua 原子分配)                    │
│  - SQLAlchemy ORM (asyncmy)                             │
│  - JWT Auth + IDTrust OAuth2                            │
├─────────────────────────────────────────────────────────┤
│  CoPaw Worker Pool (Ports 8088-8092)                    │
│  - Worker 0 (8088) / Worker 1 (8089) / ...              │
│  - 每个 Worker 管理多个 Agent（工作区）                   │
├─────────────────────────────────────────────────────────┤
│  Docker Sandbox Containers                              │
│  - Hardened sandbox（网络隔离 + 能力限制）               │
│  - 每个 Agent 懒加载一个沙箱容器                         │
├─────────────────────────────────────────────────────────┤
│  wecom_gateway (Port 9000)                              │
│  - Bot WebSocket 连接管理                               │
│  - 消息路由到 CoPaw                                     │
├─────────────────────────────────────────────────────────┤
│  MySQL + Redis                                          │
└─────────────────────────────────────────────────────────┘
```

---

## 2. 目录结构

```
/root/cowork-sundray/
├── backend/          # FastAPI 后端服务
├── frontend/         # React + TypeScript 前端
├── CoPaw/            # Agent 执行引擎（沙箱运行时）
├── wecom_gateway/    # 企业微信网关服务
├── skills/           # 技能库
├── nginx/            # Nginx 配置
└── scripts/          # 部署脚本
```

---

## 3. Backend（FastAPI）

**入口：** `backend/app/main.py`
**配置：** `backend/app/config.py`
**数据库：** `backend/app/database.py`（SQLAlchemy 异步，asyncmy 驱动，pool_size=20）

### 3.1 API 路由结构

`backend/app/api/v1/`

| 模块 | 路径 | 功能 |
|------|------|------|
| 认证 | `auth.py` | IDTrust OAuth2、JWT 签发、企微绑定 |
| 工作区 | `user/workspaces.py` | 工作区 CRUD |
| 聊天 | `user/chat.py` | SSE 流式聊天 |
| 会话 | `user/sessions.py` | 会话管理 |
| 技能 | `user/workspace_skills.py` | 工作区技能绑定 |
| MCP | `user/workspace_mcps.py` | 工作区 MCP 绑定 |
| 模型 | `user/workspace_models.py` | 工作区模型配置 |
| 定时任务 | `user/workspace_crons.py` | Cron 管理 |
| 频道 | `user/workspace_channels.py` | 频道配置 |
| 文件 | `user/workspace_files.py` | 工作区文件管理 |
| 广场 | `user/plaza.py` | 模板广场 |
| 通知 | `user/notifications.py` | 通知系统 |
| 管理-模型 | `admin/models.py` | 模型提供商管理 |
| 管理-技能 | `admin/skills.py` | 全局技能管理 |
| 管理-MCP | `admin/mcps.py` | 全局 MCP 管理 |
| 管理-模板 | `admin/templates.py` | 模板管理 |
| 管理-权限 | `admin/permissions.py` | 权限管理 |
| 管理-池状态 | `admin/pool_status.py` | CoPaw 池状态监控 |
| 内部-路由 | `internal/internal.py` | CoPaw 路由代理、Cron 触发 |
| 内部-企微 | `internal/internal_wecom.py` | 企微用户映射、IM 认证 |
| 内部-Cron | `internal/internal_scheduled_tasks.py` | 定时任务 CRUD（CoPaw 调用） |

### 3.2 数据模型

`backend/app/models/`

| 模型 | 表名 | 说明 |
|------|------|------|
| `User` | `user` | 平台用户（SSO + 企微绑定） |
| `BusinessWorkspace` | `business_workspace` | 工作区（对应 CoPaw Agent） |
| `Session` | `session` | 聊天会话（多渠道） |
| `Skill` | `skill` | 技能定义 |
| `SkillVersion` | `skill_version` | 技能版本历史 |
| `Mcp` | `mcp` | MCP 服务配置 |
| `ModelProvider` | `model_provider` | LLM 提供商 |
| `ModelEntry` | `model_entry` | 具体模型（含权限控制） |
| `PlazaTemplate` | `plaza_template` | 广场模板 |
| `TemplateVersion` | `template_version` | 模板版本 |
| `ScheduledTask` | `scheduled_task` | 定时任务 |
| `ScheduledTaskLog` | `scheduled_task_log` | 定时任务执行日志 |
| `Permission` | `permission` | 资源权限（模板/技能/MCP/模型） |

**表关系：**
```
user (1) → (N) business_workspace
user (1) → (N) skill (owner_type='user')
business_workspace (1) → (N) session
business_workspace (1) → (N) scheduled_task
plaza_template (1) → (N) template_version
model_provider (1) → (N) model_entry
permission ← asset_type 指向 template/skill/mcp/model_entry
```

### 3.3 核心服务

`backend/app/services/`

| 服务 | 文件 | 功能 |
|------|------|------|
| Worker 池化 | `agent_router.py` | Redis Lua 原子分配、健康检查、故障转移 |
| CoPaw 客户端 | `copaw_client.py` | 统一出口，支持 SSE 流式、超时管理 |
| 定时任务 | `cron_service.py` | Cron 表达式生成、下次执行时间计算 |
| 模型管理 | `model_service.py` | 模型提供商/条目管理、权限可见性 SQL |
| 模型同步 | `model_sync.py` | 模型同步到 CoPaw Worker |
| 权限检查 | `permission_service.py` | 权限检查与授予 |
| 企微广场 | `plaza_wecom_service.py` | 企微广场模板服务 |

---

## 4. Frontend（React + TypeScript）

**路径：** `frontend/src/`

**技术栈：** React 18.3 + TypeScript 5.8 + Vite 6.0 + Ant Design 5.24 + Zustand 5.0 + React Router 7.1 + i18next 24.2

### 4.1 目录结构

```
frontend/src/
├── api/              # API 调用层（request.ts 封装 + modules/）
├── components/       # 可复用组件
├── pages/
│   ├── admin/        # 管理后台（Dashboard/Models/Skills/MCPs/Templates/Permissions）
│   └── user/         # 用户端
│       ├── Chat/                 # 聊天页面（SSE 流式）
│       ├── Workspaces/           # 工作区列表
│       ├── WorkspaceDetail/      # 工作区详情
│       │   ├── ChatPage.tsx
│       │   ├── SkillsPage.tsx
│       │   ├── McpsPage.tsx
│       │   ├── ModelsPage.tsx
│       │   ├── CronsPage.tsx
│       │   ├── ChannelsPage.tsx
│       │   ├── MemoryPage.tsx
│       │   └── WorkspaceFilesPage.tsx
│       └── Plaza/                # 广场
├── stores/           # Zustand 状态（authStore / appStore / workspaceStore）
├── layouts/          # 布局（ChatLayout / AdminLayout / UserLayout）
├── hooks/            # 自定义 Hooks
├── utils/            # 工具函数
└── locales/          # 国际化文件
```

### 4.2 API 请求层

`frontend/src/api/request.ts`
- Token 管理（localStorage + Zustand）
- 请求去重（inflight GET 合并）
- SSE 流式支持

---

## 5. CoPaw（Agent 执行引擎）

**路径：** `CoPaw/src/copaw/`

**技术栈：** AgentScope 1.0.18 + AgentScope Runtime 1.1.2 + APScheduler 3.11.2 + Docker

### 5.1 核心模块

| 模块 | 路径 | 功能 |
|------|------|------|
| 主应用 | `app/_app.py` | FastAPI 应用入口 |
| 多 Agent 管理 | `app/multi_agent_manager.py` | 懒加载、生命周期、热重载 |
| Runner | `app/runner/runner.py` | Agent 执行引擎（AgentScope） |
| Chat 管理 | `app/runner/manager.py` | Chat 管理器 |
| 会话 | `app/runner/session.py` | 会话管理 |
| 任务追踪 | `app/runner/task_tracker.py` | 任务追踪 |
| 命令分发 | `app/runner/command_dispatch.py` | 命令分发 |
| Cron 管理 | `app/crons/manager.py` | APScheduler 驱动 |
| Cron 执行 | `app/crons/executor.py` | 任务执行（send_text / stream_query） |
| ReAct Agent | `agents/react_agent.py` | ReAct Agent 实现 |
| 技能管理 | `agents/skills_manager.py` | 技能加载与管理 |
| 模型工厂 | `agents/model_factory.py` | LLM 模型实例化 |
| 模型路由 | `agents/routing_chat_model.py` | 多模型路由 |
| 硬化沙箱 | `sandbox/hardened_sandbox.py` | Docker 容器（网络隔离 + 能力限制） |

### 5.2 API 路由

`CoPaw/src/copaw/app/routers/`

| 路由 | 功能 |
|------|------|
| `agents.py` | 多 Agent 管理（创建/列表/删除） |
| `agent_scoped.py` | Agent 上下文中间件 |
| `chats.py` | 聊天接口（stream_query / send_event） |
| `crons/api.py` | Cron 任务 API |
| `skills.py` | 技能管理 |
| `mcp.py` | MCP 客户端管理 |
| `config.py` | 配置管理 |
| `workspace.py` | 工作区文件管理 |

### 5.3 沙箱（Docker Sandbox）

- **懒加载：** Agent 首次使用时才创建容器
- **TTL 机制：** 空闲超时后自动销毁
- **恢复机制：** 容器异常时自动重建
- **无池化：** 每个 Agent 独立容器，不共享
- **全局初始化锁：** `runner.py` 防止并发端口分配冲突
- **`_destroy_sandbox()`：** 增加容器清理验证逻辑（测试中）

### 5.4 支持的 LLM 提供商

`CoPaw/src/copaw/providers/`
- OpenAI / Anthropic / Gemini / Ollama / DashScope 等

---

## 6. Worker 池化架构

**关键文件：** `backend/app/services/agent_router.py`

### 6.1 配置参数（`backend/app/config.py`）

```python
COPAW_POOL_SIZE = 5                      # Worker 数量
COPAW_MAX_AGENTS_PER_WORKER = 10         # 每个 Worker 最多 Agent 数
COPAW_WORKER_IDLE_TIMEOUT = 900          # 空闲超时（秒）
COPAW_LLM_MAX_CONCURRENT_PER_WORKER = 3  # 每个 Worker 最多并发 LLM 请求
```

### 6.2 分配机制（Redis Lua 脚本）

1. **亲和性查找：** Agent 已有 Worker 映射，优先复用
2. **DB hint fallback：** 从数据库读取 instance_url
3. **Fill target 优先：** 优先填满当前目标 Worker
4. **遍历最小 index：** 找最小 index 的有空位 Worker

### 6.3 Startup Lock（启动锁）

- Redis SETNX 实现
- 编码 `{pid, hostname}` 用于故障检测
- 支持 stale lock 接管
- Leader 选举：`main.py` 中 `_bg_leader_loop`

### 6.4 健康检查与故障转移

- 定期 ping Worker
- 标记不健康 Worker
- 自动转移 Agent 到健康 Worker

---

## 7. 定时任务系统

### 7.1 Backend 端（`backend/app/services/cron_service.py`）

**支持的调度类型：**
- `once` - 单次执行
- `daily` - 每天指定时间（支持工作日过滤）
- `interval` - 每 N 小时
- `weekly` - 每周指定日期
- `monthly` - 每月指定日期（first/mid/last）

### 7.2 CoPaw 端（`CoPaw/src/copaw/app/crons/`）

- APScheduler 驱动（Cron + Interval 触发器）
- 心跳任务支持
- 超时控制

### 7.3 触发流程

```
宿主机 cron 到期
  → POST /internal/cron/trigger/{task_id}
  → Backend 验证 token，获取 Worker
  → 调用 CoPaw 执行任务
  → CoPaw 发送结果到指定频道
```

---

## 8. 企微（wecom）集成

**路径：** `wecom_gateway/`

### 8.1 网关服务

| 文件 | 功能 |
|------|------|
| `main.py` | FastAPI 入口 |
| `manager.py` | Bot 连接管理（热更新、diff 对比） |
| `connection.py` | WebSocket 连接管理 |
| `chat_client.py` | 消息编码/解码、企微 API |

**HTTP 接口：**
- `GET /health` - 健康检查
- `GET /connections` - 连接列表
- `POST /connections/reload` - 热更新
- `POST /messages/send` - 主动发送消息

### 8.2 认证流程

```
企微用户发消息
  → wecom_gateway 接收 WebSocket 消息
  → 调用 Backend /internal/wecom/im-auth
  → Backend 查询用户映射，签发 JWT
  → 返回 authorization header 给 CoPaw
  → CoPaw 写入 .dc_platform_authorization 文件
```

### 8.3 用户映射

- `wecom_userid` → `user.user_code`
- 支持 plaza（广场）和 personal（个人）两种模式
- plaza 模式自动创建工作区

### 8.4 消息过滤

- `wecom_filter_tool_messages` - 过滤工具消息
- `wecom_filter_thinking` - 过滤思考过程

---

## 9. 权限系统

**文件：** `backend/app/models/permission.py`

```sql
permission (
    asset_type: ENUM('template', 'skill', 'mcp', 'model_entry'),
    asset_id: BIGINT,
    grantee_type: ENUM('all', 'department', 'user'),
    grantee_id: VARCHAR(50)
)
```

**可见性规则：**
- 无 permission 记录 = 全员可见
- 有记录时 = all / 部门 / 用户并集
- 管理员不受条目级 ACL 限制

**SQL 可见性检查：** `model_service.py:30-73`（SQLAlchemy exists() 子查询）

---

## 10. 关键业务流程

### 10.1 用户创建工作区

```
前端 POST /api/v1/user/workspaces
  → Backend 创建 BusinessWorkspace 记录
  → 异步调用 CoPaw 创建 Agent
  → 写入工作区配置文件到磁盘
  → 触发 CoPaw reload
```

### 10.2 聊天消息流

```
前端 POST /api/v1/user/chat (SSE)
  → Backend 验证工作区和会话
  → AgentRouter 获取 Worker（Redis Lua）
  → 转发请求到 CoPaw Worker
  → CoPaw 执行 ReAct Agent，流式返回
  → Backend 转发 SSE 事件到前端
```

### 10.3 企微消息流

```
企微用户发消息
  → wecom_gateway 接收
  → Backend /internal/wecom/im-auth 获取 JWT + workspace_id
  → wecom_gateway 转发消息到 CoPaw
  → CoPaw 执行 Agent，返回结果
  → wecom_gateway 发送结果回企微
```

---

## 11. 技术栈总结

| 层级 | 技术 |
|------|------|
| 前端 | React 18 + TypeScript + Vite + Ant Design |
| 后端 | FastAPI + SQLAlchemy + Pydantic |
| 数据库 | MySQL 8.0+ |
| 缓存/锁 | Redis 5.2+ |
| Agent 运行时 | AgentScope 1.0.18 + AgentScope Runtime 1.1.2 |
| 沙箱 | Docker + hardened sandbox |
| 调度 | APScheduler 3.11.2 |
| 企微集成 | wecom-aibot-python-sdk 1.0.2 |
| LLM 支持 | OpenAI / Anthropic / Gemini / Ollama / DashScope |

---

## 12. 关键文件速查

| 功能 | 文件路径 |
|------|---------|
| 后端入口 | `backend/app/main.py` |
| 后端配置 | `backend/app/config.py` |
| Worker 池化 | `backend/app/services/agent_router.py` |
| CoPaw 客户端 | `backend/app/services/copaw_client.py` |
| 定时任务服务 | `backend/app/services/cron_service.py` |
| 企微内部 API | `backend/app/api/v1/internal/internal_wecom.py` |
| 前端入口 | `frontend/src/main.tsx` |
| 前端 API 封装 | `frontend/src/api/request.ts` |
| CoPaw 主应用 | `CoPaw/src/copaw/app/_app.py` |
| CoPaw Runner | `CoPaw/src/copaw/app/runner/runner.py` |
| CoPaw Cron | `CoPaw/src/copaw/app/crons/manager.py` |
| 企微网关 | `wecom_gateway/main.py` |
| 数据库迁移 | `backend/alembic/versions/` |
