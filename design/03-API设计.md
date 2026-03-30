# 数字同事平台 · API 设计

> 关联文档：`00-架构总览` / `01-数据模型` / `02-核心业务流程`

---

## 一、API 分层

```
                    ┌─────────────┐
      外部请求 ──→  │ API Gateway │  鉴权 + 限流 + 审计
                    └──────┬──────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
    ┌─────▼─────┐  ┌──────▼──────┐  ┌──────▼──────┐
    │ Admin API │  │  User API   │  │Internal API │
    │ /api/v1/  │  │  /api/v1/   │  │ /api/v1/    │
    │  admin/*  │  │  user/*     │  │ internal/*  │
    └───────────┘  └─────────────┘  └─────────────┘
```

---

## 二、认证 API

```
POST   /api/v1/auth/login                       邮箱密码登录
POST   /api/v1/auth/sso/callback                SSO 回调
POST   /api/v1/auth/refresh                     刷新 Token
GET    /api/v1/auth/me                          当前用户信息
POST   /api/v1/auth/logout                      登出
```

---

## 三、Admin API（管理员）

### 3.1 模板管理

```
POST   /api/v1/admin/templates                   创建模板
GET    /api/v1/admin/templates                   模板列表
GET    /api/v1/admin/templates/:id               模板详情
PUT    /api/v1/admin/templates/:id               更新模板
DELETE /api/v1/admin/templates/:id               删除模板
POST   /api/v1/admin/templates/:id/publish       发布新版本
POST   /api/v1/admin/templates/:id/offline       下线
GET    /api/v1/admin/templates/:id/versions      版本列表
GET    /api/v1/admin/templates/:id/versions/:v   版本详情
POST   /api/v1/admin/templates/:id/rollback/:v   回滚到指定版本
```

**`POST /admin/templates` 创建模板请求体**：

```json
{
  "name": "模板名称",
  "description": "模板描述",
  "avatar_url": "头像URL（可选）",
  "category": "分类标签（可选）",
  "usage_mode": "direct_only | collectible | both",
  "expires_at": "有效期（可选，ISO 8601）",
  "config_snapshot": {
    "profile_md": "...",
    "soul_md": "...",
    "agents_md": "...",
    "channel_config": {},
    "agent_running_config": {},
    "env_vars": {},
    "tools_config": {},
    "security_config": {},
    "default_model_id": null,
    "cron_enabled": true
  },
  "skill_bindings": [
    { "skill_id": 1, "skill_version": 3 }
  ],
  "mcp_bindings": [
    { "mcp_id": 5, "config_snapshot": {} }
  ],
  "permissions": [
    { "grantee_type": "all", "grantee_id": "__ALL__" }
  ]
}
```

创建时自动生成 `template_version` version=1（MVP 阶段不暴露版本管理 UI，但数据模型保持一致）。

**`POST /admin/templates/:id/publish` 发布新版本请求体**：

```json
{
  "version_label": "v1.2.0（可选，语义化版本标签）",
  "changelog": "更新说明（必填）",
  "config_snapshot": { "...同上..." },
  "skill_bindings": [...],
  "mcp_bindings": [...]
}
```

发布后自动递增 `version`，更新 `plaza_template.current_version`。同时触发异步任务同步所有该模板的直用 Workspace。

**`POST /admin/templates/:id/rollback/:v` 回滚行为**：

回滚 = 基于目标版本创建一个新版本（内容复制自旧版本），`current_version` 指向新版本。不修改历史版本记录，保证版本链完整可追溯。

```json
// 请求体（可选）
{
  "changelog": "回滚到 v2 的配置（可选，不填则自动生成）"
}
// 响应
{
  "new_version": 6,
  "rollback_from": 5,
  "rollback_to": 2
}
```

### 3.2 全局 Skill 管理

```
POST   /api/v1/admin/skills                      创建 Skill（首个版本）
GET    /api/v1/admin/skills                      列表
GET    /api/v1/admin/skills/:id                  详情
PUT    /api/v1/admin/skills/:id                  更新基本信息
DELETE /api/v1/admin/skills/:id                  删除
POST   /api/v1/admin/skills/:id/versions         发布新版本（上传包 + changelog）
GET    /api/v1/admin/skills/:id/versions         版本历史列表
GET    /api/v1/admin/skills/:id/versions/:v      某版本详情
```

