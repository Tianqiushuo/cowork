# 03b — AgentRouter 详细设计：扩缩容与恢复（v3）

> 承接 `03a-AgentRouter-Lua与路由.md`。本文档描述 pool 的扩缩容、DB 恢复、Redis 持久化和故障恢复。

## 3.4 按需扩容：维持 Pool

### 扩容触发方式（事件驱动，无定期轮询）

Pool size 维持完全**事件驱动**，不需要定期轮询。所有扩容由 3 个确定性触发点驱动：

| 场景 | 触发位置 | 说明 |
|------|----------|------|
| 启动时 pool 还没建好 | lifespan 恢复流程 | 一次性触发，建好为止 |
| 某个 worker 被填满 | `route()` / `pick_worker()` Lua 返回 nil | 新 agent 需要空位时立即触发 |
| worker 崩溃后 failover | `_failover_worker` 末尾 | 补充 pool 中丢失的空位 |

**不需要**在 leader 后台循环中定期调用 `_ensure_pool_size`。原因：

- 上述 3 个触发点已覆盖所有"pool 缺少可用 worker"的场景
- 定期调用会与按需触发产生竞争，增加重复扩容风险
- 缩容（`_idle_shrink_loop`）仍需定期执行，但那是另一件事

### 跨进程防重复扩容

uvicorn 有 6 个 worker 进程，每个进程有独立的 `AgentRouter` 实例和 `asyncio.Lock`。`asyncio.Lock` **只在进程内有效**，无法阻止其他进程同时执行 `_ensure_pool_size`。

因此扩容需要 **Redis SETNX 分布式锁**，确保整个 backend 集群同时只有一个进程在扩容。

**重要修正**：原设计中 `_ensure_pool_size` 在 Redis 锁内嵌套 `self._async_lock` 存在死锁风险（`_expand_one` 内部会再次获取 `_async_lock`）。新设计移除外层嵌套，仅由 `_expand_one` 内部按需加 lock 保护 `self.workers` 写入。

```python
# 扩容锁：确保只有一个 backend worker 进程执行扩容
EXPAND_LOCK_KEY = "copaw:pool:expanding"
EXPAND_LOCK_TTL = 60  # 启动一个 worker 最多 60 秒

# Lua 原子释放脚本（owner-safe，防止误删别人的锁）
RELEASE_LOCK_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

async def _ensure_pool_size(self):
    """确保可用 worker 数量 >= pool_size，不足则启动新 worker。

    使用 Redis SETNX 锁防止跨进程重复扩容。不嵌套 self._async_lock：
    _expand_one 内部已自行加 lock 保护 self.workers 写入。
    """
    acquired = await self.redis.set(
        EXPAND_LOCK_KEY, self._worker_id, nx=True, ex=EXPAND_LOCK_TTL,
    )
    if not acquired:
        # 其他进程已经在扩容了，直接返回
        return

    try:
        # 二次检查：拿到锁后重新从 Redis 读取状态
        available = 0
        worker_data = await self.redis.hgetall("copaw:pool:workers")
        for url_bytes, info_bytes in worker_data.items():
            info = json.loads(info_bytes)
            if info["status"] == "healthy" and info["agent_count"] < info["max_agents"]:
                available += 1

        deficit = self.pool_size - available
        if deficit <= 0:
            return

        logger.info(f"Pool deficit: {deficit}, expanding {deficit} worker(s)")
        for _ in range(deficit):
            try:
                await self._expand_one()
            except Exception as e:
                logger.error(f"Failed to expand worker: {e}")
                break
    finally:
        # Lua 原子释放（检查 owner）
        await self.redis.eval(
            RELEASE_LOCK_SCRIPT, 1, EXPAND_LOCK_KEY, self._worker_id,
        )


async def _expand_one(self):
    """启动一个新 worker 并加入池"""
    # 计算下一个可用的 index 和 port
    # 基于 Redis 全局视图（跨进程一致）计算，避免各进程选到同一个 index
    worker_data = await self.redis.hgetall("copaw:pool:workers")
    used_indices = set()
    for info_bytes in worker_data.values():
        info = json.loads(info_bytes)
        used_indices.add(info.get("index", -1))
    # 叠加本地已在启动中但尚未写入 Redis 的 worker（防止同一进程内并发扩容）
    async with self._async_lock:
        used_indices |= {w.index for w in self.workers.values()}
    next_index = 0
    while next_index in used_indices:
        next_index += 1
    next_port = self.base_port + next_index

    new_worker = await self._start_worker(next_port, next_index)

    # 先注册到 Redis，失败则回滚（防止本地有 worker 但 Redis 没有）
    try:
        await self._register_worker_in_redis(new_worker)
    except Exception as e:
        logger.error(f"Failed to register worker in Redis, rolling back: {e}")
        await self._kill_port(next_port)
        raise

    async with self._async_lock:
        self.workers[new_worker.url] = new_worker
    logger.info(f"Pool expanded: {new_worker.url} (index={next_index})")
```

