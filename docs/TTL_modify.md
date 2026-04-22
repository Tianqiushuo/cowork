# Agent + Sandbox 统一 TTL 生命周期改造方案

## 一、背景

### 当前现状

CoPaw 系统中 agent 和 sandbox 的生命周期完全绑定在 sandbox 的 TTL monitor daemon 线程上（`CoPaw/src/copaw/app/runner/runner.py:167 _sandbox_ttl_monitor`）：

```
sandbox 创建 → 启动 daemon 线程 _sandbox_ttl_monitor
  └→ 每 max(TTL/4, 15s) 检查一次
     ├─ _sandbox_in_use → 续期 _sandbox_last_activity
     ├─ 容器被外部杀死 → _destroy_sandbox + _cleanup_agent_on_ttl_expire
     └─ idle >= TTL → _destroy_sandbox + _cleanup_agent_on_ttl_expire
                         └→ DELETE /api/agents/{id}  （CoPaw 侧清理 agent）
                         └→ POST /internal/copaw-agent-ttl-cleanup/{id}  （backend 清 Redis）
```

### 核心问题

**agent 和 sandbox 的回收完全依赖 CoPaw 进程内的 daemon 线程，且两者耦合在同一个 TTL 循环中。** 在以下场景下，agent 和/或 sandbox 会成为孤儿：

1. **sandbox 从未创建**：warmup 失败、`COPAW_SANDBOX_ENABLED=0`、用户创建 workspace 后从未聊天 → agent 永远占据 worker slot
2. **worker 进程崩溃**：`_sandbox_ttl_monitor` 是 daemon 线程，进程死亡后线程全部丢失 → agent 和 sandbox 都成孤儿
3. **DELETE agent 失败**：`_cleanup_agent_on_ttl_expire` 中 DELETE HTTP 请求失败（CoPaw 繁忙、超时）→ sandbox 被销毁但 agent 残留在 config.json
4. **显式删除 agent 时 sandbox 不清理**：`DELETE /api/agents/{id}` → `workspace.stop()` → `runner.stop()` 但 AgentRunner 没有 `stop()` 方法（`workspace.py:163` 注册了 `stop_method="stop"`，`ServiceManager` 通过 `getattr` 拿到 None 直接跳过）→ sandbox 容器孤儿化

### 已有但未接入的基础设施

代码中已经准备好了 agent 级别 TTL 的基础设施，但从未被消费：

| 基础设施 | 位置 | 状态 |
|---|---|---|
| `copaw:pool:agent_activity` Redis Hash | `agent_router.py:600 _record_agent_activity` | **只写不读**，每次路由时记录时间戳 |
| `self.idle_timeout`（`COPAW_WORKER_IDLE_TIMEOUT`，默认 1800s） | `agent_router.py:215` | **只读配置，从未引用** |
| `_health_check_loop`（leader 每 30s 运行） | `agent_router.py:981` | 只检查 worker 健康，不涉及 agent |

### 目标

将 agent + sandbox 的 TTL 管理合并为单一机制，上移到 backend 管控面。利用现有基础设施（`agent_activity`、`idle_timeout`、`_health_check_loop`），一个 TTL 同时回收 agent 和 sandbox。移除 CoPaw 侧的 `_sandbox_ttl_monitor` daemon 线程，消除两套 TTL 循环的竞态和资源开销。

---

## 二、架构设计

### 统一 TTL 机制（合并 agent TTL 与 sandbox TTL）