### 3.3 全局 MCP 管理

```
POST   /api/v1/admin/mcps                        添加 MCP
GET    /api/v1/admin/mcps                        列表
GET    /api/v1/admin/mcps/:id                    详情
PUT    /api/v1/admin/mcps/:id                    更新
DELETE /api/v1/admin/mcps/:id                    删除
POST   /api/v1/admin/mcps/:id/test               测试连通性
```

### 3.4 权限管理

```
POST   /api/v1/admin/permissions                 授权
DELETE /api/v1/admin/permissions/:id             撤销授权
GET    /api/v1/admin/permissions?asset_type=&asset_id=  查询授权
```

### 3.5 用户管理

```
GET    /api/v1/admin/users                       用户列表
POST   /api/v1/admin/users                       创建用户
POST   /api/v1/admin/users/import                批量导入 (CSV)
PUT    /api/v1/admin/users/:id                   更新
PUT    /api/v1/admin/users/:id/disable           禁用
```

### 3.6 组织架构

```
GET    /api/v1/admin/departments                 部门树
POST   /api/v1/admin/departments                 创建部门
PUT    /api/v1/admin/departments/:id             更新
DELETE /api/v1/admin/departments/:id             删除
```

### 3.7 LLM 模型管理

```
POST   /api/v1/admin/model-providers             添加供应商
GET    /api/v1/admin/model-providers             列表
PUT    /api/v1/admin/model-providers/:id         更新
DELETE /api/v1/admin/model-providers/:id         删除
POST   /api/v1/admin/model-providers/:id/test    测试连通性
POST   /api/v1/admin/model-entries               添加模型
PUT    /api/v1/admin/model-entries/:id           更新
DELETE /api/v1/admin/model-entries/:id           删除
```

### 3.8 审核

```
GET    /api/v1/admin/reviews                     审核列表
GET    /api/v1/admin/reviews/:id                 审核详情
POST   /api/v1/admin/reviews/:id/approve         通过
POST   /api/v1/admin/reviews/:id/reject          拒绝
```

### 3.9 监控与审计

```
GET    /api/v1/admin/dashboard/overview          概览
GET    /api/v1/admin/dashboard/token-usage       Token 用量
GET    /api/v1/admin/dashboard/active-users      活跃用户
GET    /api/v1/admin/audit-logs                  审计日志
```

### 3.10 语音转写配置

```
GET    /api/v1/admin/transcription               当前语音转写配置
PUT    /api/v1/admin/transcription               更新语音转写配置
```

**`PUT /admin/transcription` 请求体**：

```json
{
  "provider_type": "disabled | whisper_api | local_whisper",
  "provider_id": "关联的 model_provider.provider_key（可选）"
}
```

### 3.11 Webhook 订阅管理（Phase 4）

```
GET    /api/v1/admin/webhooks                    订阅列表
POST   /api/v1/admin/webhooks                    创建订阅
PUT    /api/v1/admin/webhooks/:id                更新
DELETE /api/v1/admin/webhooks/:id                删除
POST   /api/v1/admin/webhooks/:id/test           测试推送
```

**`POST /admin/webhooks` 请求体**：

```json
{
  "url": "https://example.com/webhook",
  "secret": "签名密钥",
  "events": ["template.published", "review.completed", "chat.completed"]
}
```

### 3.12 Open API Key 管理（Phase 4）

```
GET    /api/v1/admin/api-keys                    Key 列表（仅展示前缀）
POST   /api/v1/admin/api-keys                    创建 Key（仅创建时返回完整 Key）
DELETE /api/v1/admin/api-keys/:id                吊销 Key
```

**`POST /admin/api-keys` 请求体**：

```json
{
  "name": "用途描述",
  "expires_at": "过期时间（可选，ISO 8601）"
}
```

**响应**（仅创建时返回完整 Key，后续不可再查看）：

```json
{
  "id": 1,
  "name": "数据同步",
  "key": "sk-xxxxxxxxxxxxxxxxxxxx",
  "key_prefix": "sk-xxxx",
  "expires_at": null,
  "created_at": "..."
}
```

---

