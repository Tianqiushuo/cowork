# 03a — AgentRouter 详细设计：Lua 脚本与路由（v3）

## 3.1 核心概念

```
Pool = 有空位（agent_count < MAX_AGENTS_PER_WORKER）的 worker 集合
Pool Size = 始终维持的可用 worker 数量（.env 配置）

启动时：启动 POOL_SIZE 个 worker
分配时：顺序填充当前 worker，填满后切下一个
扩容时：某 worker 填满 → pool 少了一个 → 立即启动新 worker 补充
缩容时：空 worker（0 agent）空闲超时 → 直接销毁 → 但 pool 数量始终维持（不迁移 agent）
```

### 配置参数

```env
COPAW_POOL_SIZE=5                    # 始终维持的可用 worker 数量
COPAW_MAX_AGENTS_PER_WORKER=10       # 单 worker agent 上限（设为 1 = 完全隔离）
COPAW_WORKER_IDLE_TIMEOUT=1800       # 弹性 worker 空闲超时（秒）
COPAW_BASE_PORT=8088                 # 起始端口
COPAW_SERVICE_SECRET=                # 服务间认证
```

### 运行示例（POOL_SIZE=5, MAX=10）

```
启动后：
  Worker #0 :8088 (0/10)  ← pool
  Worker #1 :8089 (0/10)  ← pool
  Worker #2 :8090 (0/10)  ← pool
  Worker #3 :8091 (0/10)  ← pool
  Worker #4 :8092 (0/10)  ← pool
  Pool = 5 ✓

10 个 agent 进来，顺序填 Worker #0：
  Worker #0 :8088 (10/10) ← 满了，退出 pool
  Worker #1 :8089 (0/10)  ← pool
  Worker #2 :8090 (0/10)  ← pool
  Worker #3 :8091 (0/10)  ← pool
  Worker #4 :8092 (0/10)  ← pool
  Pool = 4 < 5 → 立即启动 Worker #5 :8093
  
启动完成后：
  Worker #0 :8088 (10/10) ← 满
  Worker #1 :8089 (0/10)  ← pool，下一个接收 agent
  Worker #2 :8090 (0/10)  ← pool
  Worker #3 :8091 (0/10)  ← pool
  Worker #4 :8092 (0/10)  ← pool
  Worker #5 :8093 (0/10)  ← pool
  Pool = 5 ✓
```

## 3.2 数据结构

```python
# backend/app/services/agent_router.py

@dataclass
class WorkerState:
    url: str
    client: CoPawApiClient
    index: int                        # worker 序号（用于端口计算和 WORKING_DIR）
    status: str = "healthy"           # healthy / unhealthy / draining / stopped
    last_health_check: float = 0.0
    consecutive_failures: int = 0
    started_at: float = 0.0
    last_activity: float = 0.0
    # 注意：agent 计数和满载判断全部通过 Redis 完成（copaw:pool:workers Hash），
    # 不在本地维护 agent_ids，避免多 backend worker 进程间状态不一致。


class AgentRouter:
    max_agents_per_worker: int = 10  # 类变量，启动时从配置读取

    def __init__(self, service_secret: str, redis):
        self.workers: dict[str, WorkerState] = {}   # url → WorkerState
        self._worker_pids: dict[int, int] = {}      # port → pid（用于进程清理）
        self._async_lock = asyncio.Lock()
        self._worker_id = f"{os.getpid()}_{time.time()}"  # 唯一标识，用于 leader 选举
        self.service_secret = service_secret
        self.redis = redis

        # 从环境变量读取配置
        self.pool_size = int(os.getenv("COPAW_POOL_SIZE", "5"))
        AgentRouter.max_agents_per_worker = int(os.getenv("COPAW_MAX_AGENTS_PER_WORKER", "10"))
        self.idle_timeout = int(os.getenv("COPAW_WORKER_IDLE_TIMEOUT", "1800"))
        self.base_port = int(os.getenv("COPAW_BASE_PORT", "8088"))
        self.health_interval = 30
        self.max_failures = 3
```

## 3.3 路由策略：顺序填充 + Redis 原子分配

