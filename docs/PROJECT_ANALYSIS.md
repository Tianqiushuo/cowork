# cowork-monkeyking 项目分析

## 定位与命名

- 后端 API 标题为「数字同事平台 API」（[`backend/app/main.py`](../backend/app/main.py)）。
- 前端包名为 `digital-colleague-frontend`（[`frontend/package.json`](../frontend/package.json)）。
- 默认 MySQL 库名 `digital_colleague`（[`backend/app/config.py`](../backend/app/config.py)）。

整体是**企业内 AI 工作台 / 数字同事**：模板广场、工作区、会话、模型与技能/MCP 绑定、定时任务、审核与权限等。

---

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | FastAPI、SQLAlchemy 2 async、asyncmy（MySQL）、Redis、Alembic、Pydantic Settings、JWT（python-jose）、httpx |
| 前端 | React 18、Vite 6、TypeScript、Ant Design 5、Zustand、react-router-dom 7、i18next、Less |
| 对话 UI | `@agentscope-ai/chat`、`@agentscope-ai/icons`（与聊天页集成） |

---

## 仓库布局（高层）

- **`backend/`**：单一 FastAPI 应用，`app/` 下分 `api`、`models`、`schemas`、`services`、`core`。
- **`frontend/`**：SPA，按 `pages/admin`、`pages/user`、`layouts`、`api/modules`、`stores` 组织。

环境变量通过仓库根目录与 `backend/.env`（本地）配置。

---

## 后端架构要点

### 入口与生命周期

- [`backend/app/main.py`](../backend/app/main.py)：启动时连接 Redis、构造 **CoPaw** 客户端，并尝试 `sync_all_models_to_copaw`；关闭时释放 CoPaw 与 Redis。
- CORS 放行 `localhost:5173` / `3000`（与 Vite 开发端口一致）。

### 对外 API 分层（[`backend/app/api/v1/__init__.py`](../backend/app/api/v1/__init__.py)）

- 前缀：`/api/v1`
- **认证**：`auth`
- **管理端** `/api/v1/admin`：模板、用户、部门、模型、看板、技能、MCP、审核、沙箱等
- **用户端** `/api/v1/user`：广场、工作区、聊天、会话、工作区模型/记忆/通知/技能/MCP/文件/配置/频道/定时任务、用户侧审核等
- **内部** `internal`、`internal_scheduled_tasks`：供调度或内部服务回调

### 与 CoPaw 的关系

- [`backend/app/services/copaw_client.py`](../backend/app/services/copaw_client.py)：`CoPawApiClient` 为「平台到 CoPaw 的唯一出口」，带普通 HTTP 与 **SSE 长连接** 专用客户端（避免流式超时）。
- 配置项：`COPAW_BASE_URL`、`COPAW_SERVICE_SECRET`（[`backend/app/config.py`](../backend/app/config.py)）。

业务上：**本平台管租户数据与权限，实际对话/Agent 能力由 CoPaw 执行**；模型同步在启动时推送到 CoPaw。

### 领域模型（[`backend/app/models/__init__.py`](../backend/app/models/__init__.py)）

核心实体包括：组织与用户/部门、广场模板与版本、**工作区**与**会话**、技能与 MCP 及实例绑定、权限与用户能力、模型厂商与条目、模板审核与审计日志、通知与评分、**定时任务**与日志、以及 ApiKey/Webhook/转写等杂项。

---

## 前端架构要点

### 路由与角色

- [`frontend/src/router/index.tsx`](../frontend/src/router/index.tsx)：`AuthGuard` + `RoleGuard`；`admin` 进 `/admin/*`，普通用户进 `/user/*`；根路径按角色重定向。
- 布局：`AdminLayout`、`UserLayout`、`ChatLayout`、`WorkspaceLayout`。

### 用户侧能力（与后端 user 路由对应）

- 广场、工作区列表、资产、全局聊天、工作区内多 Tab：**聊天、技能、MCP、频道、配置、记忆、模型、会话、文件、定时任务** 等页面均在 `frontend/src/pages/user/WorkspaceDetail/` 下。

### 状态与 API

- Zustand：`authStore`、`workspaceStore`、`appStore` 等。
- `frontend/src/api/modules` 按 admin/user 分模块，与后端 REST 对齐。

---

## 数据流示意（聊天 / 流式）

```mermaid
sequenceDiagram
  participant Browser
  participant FastAPI
  participant CoPaw
  Browser->>FastAPI: REST /api/v1/user/...
  FastAPI->>FastAPI: JWT 校验与业务逻辑
  FastAPI->>CoPaw: HTTP/SSE（CoPawApiClient）
  CoPaw-->>FastAPI: 流式响应
  FastAPI-->>Browser: SSE 或聚合结果
```

具体端点以实现为准，整体模式为「前端 ↔ 平台 API ↔ CoPaw」。

---

## 运维与本地开发依赖

- **MySQL**、**Redis**、**JWT_SECRET_KEY**、**AES_ENCRYPTION_KEY**、CoPaw 地址与密钥为运行必要条件（见 [`backend/app/config.py`](../backend/app/config.py)）。
- 数据库迁移：Alembic（[`backend/alembic/`](../backend/alembic/)）。

---

## 小结

| 维度 | 结论 |
|------|------|
| 产品形态 | 企业「数字同事」：模板广场 + 多工作区 + 会话与 Agent 能力扩展（技能/MCP/定时任务/频道等） |
| 架构风格 | 经典 BFF：本仓库为业务与权限中枢，**CoPaw 为推理与对话执行引擎** |
| 代码组织 | 后端按路由域拆分清晰；前端按角色与功能模块拆分，与工作区子页一一对应 |

深入某一条线（例如「聊天如何选模型」「定时任务如何触发 CoPaw」「审核流状态机」）时，可在对应模块源码中精读。