## 四、User API（员工）

### 4.1 广场

```
GET    /api/v1/user/plaza/templates              广场模板列表（权限过滤后）
GET    /api/v1/user/plaza/templates/:id          模板详情
```

### 4.2 对话

```
POST   /api/v1/user/chat                         发送消息（SSE 流式响应）
POST   /api/v1/user/chat/stop                    中断回复
GET    /api/v1/user/workspaces/:wid/sessions     会话列表
POST   /api/v1/user/workspaces/:wid/sessions     创建新会话（先调用 CoPaw 创建 Chat，成功后再创建平台 Session，见 01 §16.2）
DELETE /api/v1/user/sessions/:sid                删除会话
GET    /api/v1/user/sessions/:sid/history        对话历史
```

**`POST /user/chat` 请求体**：

```json
{
  "workspace_id": "业务 Workspace ID（必填）",
  "session_id": "会话 ID（必填，首次对话时由 POST /sessions 创建）",
  "input": [
    {
      "role": "user",
      "content": [
        { "type": "text", "text": "用户消息" },
        { "type": "image", "image_url": "附件URL" }
      ]
    }
  ]
}
```

> **注意**：请求体中**没有 `model_id` 参数**。CoPaw 的 `AgentRequest` 不支持 per-request 模型选择，对话时使用 Agent 当前的 `active_model`。用户切换模型通过 `PUT /user/workspaces/:wid/models/active` 提前完成（见 4.10 节）。

平台收到请求后：
1. 校验 `workspace_id` 归属 + `session_id` 归属
2. 透传到 CoPaw：`POST /api/agents/{copaw_agent_id}/console/chat`，SSE 响应直接透传给前端
3. SSE 格式与 CoPaw 完全一致（见 `00-架构总览` 1.4 节 SSE 流式响应格式）

**`POST /user/chat/stop` 请求体**：

```json
{
  "workspace_id": "业务 Workspace ID（必填）",
  "session_id": "会话 ID（必填）"
}
```

平台转发到 CoPaw：`POST /api/agents/{copaw_agent_id}/console/chat/stop?chat_id={copaw_chat_id}`

### 4.3 Workspace 管理

```
GET    /api/v1/user/workspaces                   我的 Workspace 列表
POST   /api/v1/user/workspaces/collect/:tid      收藏模板（创建个人实例）
POST   /api/v1/user/workspaces                   创建个人实例（自建）
PUT    /api/v1/user/workspaces/:wid              更新个人实例信息
DELETE /api/v1/user/workspaces/:wid              删除个人实例
POST   /api/v1/user/workspaces/use-template/:tid        进入模板直用（查找或创建，返回 workspace_id。每个用户独立 Agent，绝对不共享，见 00 §1.2 约束 #5）
```

### 4.4 个人实例 Skill 管理

```
GET    /api/v1/user/workspaces/:wid/skills              已安装列表（含版本对比信息）
GET    /api/v1/user/workspaces/:wid/skills/market        Skill 市场（权限过滤 + 已装标记 + 升级提示）
POST   /api/v1/user/workspaces/:wid/skills/install       安装全局 Skill
POST   /api/v1/user/workspaces/:wid/skills/upgrade/:bid  升级 Skill 到最新版本
GET    /api/v1/user/workspaces/:wid/skills/:bid/changelog 查看待升级版本的 changelog 列表
DELETE /api/v1/user/workspaces/:wid/skills/:bid          卸载
```

### 4.5 个人实例 MCP 管理

```
GET    /api/v1/user/workspaces/:wid/mcps             已安装列表
POST   /api/v1/user/workspaces/:wid/mcps/install     安装全局 MCP
DELETE /api/v1/user/workspaces/:wid/mcps/:bid        卸载
```

### 4.6 用户资产（跨实例复用）

```
GET    /api/v1/user/skills                       我的 Skill 列表
POST   /api/v1/user/skills                       创建用户 Skill（首个版本）
PUT    /api/v1/user/skills/:id                   更新基本信息
POST   /api/v1/user/skills/:id/versions          发布新版本（上传包 + changelog）
GET    /api/v1/user/skills/:id/versions          版本历史
DELETE /api/v1/user/skills/:id                   删除（级联删除实例绑定）

GET    /api/v1/user/mcps                         我的 MCP 列表
POST   /api/v1/user/mcps                         创建用户 MCP
PUT    /api/v1/user/mcps/:id                     更新
DELETE /api/v1/user/mcps/:id                     删除（级联删除实例绑定）
```