核心逻辑：已有 agent 走 Redis 亲和性查找，新 agent 通过 Redis Lua 脚本原子分配到 worker。Redis 是唯一的运行时路由源，DB `copaw_instance_url` 作为持久化恢复源和 fallback。

**关键设计**：所有涉及 agent 计数和 worker 选择的操作全部通过 Redis Lua 脚本原子完成，不依赖本地内存状态。这确保了多个 backend worker 进程（uvicorn 6 workers）看到的是同一份一致的状态。

### Redis Lua 合并脚本：ASSIGN_WORKER_SCRIPT

**设计动机**：原 PICK_WORKER（仅预留）和 ALLOC（预留 + 写 agent_map）逻辑高度重叠，合并为一个脚本减少维护成本。通过 `ARGV[1] = agent_id`（空字符串 = 仅预留场景，非空 = 写 agent_map）控制行为。

```lua
-- KEYS[1] = copaw:pool:agent_map   (Hash: agent_id → worker_url)
-- KEYS[2] = copaw:pool:workers     (Hash: worker_url → JSON{agent_count, max_agents, status, index})
-- KEYS[3] = copaw:pool:fill_target (String: 当前填充目标 worker_url)
-- ARGV[1] = agent_id (空字符串 = 仅预留，不写 agent_map)
-- ARGV[2] = instance_url_hint (from DB, may be empty)

local agent_id = ARGV[1]
local hint = ARGV[2]
local write_map = (agent_id ~= nil and agent_id ~= '')

-- 1. 亲和性查找（仅当有 agent_id 时）
if write_map then
    local existing = redis.call('HGET', KEYS[1], agent_id)
    if existing then
        local info_raw = redis.call('HGET', KEYS[2], existing)
        if info_raw then
            local info = cjson.decode(info_raw)
            if info and info.status == 'healthy' then
                return existing
            end
        end
    end
end

-- 2. DB hint fallback（仅当有 hint 且 write_map 时）
if write_map and hint ~= '' then
    local info_raw = redis.call('HGET', KEYS[2], hint)
    if info_raw then
        local info = cjson.decode(info_raw)
        if info.status == 'healthy' and info.agent_count < info.max_agents then
            info.agent_count = info.agent_count + 1
            redis.call('HSET', KEYS[2], hint, cjson.encode(info))
            redis.call('HSET', KEYS[1], agent_id, hint)
            if info.agent_count >= info.max_agents then
                redis.call('DEL', KEYS[3])
            end
            return hint
        end
    end
end

-- 3. 优先使用当前填充目标
local fill_url = redis.call('GET', KEYS[3])
if fill_url then
    local info_raw = redis.call('HGET', KEYS[2], fill_url)
    if info_raw then
        local info = cjson.decode(info_raw)
        if info.status == 'healthy' and info.agent_count < info.max_agents then
            info.agent_count = info.agent_count + 1
            redis.call('HSET', KEYS[2], fill_url, cjson.encode(info))
            if write_map then
                redis.call('HSET', KEYS[1], agent_id, fill_url)
            end
            if info.agent_count >= info.max_agents then
                redis.call('DEL', KEYS[3])
            end
            return fill_url
        end
    end
end

-- 4. fill_target 无效，遍历找第一个有空位的 worker
local all_workers = redis.call('HGETALL', KEYS[2])
for i = 1, #all_workers, 2 do
    local url = all_workers[i]
    local info = cjson.decode(all_workers[i+1])
    if info.status == 'healthy' and info.agent_count < info.max_agents then
        info.agent_count = info.agent_count + 1
        redis.call('HSET', KEYS[2], url, cjson.encode(info))
        if write_map then
            redis.call('HSET', KEYS[1], agent_id, url)
        end
        redis.call('SET', KEYS[3], url)
        if info.agent_count >= info.max_agents then
            redis.call('DEL', KEYS[3])
        end
        return url
    end
end

return nil  -- 全满，需要扩容
```

### Redis Lua 预留回退脚本（create_agent 失败时）

```lua
-- KEYS[1] = copaw:pool:workers
-- ARGV[1] = worker_url

local info_raw = redis.call('HGET', KEYS[1], ARGV[1])
if info_raw then
    local info = cjson.decode(info_raw)
    info.agent_count = math.max(0, info.agent_count - 1)
    redis.call('HSET', KEYS[1], ARGV[1], cjson.encode(info))
    return 1
end
return 0
```

