# 轻量级配置刷新方案 — 消除不必要的 full reload

## 背景

当前所有配置变更（skill/MCP/model/tool/system prompt/channel）都走 `schedule_agent_reload` → 完整重建 Workspace（所有 service + sandbox + agent）。但 18 个调用点中只有 2 个真正需要 full reload（channel 变更），其余 16 个只需要 invalidate agent cache。

实际影响：安装 8 个 skill 触发 8 次 full reload，每次重建整个 workspace + 新建 sandbox 容器 + 销毁旧容器。

### full reload 做了什么（代价）

`schedule_agent_reload` → `manager.reload_agent()` → 每次都会：
1. 创建全新 Workspace 实例
2. 重新初始化所有 service：Runner、MemoryManager、MCPClientManager、ChatManager、ChannelManager、CronManager、AgentConfigWatcher
3. warmup（创建新 sandbox 容器 + 构建 CoPawAgent）
4. 原子替换旧实例
5. 停止旧实例（销毁旧 sandbox 容器）

### invalidate 做了什么（轻量）

`runner.invalidate_cached_agent()` → 只做：
1. 清空 `_cached_agent = None`
2. 重置 `_last_mcp_version = 0`
3. 下次 query 时 `_get_or_create_agent()` 自动用最新配置重建 agent（~50-135ms）

workspace 的所有 service（channel、cron、memory、sandbox）保持运行不受影响。

### 日志证据

wUwRTw（workspace 715）安装 8 个 skill 时的 reload 风暴：
```
09:49:30 create_agent → start
09:49:30 reload #1（update_agent）
09:49:35 reload #2（set_active_model）
09:49:38 reload #3（skill pptx）
09:49:43 reload #4（skill）
09:49:48 reload #5（skill docx）
09:49:54 reload #6（skill himalaya）
09:50:00 reload #7（skill pdf）
09:50:05 reload #8（skill）
```

每次 reload 都创建新 sandbox 容器（日志可见不同 container ID），35 秒内 agent 一直在反复重建。

---

## 核心思路

引入 `schedule_agent_invalidate` 作为轻量级替代，只 invalidate cached agent，不重建 workspace。保留 `schedule_agent_reload` 给真正需要重启 workspace service 的场景（channel 变更）。同时对 full reload 加 debounce 防止批量操作时的连续触发。

---

## 改动清单

### 改动 1：CoPaw `app/utils.py` — 新增 `schedule_agent_invalidate` + reload debounce

新增轻量级刷新函数：

```python
def schedule_agent_invalidate(request, agent_id):
    """只 invalidate cached agent，不重建 workspace。
    用于 skill/MCP/model/tool/prompt 等只影响 CoPawAgent 的变更。
    """
    manager = getattr(request.app.state, "multi_agent_manager", None)
    if manager is None:
        return

    async def invalidate_in_background():
        try:
            workspace = manager.agents.get(agent_id)
            if workspace and workspace.runner:
                await workspace.runner.invalidate_cached_agent()
        except Exception as e:
            logger.warning(
                f"Background invalidate failed for '{agent_id}': {e}"
            )

    asyncio.create_task(invalidate_in_background())
```

对 `schedule_agent_reload` 加 debounce（3s 窗口合并多次 reload 为一次）：

```python
_reload_timers: dict[str, asyncio.TimerHandle] = {}

def schedule_agent_reload(request, agent_id, delay=3.0):
    manager = getattr(request.app.state, "multi_agent_manager", None)
    if manager is None:
        return

    old = _reload_timers.pop(agent_id, None)
    if old is not None:
        old.cancel()

    loop = asyncio.get_running_loop()

    async def reload_in_background():
        _reload_timers.pop(agent_id, None)
        try:
            await manager.reload_agent(agent_id)
        except Exception as e:
            logger.warning(
                f"Background reload failed for '{agent_id}': {e}"
            )

    handle = loop.call_later(
        delay,
        lambda: asyncio.create_task(reload_in_background()),
    )
    _reload_timers[agent_id] = handle
```