### 4.7 记忆文件（仅个人实例）

```
GET    /api/v1/user/workspaces/:wid/memory/:name     读取
PUT    /api/v1/user/workspaces/:wid/memory/:name     编辑
```

### 4.8 定时任务

```
GET    /api/v1/user/workspaces/:wid/crons            任务列表
POST   /api/v1/user/workspaces/:wid/crons            创建任务
PUT    /api/v1/user/crons/:id                        更新
DELETE /api/v1/user/crons/:id                        删除
POST   /api/v1/user/crons/:id/pause                  暂停
POST   /api/v1/user/crons/:id/resume                 恢复
```

### 4.9 文件工作区

```
GET    /api/v1/user/workspaces/:wid/files            文件列表
POST   /api/v1/user/workspaces/:wid/files/upload     上传文件
GET    /api/v1/user/workspaces/:wid/files/:path      下载文件
DELETE /api/v1/user/workspaces/:wid/files/:path      删除文件
```

### 4.10 聊天时切换 LLM 模型

```
GET    /api/v1/user/workspaces/:wid/models           该 Workspace 可用的模型列表
PUT    /api/v1/user/workspaces/:wid/models/active     切换当前使用的模型
```

说明：
- 所有已配置的活跃模型对所有用户可用，不做模板级或实例级限制
- `GET` 返回全部活跃 `model_entry`（`is_restricted=TRUE` 的除外）
- `PUT` 切换模型时执行两步操作：
  1. 更新 `business_workspace.default_model_id` 列（立即持久化，模板直用和个人实例均适用）
  2. 调用 CoPaw `PUT /api/models/active`（带 `X-Agent-Id: {copaw_agent_id}` header），更新 Agent 的 `active_model`
- 用户切换模型后，下次对话自动使用上次选择的模型，无需重新选择
- CoPaw 的 `AgentRequest` 不支持 per-request 模型选择，对话时直接使用 Agent 当前的 `active_model`

### 4.11 分享与审核

```
POST   /api/v1/user/workspaces/:wid/share            提交分享到广场（含建议可见范围）
GET    /api/v1/user/reviews                          我的审核列表
GET    /api/v1/user/reviews/:id                      审核详情/进度
```

### 4.12 IM 频道绑定（仅个人实例）

```
GET    /api/v1/user/workspaces/:wid/channels         已绑定渠道
PUT    /api/v1/user/workspaces/:wid/channels         更新渠道绑定
```

### 4.13 通知

```
GET    /api/v1/user/notifications                    通知列表（支持分页 + is_read 筛选）
PUT    /api/v1/user/notifications/:id/read           标记单条已读
PUT    /api/v1/user/notifications/read-all           全部标记已读
GET    /api/v1/user/notifications/unread-count       未读数量（轮询用，建议前端 30s 间隔）
```

**`GET /user/notifications` 响应**：

```json
{
  "items": [
    {
      "id": 1,
      "type": "skill_update_available",
      "title": "Skill \"Excel处理器\" 有新版本 v5",
      "content": "新增批量处理模式",
      "ref_type": "skill",
      "ref_id": 123,
      "is_read": false,
      "created_at": "..."
    }
  ],
  "total": 15,
  "page": 1,
  "page_size": 20
}
```

> 通知推送机制：MVP 阶段采用前端轮询 `GET /user/notifications/unread-count`（30s 间隔），后续可升级为 WebSocket。

### 4.14 模板评分与评论

```
POST   /api/v1/user/plaza/templates/:tid/rating      提交评分（1-5 星 + 评论）
GET    /api/v1/user/plaza/templates/:tid/ratings      评分列表（分页）
PUT    /api/v1/user/plaza/templates/:tid/rating       修改我的评分
DELETE /api/v1/user/plaza/templates/:tid/rating       删除我的评分
```

**`POST /user/plaza/templates/:tid/rating` 请求体**：

```json
{
  "score": 5,
  "comment": "非常好用（可选）"
}
```

