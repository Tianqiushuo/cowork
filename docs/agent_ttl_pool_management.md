# Agent TTL 与 Worker Pool 管理

## Context

当前 CoPaw Worker 池存在两个问题：
1. 每个 worker 的 config.json 积累了大量历史 agent（426 个），不管有没有人用都占位置
2. Dashboard 统计显示了所有这些残留 agent，导致数据不可读
3. 没有自动释放机制——agent 创建后永远不会被清理

需要引入 Agent TTL 机制：空闲 agent 超时自动从 CoPaw worker 移除，释放 slot 给新 agent。

## 设计原则

- **Pool = 空 Worker 池**：`COPAW_POOL_SIZE=3` 表示始终维持 3 个 **0-agent 的空 Worker** 待命
- **Agent TTL 绑定 Sandbox TTL 销毁事件**：不新增参数，当 sandbox 容器因 TTL 过期被销毁时，**同步触发 agent 从 worker 移除**（MultiAgentManager + config.json），并通知后端清理 Redis
- **热恢复**：用户发消息给已移除的 agent 时，自动重新创建到有空位的 worker 上
- **stale 映射容错**：`route()` 检测到 agent 不在 worker 上时，自动清除 Redis 映射并重新分配

## Agent TTL 机制

### 核心思路

**不设置独立的 agent TTL 循环**。已有的 `_sandbox_ttl_monitor()` 已经能检测空闲超时并销毁 sandbox 容器。在销毁容器之后，顺便把 agent 本身也从 worker 上移除，并通知后端清理 Redis。

### 触发时机

```
_sandbox_ttl_monitor() 检测到 idle >= TTL
  → _destroy_sandbox()                    # 销毁 Docker 容器
  → _cleanup_agent_on_ttl_expire()        # 从 worker 移除 agent + 通知后端
     → DELETE /agents/{agent_id}          # 从 CoPaw config.json 移除
     → POST /api/v1/internal/copaw-agent-ttl-cleanup/{agent_id}  # 通知后端清理 Redis
        → _deallocate_agent()             # Redis agent_map 移除 + agent_count -1
           → _check_and_shrink()          # 空 Pool 过多时缩容
```

### 实现方案（CoPaw 侧）

**文件**：`CoPaw/src/copaw/app/runner/runner.py`

`_sandbox_ttl_monitor` 在 `_destroy_sandbox()` 之后，新增 `_cleanup_agent_on_ttl_expire()`：
- 由于 `_sandbox_ttl_monitor` 在 `threading.Thread` 中运行（同步线程），不能 `await`
- Step 1：向本地 CoPaw HTTP 服务发 `DELETE /agents/{agent_id}`（用 `urllib.request`）
  - 触发 `manager.stop_agent()` + `del config.agents.profiles[agent_id]` + `save_config()`
- Step 2：向后端发 `POST /api/v1/internal/copaw-agent-ttl-cleanup/{agent_id}`
  - 触发后端 `_deallocate_agent()` 清理 Redis agent_map + agent_count
- `agent_id == "default"` 时跳过

**实现方案（后端侧）**

**文件**：`backend/app/api/v1/internal.py`

新增 `/copaw-agent-ttl-cleanup/{agent_id}` 内部端点：
- 调用 `_deallocate_agent()` 原子清理 Redis 状态
- 不需要认证（仅监听 127.0.0.1）

### stale 映射容错（route）

**文件**：`backend/app/services/agent_router.py`

`route()` 在 Redis 命中后，新增验证：
- 调用 `_agent_exists_on_worker()` 检查 agent 是否真的存在于 worker
- 不存在 → 清除 Redis agent_map 映射 → 走 Lua 重新分配 → `register_agent_on_worker()` 创建新 agent
- 这处理了 TTL 清理通知失败、重启后残留映射等所有 stale 场景

## Pool 架构

### Pool 的含义

`COPAW_POOL_SIZE` 不是"常驻 Worker 数量"，而是**空 Worker 的保底数量**。

- Pool = 一组 agent_count = 0 的空 Worker
- 当新 agent 分配到某个 Pool Worker 后，该 Worker **脱离 Pool**，变成普通 Worker
- 系统检测到 Pool 数量不足时，异步创建新的空 Worker 补齐

### Worker 分类

| 类型 | 说明 | 是否可缩容 |
|------|------|-----------|
| Pool Worker | agent_count = 0 的空 Worker，属于 Pool | 是，当空 Pool 数 > pool_size 时可缩容 |
| 普通 Worker | agent_count > 0，有 agent 在运行 | 是，当所有 agent TTL 过期（变回 0 agent）且空 Pool 充足时可缩容 |

### 扩容流程（举例说明）