### 多 backend worker 进程本地字典懒同步

uvicorn 6 个 worker 进程各自有独立的 `AgentRouter` 实例。扩容/缩容只在执行操作的那个进程更新 `self.workers`，其他进程的本地字典不会自动更新。

通过 `_ensure_worker_local()` 解决：当 `self.workers.get(url)` 返回 None 时，从 Redis 读取 worker info 并懒创建 `WorkerState`。

```python
async def _ensure_worker_local(self, url: str) -> WorkerState | None:
    """确保本地 self.workers 中有指定 url 的 WorkerState。
    
    多 backend worker 进程场景下，扩容/缩容可能发生在其他进程，
    本地字典会滞后。此方法从 Redis 读取 worker info 懒创建本地 WorkerState。
    """
    worker = self.workers.get(url)
    if worker is not None:
        return worker
    info_raw = await self.redis.hget("copaw:pool:workers", url)
    if not info_raw:
        return None
    info = json.loads(info_raw)
    async with self._async_lock:
        if url in self.workers:
            return self.workers[url]
        client = CoPawApiClient(url, self.service_secret)
        worker = WorkerState(
            url=url,
            client=client,
            index=info.get("index", 0),
            status=info.get("status", "healthy"),
            started_at=time.time(),
        )
        self.workers[url] = worker
        return worker
```

### Python 路由方法