```
┌──────────────────────────────────────────────────────────────────┐
│ Backend（管控面）— 唯一的 TTL 控制点                               │
│                                                                    │
│ _health_check_loop（leader, 每 30s）                              │
│   └→ _reap_idle_agents()                                          │
│      ├─ 扫描 copaw:pool:agent_activity                             │
│      ├─ idle > COPAW_WORKER_IDLE_TIMEOUT 的 agent                  │
│      ├─ DELETE /api/agents/{id}（触发 CoPaw 清理 agent + sandbox） │
│      └─ _deallocate_agent（释放 Redis slot + 清 activity）         │
│                                                                    │
│ 覆盖所有场景：sandbox 不存在、worker 崩溃、monitor 线程丢失        │
└──────────────────────────────────────────────────────────────────┘
                            │
                            │ DELETE /api/agents/{id}
                            ▼
┌──────────────────────────────────────────────────────────────────┐
│ CoPaw Worker（执行面）— 无 TTL 循环，只负责执行清理                │
│                                                                    │
│ DELETE /api/agents/{id}                                            │
│   └→ manager.stop_agent()                                         │
│      └→ workspace.stop()                                           │
│         └→ ServiceManager.stop_all(final=True)                     │
│            └→ runner.stop() ← 【改造 1：新增】                     │
│               └→ _destroy_sandbox()  清理容器（如果存在）           │
│                                                                    │
│ 保留的容器级机制（非 TTL，仅运行时保障）：                          │
│   _ensure_sandbox()  — 懒加载 + 容器死亡检测重建                   │
│   recover_sandbox()  — shell 命令失败时容器恢复                    │
└──────────────────────────────────────────────────────────────────┘
```

### 移除的 CoPaw 侧逻辑

| 移除项 | 位置 | 原因 |
|---|---|---|
| `_sandbox_ttl_monitor()` | `runner.py:167-210` | TTL 循环上移到 backend，不再需要 daemon 线程 |
| `_cleanup_agent_on_ttl_expire()` | `runner.py:212-263` | agent 清理由 backend `_reap_idle_agents` 统一触发 |
| `_sandbox_in_use` 标志 | `runner.py:89, 772, 1011` | 仅服务于 TTL monitor 的续期逻辑，移除后无消费者 |
| `_sandbox_last_activity` 时间戳 | `runner.py:88, 148, 773, 1012` | 同上，TTL 判断改为 backend 侧 `agent_activity` |
| `_init_sandbox()` 中启动 monitor 线程 | `runner.py:155-159` | 不再启动 daemon 线程 |

### 保留的 CoPaw 侧逻辑

| 保留项 | 位置 | 用途 |
|---|---|---|
| `_init_sandbox()` | `runner.py:122-165` | 容器创建（去掉启动 monitor 线程的部分） |
| `_destroy_sandbox()` | `runner.py:265-322` | 容器销毁（被新增 `stop()` 调用） |
| `_ensure_sandbox()` | `runner.py:497-515` | 懒加载 + 容器死亡检测重建（处理 OOM kill / docker rm） |
| `_is_container_alive()` | `runner.py:517-530` | 容器存活检查（`_ensure_sandbox` 依赖） |
| `warmup_sandbox()` | `runner.py:324-364` | 启动时预热 |
| `stop_sandbox()` | `runner.py:532-544` | 手动停止入口 |
| `recover_sandbox()` | `_sandbox_recovery.py` | shell 命令失败时容器恢复重试 |

### TTL 参数

合并后只需一个 TTL 参数：

```bash
# backend/.env
COPAW_WORKER_IDLE_TIMEOUT=900  # 统一 TTL（秒），agent + sandbox 一起回收
```

`COPAW_SANDBOX_TTL` 不再使用（可保留环境变量兼容，但不再被读取）。

### 活跃度追踪

agent 活跃度通过 `copaw:pool:agent_activity` Redis Hash 追踪，已验证每次聊天都会更新：

- `ChatService` 每次请求都调用 `route()`（`chat_service.py:37, 80, 164, 192`）
- `route()` 快速路径（`agent_router.py:368`）和 hint 路径（`:388`）都调用 `_record_agent_activity`
- 不存在"长时间聊天 agent 被误杀"的风险

### 不一致状态处理