```
初始状态：COPAW_POOL_SIZE=3, COPAW_MAX_AGENTS_PER_WORKER=2
Pool = [A(0/2), B(0/2), C(0/2)]  空 Pool 数 = 3

--- Agent 1 到来 ---
1. 从 Pool 中选 A，分配到 A → A 变成 1/2
2. A 脱离 Pool（不再是 0-agent）
3. Pool = [B(0/2), C(0/2)]  空 Pool 数 = 2 < 3
4. 异步创建新 Worker D → D 就绪后加入 Pool
5. Pool = [B(0/2), C(0/2), D(0/2)]  空 Pool 数 = 3

--- Agent 2 到来 ---
1. 分配到 A（已有 1 个 agent，还有空位）→ A 变成 2/2
2. A 本来就脱离了 Pool，无影响
3. Pool 不变，空 Pool 数 = 3

--- Agent 3 到来 ---
1. 从 Pool 中选 B，分配到 B → B 变成 1/2
2. B 脱离 Pool
3. Pool = [C(0/2), D(0/2)]  空 Pool 数 = 2 < 3
4. 异步创建新 Worker E → E 就绪后加入 Pool
5. Pool = [C(0/2), D(0/2), E(0/2)]  空 Pool 数 = 3

--- Agent 5 到来（所有普通 Worker 都满了）---
1. A(2/2), B(2/2) 都满了
2. 从 Pool 中选 C，分配到 C → C 变成 1/2
3. C 脱离 Pool
4. 异步创建新 Worker F 补齐 Pool
```

### 缩容规则（事件驱动，非定时）

**不在 `_idle_shrink_loop` 中做定时缩容**，改为在 agent_count 变化时**即时判断**：

```
事件 1：agent TTL 过期 → _cleanup_agent_on_ttl_expire() → agent_count -1
  → 如果 agent_count 变为 0（worker 重新加入 Pool）：
     → 统计空 Pool 数 > pool_size？
        是 → 立即缩容：_destroy_worker(url)（就是当前这个刚变空的）
        否 → 保留在 Pool 中

事件 2：agent 分配到 worker → agent_count +1
  → 如果该 worker 之前是 Pool 的最后一个空 worker：
     → 统计空 Pool 数 < pool_size？
        是 → 异步 _expand_one() 补齐
        否 → 不扩容
```

**关键**：不再区分"Pool Worker 永不缩容"和"动态 Worker 可缩容"。所有 Worker 一视同仁——空 Pool 多了就缩，少了就扩。

## 实施方案

### Step 1：Agent 活动记录（Redis）

**文件**：`backend/app/services/agent_router.py`

新增 Redis Hash：`copaw:pool:agent_activity`（agent_id → 最后活动时间戳）

- 新增 `_record_agent_activity(agent_id)` 方法
- 在 `route()` 成功返回前调用
- 在 `_deallocate_agent()` 时清除记录

### Step 2：修复 `WorkerState.last_activity` 更新

**文件**：`backend/app/services/agent_router.py`

`WorkerState.last_activity` 已有字段但从未写入。在以下位置添加更新：
- `route()` 成功返回前：`worker.last_activity = time.time()`
- `register_agent_on_worker()` 成功后

### Step 3：重写 `_ensure_pool_size` 逻辑

**文件**：`backend/app/services/agent_router.py`

当前逻辑只检查 `healthy_workers < pool_size`。改为统计**空 Pool 数量**：

```python
async def _ensure_pool_size(self):
    """确保空 Pool Worker 数量 >= pool_size，不足则异步创建。"""
    acquired = await self.redis.set(...)  # 现有锁逻辑
    if not acquired:
        return

    try:
        worker_data = await self.redis.hgetall("copaw:pool:workers")

        # 统计空 Pool 数量（agent_count = 0 的 healthy worker）
        empty_workers = []
        for url, info in worker_data.items():
            if info["status"] == "healthy" and info["agent_count"] == 0:
                empty_workers.append(url)

        deficit = self.pool_size - len(empty_workers)
        if deficit > 0:
            logger.info(f"Pool deficit: {deficit}, creating {deficit} empty worker(s)")
            for _ in range(deficit):
                asyncio.create_task(self._expand_one())  # 异步创建，不阻塞
    finally:
        await self.redis.eval(RELEASE_LOCK_SCRIPT, ...)
```

### Step 4：事件驱动的缩容检查 `_check_and_shrink`

**文件**：`backend/app/services/agent_router.py`

新增 `_check_and_shrink(trigger_url)`：

```python
async def _check_and_shrink(self, trigger_url: str):
    """在 agent_count 变化后即时判断是否需要缩容。

    仅当 agent_count 归零、worker 重新变回空 Pool 时触发：
    如果空 Pool 数 > pool_size，立即销毁当前刚变空的 worker。
    """
    # 检查触发 worker 是否变空
    info_raw = await self.redis.hget("copaw:pool:workers", trigger_url)
    if not info_raw:
        return
    info = json.loads(info_raw)
    if info["agent_count"] > 0 or info["status"] != "healthy":
        return  # 不是空 pool，不缩容

    # 统计空 Pool 数
    worker_data = await self.redis.hgetall("copaw:pool:workers")
    empty_count = count(info["agent_count"] == 0 and healthy)

    if empty_count <= self.pool_size:
        return  # 空池刚好或不足，不缩容

    # 有空余，销毁当前刚变空的 worker
    await self._destroy_worker(trigger_url)
```