---

## 五、Internal API

```
# 定时任务触发
POST   /api/v1/internal/cron/trigger                  调度触发

# Webhook 事件分发
POST   /api/v1/internal/webhooks                     Webhook 分发

# 注意：无 IM 回调端点。IM 消息收发完全由 CoPaw ChannelManager 处理，
# 平台不做 IM 中间层。
```

---

## 六、通用约定

### 6.1 响应格式

```json
{
  "code": 0,
  "message": "success",
  "data": { ... }
}
```

错误时：
```json
{
  "code": 40301,
  "message": "没有访问该模板的权限",
  "data": null
}
```

### 6.2 分页

```
GET /api/v1/admin/templates?page=1&page_size=20&sort=created_at&order=desc
```

响应：
```json
{
  "code": 0,
  "data": {
    "items": [...],
    "total": 100,
    "page": 1,
    "page_size": 20
  }
}
```

### 6.3 认证

- Web/API：`Authorization: Bearer <jwt_token>`
- Internal：`Authorization: Bearer <service_secret>`
- Open API：`X-API-Key: <key>` + `X-Signature: <hmac>`

### 6.4 权限检查标注

每个 API 端点的权限检查要求：

| API 端点 | 角色 | 权限检查 | 能力检查 |
|---------|------|---------|---------|
| **Admin API 全部** | admin | — | — |
| `GET /user/plaza/templates` | user | 返回结果已按 permission 过滤 | — |
| `POST /user/workspaces/collect/:tid` | user | `check_permission('template', tid)` | `create_personal_instance` + `max_count` |
| `POST /user/workspaces` | user | — | `create_personal_instance` + `max_count` |
| `POST /user/workspaces/use-template/:tid` | user | `check_permission('template', tid)` | — |
| `POST /user/workspaces/:wid/skills/install` | user | `check_permission('skill', skill_id)` | `install_global_skill` |
| `POST /user/skills` | user | — | `create_user_skill` |
| `POST /user/mcps` | user | — | `create_user_mcp` |
| `POST /user/workspaces/:wid/share` | user | — | `submit_for_review` |
| `PUT /user/workspaces/:wid/models/active` | user | 校验 model_id 为活跃模型，持久化到 `business_workspace.default_model_id` + 同步 CoPaw Agent 的 `active_model` | — |
| `PUT /user/workspaces/:wid/memory/:name` | user | 仅个人实例可编辑 | — |
| `PUT /user/workspaces/:wid/channels` | user | 仅个人实例可编辑 | — |
| `POST /user/chat` | user | 校验 workspace_id 归属 + session_id 归属 | — |
| `POST /user/plaza/templates/:tid/rating` | user | `check_permission('template', tid)` | — |
| **所有 /user/ 端点** | user | 强制校验 `workspace.user_id == principal.user_id` | — |

### 6.5 错误响应格式

错误码定义见 `01-数据模型.md` 第十九节。API 错误响应示例：

```json
// 权限不足
{ "code": 40301, "message": "没有访问该模板的权限", "data": null }

// 资源不存在
{ "code": 40402, "message": "Workspace 不存在", "data": null }

// CoPaw 同步失败
{ "code": 50202, "message": "Skill 同步失败: upload timeout", "data": { "partial_success": ["skill_a"], "failed": ["skill_b"] } }

// 业务冲突
{ "code": 40902, "message": "该 Skill 已安装", "data": { "installed_version": 3 } }
```

### 6.6 MCP 为何不支持版本管理

与 Skill 不同，MCP 不设计版本管理机制，原因：

| 维度 | Skill | MCP |
|------|-------|-----|
| 本质 | 可执行代码包（Python 模块） | 外部服务连接配置 |
| 版本含义 | 代码逻辑变更，需要灰度/回滚 | 连接参数变更（URL、Key），无代码概念 |
| 升级方式 | 下载新包 → 替换旧包 | 直接修改配置 → 热重载 |
| 回滚需求 | 高（代码 bug 需要回退） | 低（改回旧参数即可） |
| 安全审计 | 需扫描代码安全性 | 仅校验连接参数格式 |

因此 MCP 仅记录 `source_mcp_id` 用于审计追踪，不支持版本对比和升级提示。