```python
ASSIGN_WORKER_SCRIPT = redis.register_script(LUA_ASSIGN_WORKER_SCRIPT)
RELEASE_RESERVATION_SCRIPT = redis.register_script(LUA_RELEASE_RESERVATION_SCRIPT)

async def pick_worker(self) -> WorkerState:
    """通过 Redis 原子选择一个有空位的 worker（预留位置）。
    用于 agent 创建场景：此时 agent_id 尚未生成，不能写入 agent_map。
    如果后续 create_agent 失败，调用方必须调用 release_reservation() 回退。
    """
    url = await ASSIGN_WORKER_SCRIPT(
        keys=["copaw:pool:agent_map", "copaw:pool:workers", "copaw:pool:fill_target"],
        args=["", ""],  # agent_id 空 = 仅预留
    )

    if url is None:
        await self._ensure_pool_size()
        url = await ASSIGN_WORKER_SCRIPT(
            keys=["copaw:pool:agent_map", "copaw:pool:workers", "copaw:pool:fill_target"],
            args=["", ""],
        )
        if url is None:
            raise RuntimeError("No available CoPaw workers (all full or unhealthy)")

    url = url.decode() if isinstance(url, bytes) else url
    worker = await self._ensure_worker_local(url)
    if worker is None:
        raise RuntimeError(f"Worker {url} info lost from Redis")
    return worker


async def release_reservation(self, worker_url: str):
    """回退 pick_worker() 的预留位置（create_agent 失败时调用）"""
    await RELEASE_RESERVATION_SCRIPT(
        keys=["copaw:pool:workers"],
        args=[worker_url],
    )


async def register_agent(self, agent_id: str, worker_url: str):
    """agent 创建成功后，将 agent→worker 映射写入 Redis。
    与 pick_worker() 配合使用。注意：pick_worker 已经递增了 agent_count，
    此处只写入 agent_map 映射。
    """
    await self.redis.hset("copaw:pool:agent_map", agent_id, worker_url)

    info_raw = await self.redis.hget("copaw:pool:workers", worker_url)
    if info_raw:
        info = json.loads(info_raw)
        if info["agent_count"] >= info["max_agents"]:
            asyncio.create_task(self._ensure_pool_size())


async def route(self, agent_id: str, instance_url_hint: str = None) -> WorkerState:
    """路由：Redis 查找 agent 所在 worker，未命中则 Lua 原子分配。
    仅用于已有 agent_id 的场景。新建 agent 请用 pick_worker() + register_agent()。

    关键：存量 agent 首次被路由时，CoPaw worker 的 config.json 中可能没有该 agent，
    本方法会在新分配后自动调用 _register_agent_on_worker() 注册到目标 worker。
    """

    # 1. Redis 查找（正常路径）
    is_new_allocation = False
    try:
        url = await self.redis.hget("copaw:pool:agent_map", agent_id)
        if url:
            url = url.decode() if isinstance(url, bytes) else url
            worker = await self._ensure_worker_local(url)
            if worker and worker.status == "healthy":
                return worker
    except RedisError:
        pass

    # 2. Redis 未命中或不可用，尝试 DB hint fallback
    if instance_url_hint:
        worker = await self._ensure_worker_local(instance_url_hint)
        if worker and worker.status == "healthy":
            await self.redis.hset("copaw:pool:agent_map", agent_id, instance_url_hint)
            return worker

    # 3. 都没命中，Lua 原子分配（存量 agent 首次路由）
    is_new_allocation = True
    url = await ASSIGN_WORKER_SCRIPT(
        keys=["copaw:pool:agent_map", "copaw:pool:workers", "copaw:pool:fill_target"],
        args=[agent_id, instance_url_hint or ""],
    )

    if url is None:
        await self._ensure_pool_size()
        url = await ASSIGN_WORKER_SCRIPT(
            keys=["copaw:pool:agent_map", "copaw:pool:workers", "copaw:pool:fill_target"],
            args=[agent_id, instance_url_hint or ""],
        )
        if url is None:
            raise RuntimeError("No available CoPaw workers (all full or unhealthy)")

    url = url.decode() if isinstance(url, bytes) else url
    worker = await self._ensure_worker_local(url)
    if worker is None:
        raise RuntimeError(f"Worker {url} info lost from Redis")

    # 4. 新分配的 agent：注册到目标 CoPaw worker 的 config.json
    #    存量 agent 首次被路由时，CoPaw worker 的 config.json 里没有该 agent，
    #    直接请求会抛 "Agent not found in configuration"。必须先注册。
    if is_new_allocation:
        try:
            await self._register_agent_on_worker(agent_id, worker)
        except Exception as e:
            logger.error(f"Failed to register agent {agent_id} on {url}: {e}")
            await self._deallocate_agent(agent_id)
            raise

        asyncio.create_task(self._update_db_instance_url(agent_id, url))

    # 5. 检查是否需要补充 pool
    info_raw = await self.redis.hget("copaw:pool:workers", url)
    if info_raw:
        info = json.loads(info_raw)
        if info["agent_count"] >= info["max_agents"]:
            asyncio.create_task(self._ensure_pool_size())

    return worker


async def _register_agent_on_worker(
    self, agent_id: str, worker: WorkerState,
) -> None:
    """将存量 agent 注册到目标 worker 的 config.json。

    从 DB 读取 workspace 信息，调用 worker.client.create_agent() 在该 worker 上
    创建同 agent_id 的 entry。CoPaw 的 create_agent 需支持指定 agent_id。
    """
    from app.models import BusinessWorkspace
    async with async_session_maker() as db:
        ws = await db.scalar(
            select(BusinessWorkspace).where(
                BusinessWorkspace.copaw_agent_id == agent_id,
            )
        )
    if not ws:
        raise RuntimeError(f"Workspace for agent {agent_id} not found in DB")

    workspace_dir = f"/data/workspaces/{ws.org_id}/{ws.id}"
    await worker.client.create_agent(
        agent_id=agent_id,
        name=ws.name or agent_id,
        description=ws.description or "",
        workspace_dir=workspace_dir,
    )
    logger.info(f"Registered agent {agent_id} on worker {worker.url}")


async def _update_db_instance_url(self, agent_id: str, worker_url: str):
    """异步更新 DB 中 workspace 的 copaw_instance_url（Redis→DB 回写）"""
    try:
        async with async_session_maker() as db:
            await db.execute(
                update(BusinessWorkspace)
                .where(BusinessWorkspace.copaw_agent_id == agent_id)
                .values(copaw_instance_url=worker_url)
            )
            await db.commit()
    except Exception as e:
        logger.warning(f"Failed to update DB instance_url for {agent_id}: {e}")
```

> **注意**：CoPaw 的 `POST /api/agents` 当前可能会自动生成 agent_id。若 `create_agent` 不支持外部指定 `agent_id`，需要在 CoPaw 侧做一个小修改：允许请求体传入 `id` 字段，存在则沿用，不存在则自动生成。