| 状态 | backend 侧 | CoPaw 侧 | 处理 |
|---|---|---|---|
| 正常空闲 | agent_map + activity 有记录 | agent + sandbox 在 | backend 触发 DELETE → CoPaw 清理 agent + sandbox → backend 清 Redis |
| sandbox 从未创建 | agent_map + activity 有记录 | agent 在，无 sandbox | backend 触发 DELETE → CoPaw 清理 agent（`runner.stop()` 中 `_destroy_sandbox` 对 None 安全）→ backend 清 Redis |
| CoPaw DELETE 失败 | agent_map + activity 有记录 | agent 可能残留 | backend 仍调 `_deallocate_agent` 释放 Redis slot；残留 agent 在 worker 重启/failover 时被 config.json 清理 |
| Worker 崩溃 | agent_map + activity 有记录 | 进程死亡 | failover reconcile 对账 agent_count；残留 activity 在下轮 `_reap_idle_agents` 中被清理 |
| 创建后从未使用 | agent_map 有，activity 有（改造 4） | agent 在 | IDLE_TIMEOUT 后被 backend 回收，下次使用时 `route_by_workspace` 自动重建 |

---

## 三、改造点

### 改造 1：AgentRunner 新增 `stop()` 方法

**文件**：`CoPaw/src/copaw/app/runner/runner.py`

**现状**：`workspace.py:163` 注册 runner 时 `stop_method="stop"`，但 AgentRunner 没有 `stop()` 方法，`ServiceManager._stop_service` 通过 `getattr(service, "stop", None)` 获取到 None 直接跳过。导致 `delete_agent` API 调用时 sandbox 不会被清理。

**改动**：新增 `async def stop(self)` 方法，内部调用 `_destroy_sandbox()`。

```python
async def stop(self) -> None:
    """Clean up runner resources on agent shutdown.

    Called by ServiceManager.stop_all() during agent delete/reload.
    """
    self._destroy_sandbox()
```

**效果**：`DELETE /api/agents/{id}` → `workspace.stop()` → `runner.stop()` → `_destroy_sandbox()` 完整清理 sandbox 容器。

### 改造 2：移除 CoPaw 侧 TTL 循环

**文件**：`CoPaw/src/copaw/app/runner/runner.py`

**删除内容**：

1. `_sandbox_ttl_monitor()` 方法（line 167-210）— 整个 daemon 线程循环
2. `_cleanup_agent_on_ttl_expire()` 方法（line 212-263）— TTL 过期后的 agent 清理
3. `_init_sandbox()` 中启动 monitor 线程的代码（line 154-159）：
   ```python
   # 删除以下代码
   threading.Thread(
       target=self._sandbox_ttl_monitor,
       daemon=True,
       name=f"sandbox-ttl-{self.agent_id}",
   ).start()
   ```
4. `__init__` 中的相关属性（line 88-89）：
   ```python
   # 删除以下属性
   self._sandbox_last_activity = 0.0
   self._sandbox_in_use = False
   ```
5. `query_handler` 中的标志操作（line 772-773, 1011-1012）：
   ```python
   # 删除以下代码
   self._sandbox_in_use = True
   self._sandbox_last_activity = time.time()
   # ...
   self._sandbox_in_use = False
   self._sandbox_last_activity = time.time()
   ```
6. `_init_sandbox()` 中的 `_sandbox_last_activity` 赋值（line 148）

### 改造 3：backend 新增 `_reap_idle_agents()`

**文件**：`backend/app/services/agent_router.py`

**位置**：新方法紧跟 `_reconcile_worker_agent_count` 之后；在 `_health_check_loop` 末尾（line 1004 之后）调用。

**逻辑**：
```
1. 只在 leader 进程执行（已保证：调用链来自 _health_check_loop）
2. hgetall copaw:pool:agent_activity 获取 {agent_id: last_activity_ts}
3. 跳过 agent_id == "default"
4. 对每个 idle > self.idle_timeout 的 agent：
   a. hget copaw:pool:agent_map 找 worker_url
   b. 如果 worker_url 不存在 → 直接 _deallocate_agent（兜底清理孤儿映射）
   c. 如果 worker 健康 → worker.client.delete_agent(agent_id)（失败忽略）
   d. 无论 DELETE 是否成功 → _deallocate_agent(agent_id)（释放 slot + 清 activity）
5. 单个 agent 失败不影响其他（try/except per agent）
6. 日志：每轮记录扫描总数、回收数、失败数
```

**频率**：复用 `_health_check_loop` 的 30s 周期。`COPAW_WORKER_IDLE_TIMEOUT=1800s` 下，agent 过期后最多 30s 被回收。

