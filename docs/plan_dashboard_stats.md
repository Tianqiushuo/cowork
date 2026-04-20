# Admin 管理后台仪表盘统计功能

## Context

当前 admin 仪表盘只有 4 个基础数字（用户数、模板数、工作区数、会话数），缺少 CoPaw worker 池、agent 分布、在线用户等核心运维信息。多 worker 池化架构改造后，所有状态不可视，出问题无法排查。

**目标**：扩展 dashboard，让管理员一眼看到系统全貌。

## 数据源分析

| 指标 | 来源 | 查询方式 |
|------|------|----------|
| 用户总数/列表 | `User` 表 | `SELECT * FROM user WHERE org_id=X` |
| 在线用户 | `Redis auth:principal:*` 缓存 + `User.last_login_at` | Redis keys + DB 查询 |
| CoPaw pool 状态 | 已有 `pool_status.py` 端点 | 复用 |
| 每个 worker 的 agent 列表 | CoPaw worker `GET /api/agents` | `CoPawApiClient._request` |
| Workspace → User 映射 | `BusinessWorkspace.user_id` | `GROUP BY user_id` |
| 会话统计（按渠道） | `Session.session_source_type` | `GROUP BY` 聚合 |

## 实施方案

### 后端：扩展 `GET /api/v1/admin/dashboard/overview`

**文件**: `backend/app/api/v1/admin/dashboard.py`

在现有 4 个统计字段基础上，新增：

```python
@router.get("/overview")
async def dashboard_overview(
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    request: Request,
):
    # 原有字段（不变）
    total_users = ...
    total_templates = ...
    total_workspaces = ...
    total_sessions = ...

    # === 新增 ===

    # 1. 活跃用户（24h 内登录）
    recent_users = await db.execute(
        select(User).where(
            User.org_id == org_id,
            User.status == 'active',
            User.last_login_at > datetime.utcnow() - timedelta(hours=24),
        )
    )
    recent_user_list = [{"id": u.id, "name": u.name} for u in recent_users.scalars().all()]

    # 2. CoPaw pool 状态（从 agent_router 获取）
    agent_router = request.app.state.agent_router
    redis = agent_router.redis
    worker_data = await redis.hgetall("copaw:pool:workers")
    workers = []
    for wurl, info_json in worker_data.items():
        info = json.loads(info_json)
        workers.append({
            "url": wurl,
            "status": info["status"],
            "agent_count": info["agent_count"],
            "max_agents": info["max_agents"],
            "index": info["index"],
        })

    # 3. 每个 worker 的 agent 详情（从 CoPaw 获取，仅 healthy worker）
    agent_details = {}  # worker_url -> [{id, name}, ...]
    for w in workers:
        if w["status"] == "healthy":
            worker = agent_router.workers.get(w["url"])
            if worker:
                try:
                    resp = await worker.client._request("GET", "/api/agents")
                    agent_details[w["url"]] = [
                        {"id": a["id"], "name": a.get("name", "")}
                        for a in resp.get("agents", [])
                    ]
                except Exception:
                    agent_details[w["url"]] = []

    # 4. 用户 → workspace 分布
    ws_result = await db.execute(
        select(BusinessWorkspace.user_id, func.count())
        .where(BusinessWorkspace.org_id == org_id, BusinessWorkspace.status == 'active')
        .group_by(BusinessWorkspace.user_id)
    )
    user_workspace_map = {uid: cnt for uid, cnt in ws_result.all()}

    # 5. 按渠道统计会话
    session_result = await db.execute(
        select(Session.session_source_type, func.count())
        .join(BusinessWorkspace, Session.workspace_id == BusinessWorkspace.id)
        .where(BusinessWorkspace.org_id == org_id)
        .group_by(Session.session_source_type)
    )
    session_by_channel = {k: v for k, v in session_result.all()}

    return {
        "total_users": total_users,
        "total_templates": total_templates,
        "total_workspaces": total_workspaces,
        "total_sessions": total_sessions,
        # 新增
        "recent_users": recent_user_list,              # [{id, name}, ...]
        "recent_user_count": len(recent_user_list),     # 24h 内活跃用户数
        "pool_size": agent_router.pool_size,
        "workers": workers,                             # [{url, status, agent_count, ...}, ...]
        "worker_agent_details": agent_details,          # {url: [{id, name}, ...]}
        "user_workspace_count": user_workspace_map,     # {user_id: workspace_count}
        "session_by_channel": session_by_channel,       # {web: 10, wecom: 5, ...}
    }
```

### 前端：改造 Dashboard 页面

**文件**: `frontend/src/pages/admin/Dashboard/index.tsx`

将现有 4 个统计卡片扩展为多个区块：

```
┌─────────────────────────────────────────────────┐
│  系统概览（原有 4 个统计卡片，保留）              │
│  [用户数]  [模板数]  [工作区数]  [会话数]         │
├─────────────────────────────────────────────────┤
│  活跃用户（24h 内登录）                           │
│  数量: X  |  用户列表: [张三, 李四, 王五...]      │
├─────────────────────────────────────────────────┤
│  CoPaw Worker 池状态                             │
│  池大小: 5 | 健康: 5 | 总 Agent 数: X            │
│  ┌──────────┬──────────┬──────────┬──────────┐   │
│  │ 8088     │ 8089     │ 8090     │ 8091     │   │
│  │ healthy  │ healthy  │ healthy  │ healthy  │   │
│  │ 2 agents │ 1 agent  │ 1 agent  │ 1 agent  │   │
│  │ [a, b]   │ [c]      │ [d]      │ [e]      │   │
│  └──────────┴──────────┴──────────┴──────────┘   │
├─────────────────────────────────────────────────┤
│  会话渠道分布                                     │
│  Web: X  | 企微: X  | 飞书: X  | ...             │
├─────────────────────────────────────────────────┤
│  用户工作区分布                                   │
│  张三: 3 个工作区 | 李四: 1 个工作区 | ...        │
└─────────────────────────────────────────────────┘
```

使用 Ant Design 组件：`Card`, `Statistic`, `Tag`, `List`, `Row/Col`，保持与现有 admin 页面风格一致。

### 前端 API 类型更新

**文件**: `frontend/src/api/modules/admin/dashboard.ts`

扩展 `DashboardOverview` 接口，添加新字段。

## 文件变更清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `backend/app/api/v1/admin/dashboard.py` | 修改 | 扩展 overview 端点 |
| `frontend/src/pages/admin/Dashboard/index.tsx` | 修改 | 扩展 Dashboard 页面 |
| `frontend/src/api/modules/admin/dashboard.ts` | 修改 | 扩展 API 类型定义 |

## 验证

1. 以 admin 登录，访问 `/admin/dashboard`
2. 确认所有统计数据正常展示
3. 确认 worker 状态与实际一致（`curl http://127.0.0.1:8001/api/v1/admin/copaw-pool-status` 对比）
4. 确认 agent 列表与 CoPaw worker 实际一致