**关键点**：

- 扩容由事件触发（route/pick_worker 返回 nil → `_ensure_pool_size` → `_expand_one`），**不需要定时轮询维持 pool size**
- Redis SETNX 锁确保跨 backend worker 进程不重复扩容，TTL 60s 覆盖正常启动时间
- 拿到锁后**二次检查** Redis 状态，避免其他进程已扩完时重复启动
- **不嵌套** `self._async_lock`：`_expand_one` 内部自己加 lock，避免与 `_destroy_worker` 等其他持 lock 的协程死锁
- 获取锁失败的调用方直接返回，上层 Lua 脚本会在下次调用时重试（通常 10-30s 后 worker 就绪）
- 锁释放使用 Lua 脚本校验 owner（`self._worker_id`），防止 TTL 过期后被其他进程误删
- 新 worker 在后台启动（约 10-30 秒），期间其他 pool worker 继续接收请求
- `next_index` 基于 Redis 全局视图计算，避免 6 个 backend worker 进程各自选到同一个 index

## 3.5 DB 亲和性恢复

后端重启时从 DB 重建 Redis 路由表（Redis 可能被清空或重启过）：

```python
async def restore_from_db(self):
    """从 DB 重建 Redis agent_map（幂等，可重复调用）"""
    async with async_session_maker() as db:
        result = await db.execute(
            select(
                BusinessWorkspace.copaw_agent_id,
                BusinessWorkspace.copaw_instance_url,
            ).where(
                BusinessWorkspace.status == "active",
                BusinessWorkspace.copaw_instance_url.isnot(None),
                BusinessWorkspace.copaw_agent_id.isnot(None),
            )
        )
        for agent_id, url in result.all():
            if url in self.workers:
                await self.redis.hset("copaw:pool:agent_map", agent_id, url)

async def verify_with_workers(self):
    """校验 Redis 中的 agent 映射与 CoPaw worker 实际状态一致"""
    for url, worker in self.workers.items():
        try:
            resp = await worker.client._request("GET", "/api/agents")
            actual = {a["id"] for a in resp}
            all_mapped = await self.redis.hgetall("copaw:pool:agent_map")
            for aid_bytes, wurl_bytes in all_mapped.items():
                aid = aid_bytes.decode() if isinstance(aid_bytes, bytes) else aid_bytes
                wurl = wurl_bytes.decode() if isinstance(wurl_bytes, bytes) else wurl_bytes
                if wurl == url and aid not in actual:
                    await self.redis.hdel("copaw:pool:agent_map", aid)
        except Exception:
            logger.warning(f"Failed to verify agents on {url}")
```

恢复后重新计算填充目标（写入 Redis，所有 backend worker 共享）：

```python
async def _recalculate_fill_target(self):
    """找到第一个未满的 worker 作为填充目标（写入 Redis）"""
    # 从 Redis 读取，避免依赖本地滞后字典
    worker_data = await self.redis.hgetall("copaw:pool:workers")
    candidates = []
    for url_bytes, info_bytes in worker_data.items():
        url = url_bytes.decode() if isinstance(url_bytes, bytes) else url_bytes
        info = json.loads(info_bytes)
        if info["status"] == "healthy" and info["agent_count"] < info["max_agents"]:
            candidates.append((info.get("index", 0), url))
    if candidates:
        candidates.sort()
        await self.redis.set("copaw:pool:fill_target", candidates[0][1])
        return
    await self.redis.delete("copaw:pool:fill_target")
    await self._ensure_pool_size()
```

## 3.6 Redis 持久化

Redis 是跨后端 worker 进程的权威分配源（DB 是最终权威源）：

```
copaw:pool:agent_map   (Hash)  agent_id → worker_url     ← Lua 脚本原子读写
copaw:pool:workers     (Hash)  worker_url → JSON{agent_count, max_agents, status, index}
copaw:pool:fill_target (String) 当前填充目标 worker_url   ← Lua 脚本自动维护
copaw:pool:startup_lock (String) SETNX 分布式锁，确保只有一个后端进程启动 CoPaw 集群
copaw:pool:expanding    (String) SETNX 分布式锁，防止跨进程重复扩容
copaw:pool:bg_tasks_leader (String) 后台任务 leader 锁
```

### Worker 注册到 Redis（首次）