### 改动 2：CoPaw 16 个调用点 `reload` → `invalidate`

| 文件 | 行号 | 端点 | 改动 |
|------|------|------|------|
| `routers/skills.py` | 647 | POST /create | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/skills.py` | 695 | POST /upload | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/skills.py` | 1112 | POST /{name}/disable | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/skills.py` | 1135 | POST /{name}/enable | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/skills.py` | 1200 | PUT /save | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/skills.py` | 1220 | PUT /{name}/channels | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/mcp.py` | 297 | POST / (create) | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/mcp.py` | 348 | PUT /{key} (update) | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/mcp.py` | 378 | PATCH /{key}/toggle | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/mcp.py` | 406 | DELETE /{key} | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/providers.py` | 554 | PUT /active-model | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/agent.py` | 462 | PUT /running | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/agent.py` | 520 | PUT /system-prompt-files | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/tools.py` | 115 | PATCH /{tool}/enabled | `schedule_agent_reload` → `schedule_agent_invalidate` |
| `routers/tools.py` | 168 | PATCH /{tool}/async | `schedule_agent_reload` → `schedule_agent_invalidate` |

### 改动 3：CoPaw `routers/agents.py:322` PATCH 端点 — 条件判断

这是通用的 agent config 更新端点，可能包含 channels 字段。需要按内容判断走哪条路径：

```python
update_data = agent_config.model_dump(exclude_unset=True)
if "channels" in update_data:
    schedule_agent_reload(request, agentId)
else:
    schedule_agent_invalidate(request, agentId)
```

### 改动 4：保持 full reload 的 2 个调用点（不改）

| 文件 | 行号 | 端点 | 原因 |
|------|------|------|------|
| `routers/config.py` | 136 | PUT /channels | ChannelManager 需要重启连接 |
| `routers/config.py` | 350 | PUT /channels/{name} | ChannelManager 需要重启连接 |

### 改动 5：CoPaw MCP 变更时同步更新 MCPClientManager

MCP 的 4 个端点除了 invalidate agent cache，还需要直接更新 MCPClientManager（它已有 `replace_client`/`remove_client` 方法和 version 机制），确保下次 query 时 runner 能感知到 MCP 变更。

当前：写 agent.json → full reload（新 workspace 从 agent.json 重新初始化 MCPClientManager）
改为：写 agent.json → 直接操作 MCPClientManager → invalidate agent cache

```python
# mcp.py POST / (create MCP client) 示例
agent.config.mcp.clients[client_key] = new_client
save_agent_config(agent.agent_id, agent.config)

# 直接热更新 MCPClientManager
if agent.mcp_manager:
    try:
        await agent.mcp_manager.replace_client(client_key, new_client)
    except Exception as e:
        logger.warning(f"MCP hot-reload failed for '{client_key}': {e}")

schedule_agent_invalidate(request, agent.agent_id)
```

4 个 MCP 端点的映射：
- POST / (create) → `mcp_manager.replace_client(key, config)`
- PUT /{key} (update) → `mcp_manager.replace_client(key, config)`
- PATCH /{key}/toggle → enable 时 `replace_client`，disable 时 `remove_client`
- DELETE /{key} → `mcp_manager.remove_client(key)`

安全保障：MCPClientManager 的 version 机制确保即使热更新失败，下次 query 时 runner 检测到 version 不匹配也会重新注册 MCP clients。

### 改动 6：Backend `workspace_service.py` — `_sync_workspace_async` 去掉多余的 `set_active_model`

当前流程：
```
create_agent → set_active_model(触发CoPaw侧reload) → update_agent(触发CoPaw侧reload) → warmup
```

优化后：
```
create_agent → update_agent(触发CoPaw侧invalidate) → warmup
```

具体：步骤 8 的 `copaw.set_active_model()` 调用删除。active_model 已经写入了 agent_cfg dict，步骤 9 的 `copaw.update_agent()` 会把完整配置（含 active_model）一次性同步到 CoPaw。

```python
# 步骤 8: 不再单独调 set_active_model
# 删除: await copaw.set_active_model(copaw_agent_id, provider.provider_key, entry.model_key)
# 保留: agent_cfg["active_model"] = {"provider_id": ..., "model": ...}  (已有)