### 改造 4：register_agent 记录初始 activity

**文件**：`backend/app/services/agent_router.py`

**位置**：`register_agent()` 方法（line 338-350）末尾。

**改动**：新增一行 `await self._record_agent_activity(agent_id)`。

**效果**：agent 创建即开始计时，覆盖"创建后从未使用"的孤儿场景。IDLE_TIMEOUT 后被回收，下次使用时 `route_by_workspace` 自动重建。

### 改造 5（可选）：清理 backend 侧 TTL 通知端点

**文件**：`backend/app/api/v1/internal.py`

`POST /copaw-agent-ttl-cleanup/{agent_id}` 端点（line 118-140）是 CoPaw `_cleanup_agent_on_ttl_expire` 的回调。改造 2 移除了调用方，此端点不再有消费者。

**建议**：保留但标记 deprecated，避免影响正在运行的旧版 CoPaw worker（滚动升级场景）。待全量升级后再移除。

---

## 四、文件改动清单

| 文件 | 改动 | 行数估算 |
|---|---|---|
| `CoPaw/src/copaw/app/runner/runner.py` | 新增 `stop()`；删除 `_sandbox_ttl_monitor`、`_cleanup_agent_on_ttl_expire`、相关标志和赋值 | +5 / -110 |
| `backend/app/services/agent_router.py` | 新增 `_reap_idle_agents()`；`_health_check_loop` 中调用；`register_agent` 记录初始 activity | ~45 |

---

## 五、配置

```bash
# backend/.env
COPAW_WORKER_IDLE_TIMEOUT=900  # 统一 TTL（秒），agent + sandbox 一起回收
```

`COPAW_SANDBOX_TTL` 不再使用（可保留环境变量兼容，但不再被读取）。

---

## 六、验证方式

1. **正常空闲回收**：创建 workspace 并聊天，停止聊天，等待 `IDLE_TIMEOUT + 30s`，确认 agent 被删除（Redis `agent_map` 清空）、Docker 容器被销毁（`docker ps` 无残留）、worker `agent_count` 递减

2. **sandbox 未启动场景**：`COPAW_SANDBOX_ENABLED=0`，创建 workspace + agent，等待 `IDLE_TIMEOUT + 30s`，确认 agent 被回收（`runner.stop()` → `_destroy_sandbox()` 对 `_sandbox=None` 安全跳过）

3. **创建后从未聊天**：workspace 创建成功，用户从未打开，等待 `IDLE_TIMEOUT`，确认 agent 被回收（依赖改造 4 的初始 activity 记录）

4. **CoPaw worker 崩溃**：启动 agent 并聊天，kill worker 进程，failover reconcile 重置 agent_count，残留的 agent_activity 在 `IDLE_TIMEOUT` 后被 backend `_reap_idle_agents` 清理

5. **DELETE 失败场景**：模拟 CoPaw DELETE 返回 500，检查 backend 仍调 `_deallocate_agent`，Redis slot 正确释放

6. **容器外部被杀**：`docker rm -f` 容器，下次 query 时 `_ensure_sandbox()` 检测到容器死亡，自动重建（此路径不受 TTL 改造影响）

7. **长时间 query 不被误杀**：每次 chat 都经过 `route()` 更新 activity（已验证 `chat_service.py:37,80,164,192` 都调用 `route()`，`route()` 快速路径 `agent_router.py:368` 调用 `_record_agent_activity`）

---

## 七、已完成的前置修复（上下文）

本次改造的前置修复已完成：

- ✅ **Fix 1**：`workspaces.py` 删除 workspace 时调 `_deallocate_agent()` 释放 Redis slot
- ✅ **Fix 2**：`_failover_worker` 后调 `_reconcile_worker_agent_count()` 对账
- ✅ **Fix 3**：删除 `scripts/cleanup_sandbox.sh` cron 兜底脚本（让问题暴露而不是掩盖）

本方案（改造 1-5）是上述修复的延伸，将 agent + sandbox 的 TTL 管理合并为 backend 统一管控。