```python
async def _register_worker_in_redis(self, worker: WorkerState):
    """首次把新 worker 注册进 Redis。agent_count 固定为 0（新 worker 还没有 agent）。"""
    info = {
        "agent_count": 0,  # 新 worker 初始 0；WorkerState 不维护本地 agent_count
        "max_agents": self.max_agents_per_worker,
        "status": worker.status,
        "index": worker.index,
    }
    await self.redis.hset("copaw:pool:workers", worker.url, json.dumps(info))


async def _sync_worker_status_to_redis(self, worker: WorkerState):
    """健康检查后仅同步状态字段，保留 Redis 里权威的 agent_count。

    不覆盖 agent_count：该字段由 Lua 脚本原子维护，任何旁路写入都可能把
    并发分配中的计数改错。这里只改 status（healthy/unhealthy/draining）。
    """
    info_raw = await self.redis.hget("copaw:pool:workers", worker.url)
    if not info_raw:
        # 首次出现（理论上不会到这里），回退到全量注册
        await self._register_worker_in_redis(worker)
        return
    info = json.loads(info_raw)
    info["status"] = worker.status
    info["max_agents"] = self.max_agents_per_worker  # 配置变更时兜底
    info["index"] = worker.index
    await self.redis.hset("copaw:pool:workers", worker.url, json.dumps(info))
```

### 两层状态模型

- Redis `copaw:pool:agent_map`：运行时权威路由源，所有 backend worker 共享，天然一致
- DB `copaw_instance_url`：持久化恢复源，Redis 被清空时从 DB 重建；同时作为 `route()` 的 fallback（Redis 不可用时）
- 写入顺序：Redis 先写 → DB 异步更新（`route()` 中新分配时通过 `_update_db_instance_url` 异步回写）
- 读取顺序：Redis 先查 → DB fallback（Redis 不可用时通过 `instance_url_hint` 参数传入）

### Redis Lua 原子释放脚本

agent 删除时需要原子地从 agent_map 移除并减少 worker 的 agent_count：

```lua
-- KEYS[1] = copaw:pool:agent_map
-- KEYS[2] = copaw:pool:workers
-- ARGV[1] = agent_id

local worker_url = redis.call('HGET', KEYS[1], ARGV[1])
if worker_url then
    redis.call('HDEL', KEYS[1], ARGV[1])
    local info_raw = redis.call('HGET', KEYS[2], worker_url)
    if info_raw then
        local info = cjson.decode(info_raw)
        info.agent_count = math.max(0, info.agent_count - 1)
        redis.call('HSET', KEYS[2], worker_url, cjson.encode(info))
    end
    return worker_url
end
return nil
```

Python 侧调用：

```python
async def _deallocate_agent(self, agent_id: str):
    """原子地从 Redis 释放 agent"""
    old_url = await DEALLOC_SCRIPT(
        keys=["copaw:pool:agent_map", "copaw:pool:workers"],
        args=[agent_id],
    )
    if old_url:
        old_url = old_url.decode() if isinstance(old_url, bytes) else old_url
        return old_url
    return None
```

## 3.7 故障恢复策略

Worker 不健康时，尝试在原端口重启。CoPaw 启动时自动加载该 worker 的 `config.json` 中的所有 agent，无需手动迁移。

### 恢复流程

```python
async def _failover_worker(self, dead_url: str):
    """Worker 不健康时，尝试原端口重启恢复"""
    dead = self.workers[dead_url]
    info_raw = await self.redis.hget("copaw:pool:workers", dead_url)
    agent_count = 0
    if info_raw:
        info = json.loads(info_raw)
        agent_count = info.get("agent_count", 0)
    logger.critical(f"Worker {dead_url} down, {agent_count} agents affected")

    try:
        new_worker = await self._start_worker(
            self.base_port + dead.index, dead.index,
        )
        async with self._async_lock:
            self.workers[dead_url] = new_worker
        # 状态同步到 Redis（不覆盖 agent_count）
        await self._sync_worker_status_to_redis(new_worker)
        logger.info(f"Worker {dead_url} restarted successfully")
    except Exception as e:
        logger.critical(
            f"Worker {dead_url} restart failed, manual intervention needed: {e}",
        )
        async with self._async_lock:
            del self.workers[dead_url]
        await self.redis.hdel("copaw:pool:workers", dead_url)
        await self._ensure_pool_size()
```

### 设计说明

- **不迁移 agent**：agent 永远不在 worker 间移动，故障恢复通过原端口重启实现
- **CoPaw 自动恢复**：每个 worker 的 `COPAW_WORKING_DIR` 下有独立的 `config.json`，CoPaw 启动时自动加载其中所有 enabled agent，包括 IM 渠道持久连接和 Cron 定时任务
- **重启失败兜底**：如果原端口重启也失败（如硬件故障），记录 CRITICAL 日志，运维介入处理。`_ensure_pool_size()` 会补充新的空 worker 保证 pool 可用
- **Redis 路由不受影响**：agent→worker 映射仍在 Redis 中，重启后的 worker URL 不变，路由自动恢复
- **健康检查不污染 agent_count**：`_sync_worker_status_to_redis` 仅更新 status 字段，Redis 里的 agent_count 始终由 Lua 脚本原子维护