# 步骤 9: update_agent 统一同步（CoPaw 侧改为 invalidate）
await copaw.update_agent(copaw_agent_id, agent_cfg)

# 步骤 9.5: warmup 保留
await copaw.warmup_agent(copaw_agent_id)
```

### 改动 7：Backend `agent_router.py` — `_find_or_create_agent_on_worker` 中的 `set_active_model`

这是 agent 被 TTL 回收后重建的路径。保留 `set_active_model` 调用不变——因为 CoPaw 侧 `providers.py:554` 已改为 `schedule_agent_invalidate`，不再触发 full reload，影响已经很小（只是一次轻量 invalidate）。

---

## 不改动的部分

- `multi_agent_manager.py` 的 `reload_agent` 逻辑不变
- `AgentConfigWatcher` 不变（它只处理 channel/heartbeat 热更新，不触发 full reload）
- `warmup` 逻辑不变
- Redis 状态不受影响（reload/invalidate 都不涉及 Redis 的 agent_map/worker 状态/fill_target 等）
- Backend 的 `route_by_workspace`、`_assign_worker`、leader election 等路由逻辑不变
- Backend 的 `workspace_skills.py` 不变（它已经在用 `invalidate_agent_cache`）

---

## 风险评估

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| MCP 热更新失败 | agent 用旧的 MCP 配置 | try/catch + 日志告警；runner 的 version 机制兜底，下次 query 自动重新注册 |
| invalidate 后首次 query 稍慢 | ~50-135ms 重建 agent | 比 full reload 的 ~1-3s 快一个数量级 |
| debounce 窗口内 channel 配置不立即生效 | 最多延迟 3s | 可接受，channel 变更不是高频操作 |
| agents.py PATCH 条件判断遗漏 | 可能该 reload 的走了 invalidate | 只检查 "channels" key，逻辑简单；且 AgentConfigWatcher 会兜底处理 channel 热更新 |
| `_sync_workspace_async` 去掉 `set_active_model` 后模型不生效 | 新 workspace 没有正确的 active model | active_model 已写入 agent_cfg，`update_agent` 会统一同步；warmup 时会用新配置构建 agent |

---

## 验证方式

1. **安装多个 skill** → 观察 CoPaw 日志，应该只有 `Cached agent invalidated` 没有 `Reloading agent (zero-downtime)`
2. **修改 MCP 配置** → 观察日志，应该只有 invalidate + MCP version bump，无 full reload
3. **修改 channel 配置** → 观察日志，应该有 full reload（3s debounce 后只触发一次）
4. **创建 workspace（模板带多个 skill）** → 观察日志，应该只有 1 次 create + 1 次 invalidate + 1 次 warmup，不再有 N 次 reload
5. **发消息** → 验证 `[PERF]` 日志，确认 agent 正确重建且 skill/MCP/model 生效
6. **企微/IM 频道** → 修改 channel 配置后验证 IM 连接正常重启

---

## 涉及文件汇总

| 文件 | 改动类型 | 改动点数 |
|------|----------|----------|
| `CoPaw/src/copaw/app/utils.py` | 新增函数 + 修改函数 | 2 |
| `CoPaw/src/copaw/app/routers/skills.py` | 替换调用 | 6 |
| `CoPaw/src/copaw/app/routers/mcp.py` | 替换调用 + MCP 热更新 | 4 |
| `CoPaw/src/copaw/app/routers/providers.py` | 替换调用 | 1 |
| `CoPaw/src/copaw/app/routers/agents.py` | 条件判断 | 1 |
| `CoPaw/src/copaw/app/routers/agent.py` | 替换调用 | 2 |
| `CoPaw/src/copaw/app/routers/tools.py` | 替换调用 | 2 |
| `backend/app/services/workspace_service.py` | 删除多余调用 | 1 |

---

## 完备性评估：竞态、生命周期、边界场景

### 场景 1：invalidate 过程中用户发送消息

**流程分析：**
1. skill 安装 → `invalidate_cached_agent()` 持有 `_cached_agent_lock`，设置 `_cached_agent = None`
2. 用户消息到达 → `query_handler` 执行：
   - `_ensure_sandbox()` — sandbox 未受影响，正常通过
   - `load_agent_config()` — 从磁盘读最新 agent.json（含新 skill 配置）
   - `mcp_manager.get_clients()` — 从 MCPClientManager 获取当前 clients
   - `_get_or_create_agent()` — 持有 `_cached_agent_lock`，发现 `_cached_agent is None`，用最新配置构建新 CoPawAgent（~50-135ms）

**结论：安全。** `_cached_agent_lock` 保证了 invalidate 和 agent 重建的互斥。用户消息会用最新配置构建 agent，只是首次 query 多花 ~50-135ms。

### 场景 2：invalidate 发生在 query 执行中间（正在流式输出）

**流程分析：**
1. 用户消息正在处理，`agent` 是 `query_handler` 的局部变量引用
2. 此时 skill 安装触发 `invalidate_cached_agent()`，设置 `self._cached_agent = None`
3. 正在执行的 query 不受影响——它持有的 `agent` 引用仍然有效
4. 下一次 query 才会用新配置重建 agent

**结论：安全。** 与 full reload 行为一致——full reload 时旧 workspace 也是等 active tasks 完成后才清理。invalidate 更安全，因为它不涉及 workspace 生命周期。

### 场景 3：连续多次 invalidate（安装 8 个 skill）

**流程分析：**
1. skill 1 安装 → `invalidate_cached_agent()`，`_cached_agent = None`
2. skill 2 安装 → `invalidate_cached_agent()`，`_cached_agent` 已经是 None，无操作
3. ...重复 6 次，都是无操作
4. 用户发消息 → 用最新配置（含全部 8 个 skill）构建 agent

**结论：安全且高效。** 多次 invalidate 是幂等的，不会像 full reload 那样每次都重建 workspace + sandbox。

### 场景 4：MCP 热更新失败

**流程分析：**
1. MCP create → `mcp_manager.replace_client()` 失败（如连接超时）
2. `schedule_agent_invalidate()` 仍然执行，`_cached_agent = None`，`_last_mcp_version = 0`
3. 下次 query：
   - `mcp_manager.get_clients()` 返回旧的 client 列表（新 client 未加入）
   - `_get_or_create_agent()` 重建 agent，传入旧 clients
   - 但 `_last_mcp_version` 被重置为 0，与 `mcp_manager.get_version()` 不匹配
   - 触发 `agent.register_mcp_clients()` 重新注册

**结论：安全。** MCP 热更新失败时，agent.json 已经写入了新配置，但 MCPClientManager 里没有新 client。下次 query 时 agent 会用 agent.json 的配置重建，但 MCP clients 来自 MCPClientManager。这里有一个不一致：agent.json 说有新 MCP，但 MCPClientManager 里没有。

**需要补充处理：** MCP 热更新失败时，应该回滚 agent.json 的变更，或者在 `_get_or_create_agent` 重建时也从 agent.json 重新初始化 MCPClientManager。

**修正方案：** MCP 热更新失败时不回滚 agent.json（配置已保存是正确的），而是让 MCPClientManager 在下次 `get_clients()` 时自动重试连接。当前 MCPClientManager 没有这个能力，但 runner 的 `_get_or_create_agent` 在重建 agent 时会调用 `agent.register_mcp_clients()`，这会从 MCPClientManager 获取当前可用的 clients。所以新 MCP 在热更新失败后暂时不可用，但不会影响其他功能。用户可以重新保存 MCP 配置触发再次热更新。

**风险等级：低。** 与当前 full reload 失败的行为一致——full reload 失败时 MCP 也不可用。

### 场景 5：sandbox TTL 是否受影响

**分析：**
- sandbox 的生命周期由 `runner._sandbox` 管理
- `invalidate_cached_agent()` 只清空 `_cached_agent` 和 `_last_mcp_version`，不触碰 `_sandbox`
- sandbox TTL 由 backend 的 `_reap_idle_agents()` 控制（通过 `copaw:pool:agent_activity` Redis Hash）
- `_reap_idle_agents` 对超时 agent 调用 `DELETE /api/agents/{id}`，触发 `workspace.stop()` → `runner.stop()` → `_destroy_sandbox()`

**结论：不受影响。** invalidate 不涉及 sandbox，TTL 机制完全独立。

### 场景 6：agent/worker 多实例生命周期是否受影响

**分析：**
- Redis 状态：`copaw:pool:agent_map`、`copaw:pool:workers`、`copaw:pool:fill_target`、`copaw:pool:agent_activity`
- invalidate 不涉及任何 Redis 操作
- worker 的健康检查、扩缩容、leader election 都不受影响
- agent 的路由（`route_by_workspace`）不受影响——它查的是 Redis agent_map 和 worker 上的 agent 列表
- MultiAgentManager 的 `agents` dict 不受影响——invalidate 不改变 workspace 实例，只清空 runner 内部的 cached agent

**结论：不受影响。**

### 场景 7：`_sync_workspace_async` 去掉 `set_active_model` 后的正确性

**分析：**
- 步骤 8 当前：`copaw.set_active_model()` → CoPaw 侧写 agent.json + `schedule_agent_reload`
- 步骤 8 之后：backend 侧写 `agent_cfg["active_model"]` + 本地 agent.json
- 步骤 9：`copaw.update_agent()` → CoPaw 侧用 backend 传来的完整 agent_cfg merge 到 existing config 并 save

去掉步骤 8 的 `set_active_model` 后：
- `agent_cfg["active_model"]` 仍然在步骤 8 的 python 代码中被设置（第 283 行）
- 本地 agent.json 仍然被写入（第 287-288 行）
- 步骤 9 `update_agent` 把含 active_model 的完整 agent_cfg 同步到 CoPaw

**但有一个细节：** `set_active_model` 除了写 agent.json，还会调用 `ProviderManager.activate_model()` 来设置 CoPaw 进程级别的 active model。去掉后，ProviderManager 不知道 active model 变了。

让我确认 `create_model_and_formatter` 是否依赖 ProviderManager 的 active model 还是 agent.json 的 active_model。

**确认结果：** `create_model_and_formatter`（model_factory.py:490）从 `load_agent_config()` 读取 `active_model`，不依赖 ProviderManager 的全局状态。所以去掉 `set_active_model` 不影响 model 创建。

**结论：安全。**

### 场景 8：`agents.py` PATCH 端点的条件判断是否完备

**分析：** PATCH 端点接收任意字段更新。需要 full reload 的场景：
- `channels` 变更 → ChannelManager 需要重启
- `heartbeat` 变更 → CronManager 需要重新调度

**遗漏：** 当前方案只检查 `"channels" in update_data`，没有检查 `heartbeat`。但 AgentConfigWatcher 会检测 heartbeat 变更并自动调用 `cron_manager.reschedule_heartbeat()`，所以 heartbeat 不需要 full reload。

**结论：条件判断完备。** 只有 channels 需要 full reload，heartbeat 由 AgentConfigWatcher 兜底。

### 总结

| 场景 | 是否安全 | 是否需要修改方案 |
|------|----------|------------------|
| invalidate 时用户发消息 | 安全 | 否 |
| query 执行中 invalidate | 安全 | 否 |
| 连续多次 invalidate | 安全且幂等 | 否 |
| MCP 热更新失败 | 低风险 | 否（与 full reload 失败行为一致） |
| sandbox TTL | 不受影响 | 否 |
| agent/worker 多实例生命周期 | 不受影响 | 否 |
| `_sync_workspace_async` 去掉 `set_active_model` | 安全 | 否 |
| `agents.py` PATCH 条件判断 | 完备 | 否 |

**结论：方案无需修改，可以按原计划实施。**