**触发点**：
- `_deallocate_agent()` 释放 agent 后 → 调用 `_check_and_shrink(old_url)`

**不再需要 `_idle_shrink_loop`**——缩容改为事件驱动。

### Step 5：CoPaw 侧 TTL 清理 + 后端通知

**文件**：`CoPaw/src/copaw/app/runner/runner.py`

`_cleanup_agent_on_ttl_expire()`：
1. `DELETE /agents/{agent_id}` → 从 CoPaw config.json 移除
2. `POST /api/v1/internal/copaw-agent-ttl-cleanup/{agent_id}` → 通知后端清理 Redis

**文件**：`backend/app/api/v1/internal.py`

新增 `/copaw-agent-ttl-cleanup/{agent_id}` 端点：
- 调用 `_deallocate_agent()` 清理 Redis agent_map + agent_count

### Step 6：route() stale 映射容错

**文件**：`backend/app/services/agent_router.py`

`route()` Redis 命中后：
1. 调用 `_agent_exists_on_worker()` 验证 agent 是否存在于 worker
2. 不存在 → 清除 Redis agent_map → 走 Lua 重新分配 → `register_agent_on_worker()` 创建
3. 存在 → 正常返回

### Step 7：Dashboard 统计改为显示活跃 agent

**文件**：`backend/app/api/v1/admin/dashboard.py`

将 CoPaw pool agent 统计改为只显示**最近 24h 内有活跃会话的 workspace**（通过 JOIN session 表，检查 `last_active_at`），而不是显示 config.json 里所有残留 agent。

## 修改文件清单

| 文件 | 改动 |
|------|------|
| `CoPaw/src/copaw/app/runner/runner.py` | `_sandbox_ttl_monitor` 新增 `_cleanup_agent_on_ttl_expire()`，sandbox 销毁后自动移除 agent 并通知后端；设置 `COPAW_PORT` 环境变量 |
| `backend/app/services/agent_router.py` | 活动记录、_ensure_pool_size 重写、_check_and_shrink 事件驱动缩容、last_activity 更新、_deallocate_agent 后触发缩容检查、route() stale 映射检测 + 重新分配、_agent_exists_on_worker 验证 |
| `backend/app/api/v1/internal.py` | 新增 `/copaw-agent-ttl-cleanup/{agent_id}` 内部端点 |
| `backend/app/api/v1/admin/dashboard.py` | agent 统计改为只显示活跃会话对应的 agent |

**不新增配置参数**——TTL 值复用 `COPAW_SANDBOX_TTL`（默认 3000s）。

## 热恢复流程（TTL 过期后用户发消息）

```
用户发消息 → backend route(agent_id)
  → Redis agent_map 查不到（已被 TTL 清理通知清除）
  → _assign_worker() 找有空位的 worker
  → register_agent_on_worker() 创建新 agent
  → 写入 Redis agent_map + activity
  → 正常处理消息
```

如果 Redis 映射残留（通知失败）：
```
用户发消息 → backend route(agent_id)
  → Redis 命中 → worker = 8088
  → _agent_exists_on_worker() 返回 false
  → 清除 Redis agent_map
  → Lua 重新分配 → 选有空位的 worker
  → register_agent_on_worker() 创建新 agent
  → 正常处理消息
```

## 验证方式

### TTL 验证

1. 设置 `COPAW_SANDBOX_TTL=60`（1 分钟快速测试）
2. 发消息创建 agent，确认出现在 Dashboard
3. 等待 2 分钟不发消息
4. 验证 agent 从 CoPaw worker 的 config.json 移除，agent_count -1，sandbox 容器销毁
5. 再发消息给同一个 workspace
6. 验证 agent 自动重建，聊天正常
7. 恢复 `COPAW_SANDBOX_TTL=3000`

### Pool 扩容验证

1. 设置 `COPAW_POOL_SIZE=3`, `COPAW_MAX_AGENTS_PER_WORKER=2`
2. 确认初始有 3 个空 Pool Worker
3. 创建 Agent 1 → 分配到某个 Pool Worker，验证该 Worker 脱离 Pool，异步创建新空 Worker
4. 创建 Agent 2 → 分配到同一 Worker 的第二个 slot（如果选了同一个）
5. 创建 Agent 3 → 从剩余 Pool 中选一个，验证 Pool 补位
6. 持续创建直到所有 Pool 都满了，验证异步扩容
7. 等待 TTL 过期，验证 agent_count 归零后 Worker 重新加入 Pool
8. 验证空 Pool 过多时缩容发生
