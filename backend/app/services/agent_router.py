"""AgentRouter — 多 CoPaw Worker 池化管理与路由。

池化架构核心组件：
- Worker 池状态管理（内存 + Redis）
- agent→worker 路由（Redis Lua 原子分配）
- 健康检查与故障转移
- 按需扩容与空闲缩容
"""

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import redis.asyncio as aioredis
from sqlalchemy import select, update

from app.config import settings
from app.database import async_session_maker
from app.models.workspace import BusinessWorkspace
from app.services.copaw_client import CoPawApiClient
from app.services.model_sync import sync_all_models_to_copaw

logger = logging.getLogger(__name__)

# ── Redis Lua Scripts ──────────────────────────────────────────────────────

# ASSIGN_WORKER: 原子分配 worker 给 agent（或仅预留位置）
# KEYS[1] = copaw:pool:agent_map   (Hash: agent_id → worker_url)
# KEYS[2] = copaw:pool:workers     (Hash: worker_url → JSON{agent_count, max_agents, status, index})
# KEYS[3] = copaw:pool:fill_target (String: 当前填充目标 worker_url)
# ARGV[1] = agent_id (空字符串 = 仅预留，不写 agent_map)
# ARGV[2] = instance_url_hint (from DB, may be empty)
ASSIGN_WORKER_SCRIPT = """
local agent_id = ARGV[1]
local hint = ARGV[2]
local write_map = (agent_id ~= nil and agent_id ~= '')

-- 1. 亲和性查找（仅当有 agent_id 且 worker 有空位时）
--    如果 agent 已有映射且对应 worker 健康，直接返回，不再重复递增 agent_count。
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

-- 2. DB hint fallback（仅当 hint worker 有空位时）
if write_map and hint ~= '' then
    local existing = redis.call('HGET', KEYS[1], agent_id)
    if existing then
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

-- 4. fill_target 无效，遍历找 index 最小的有空位 worker
local all_workers = redis.call('HGETALL', KEYS[2])
local best_url = nil
local best_index = -1
for i = 1, #all_workers, 2 do
    local url = all_workers[i]
    local info = cjson.decode(all_workers[i+1])
    if info.status == 'healthy' and info.agent_count < info.max_agents then
        if best_index == -1 or info.index < best_index then
            best_index = info.index
            best_url = url
        end
    end
end
if best_url then
    local info_raw = redis.call('HGET', KEYS[2], best_url)
    local info = cjson.decode(info_raw)
    info.agent_count = info.agent_count + 1
    redis.call('HSET', KEYS[2], best_url, cjson.encode(info))
    if write_map then
        redis.call('HSET', KEYS[1], agent_id, best_url)
    end
    redis.call('SET', KEYS[3], best_url)
    if info.agent_count >= info.max_agents then
        redis.call('DEL', KEYS[3])
    end
    return best_url
end

return nil  -- 全满，需要扩容
"""

# RELEASE_RESERVATION: 回退 pick_worker() 的预留位置
# KEYS[1] = copaw:pool:workers
# ARGV[1] = worker_url
RELEASE_RESERVATION_SCRIPT = """
local info_raw = redis.call('HGET', KEYS[1], ARGV[1])
if info_raw then
    local info = cjson.decode(info_raw)
    info.agent_count = math.max(0, info.agent_count - 1)
    redis.call('HSET', KEYS[1], ARGV[1], cjson.encode(info))
    return 1
end
return 0
"""

# DEALLOCATE_AGENT: 原子地从 Redis 释放 agent
# KEYS[1] = copaw:pool:agent_map
# KEYS[2] = copaw:pool:workers
# ARGV[1] = agent_id
DEALLOCATE_AGENT_SCRIPT = """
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
"""

# RELEASE_LOCK: Lua 原子释放分布式锁（owner-safe）
RELEASE_LOCK_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

# RENEW_LEADER: Lua 原子续期 leader 锁
RENEW_LEADER_SCRIPT = """
local current = redis.call('GET', KEYS[1])
if current == ARGV[1] then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
    return 1
end
return 0
"""


@dataclass
class WorkerState:
    """单个 CoPaw worker 的运行状态。"""
    url: str
    client: CoPawApiClient
    index: int                        # worker 序号（用于端口计算和 WORKING_DIR）
    status: str = "healthy"           # healthy / unhealthy / draining / stopped
    last_health_check: float = 0.0
    consecutive_failures: int = 0
    started_at: float = 0.0
    last_activity: float = 0.0


class AgentRouter:
    """多 CoPaw Worker 池化管理与路由。

    所有涉及 agent 计数和 worker 选择的操作通过 Redis Lua 脚本原子完成，
    确保多个 backend worker 进程看到的是同一份一致的状态。
    """

    max_agents_per_worker: int = 10  # 类变量，启动时从配置读取

    def __init__(self, service_secret: str, redis_client: aioredis.Redis):
        self.workers: dict[str, WorkerState] = {}   # url → WorkerState
        self._worker_pids: dict[int, int] = {}      # port → pid（用于进程清理）
        self._async_lock = asyncio.Lock()
        self._worker_id = f"{os.getpid()}_{time.time()}"  # 唯一标识，用于 leader 选举
        self.service_secret = service_secret
        self.redis = redis_client

        # 从 settings 读取配置（pydantic-settings 解析 .env 文件）
        self.pool_size = int(getattr(settings, "COPAW_POOL_SIZE", 5))
        AgentRouter.max_agents_per_worker = int(getattr(settings, "COPAW_MAX_AGENTS_PER_WORKER", 10))
        self.idle_timeout = int(getattr(settings, "COPAW_WORKER_IDLE_TIMEOUT", 900))
        self.base_port = int(getattr(settings, "COPAW_BASE_PORT", 8088))
        self.health_interval = 30
        self.max_failures = 3

    # ── Redis Lua Script Registration ──────────────────────────────────

    async def _assign_worker(self, agent_id: str = "", instance_url_hint: str = "") -> Optional[str]:
        """通过 Lua 脚本原子分配 worker。"""
        # 先读取 fill_target 和当前 worker 状态，用于 debug
        fill_target = await self.redis.get("copaw:pool:fill_target")
        workers_raw = await self.redis.hgetall("copaw:pool:workers")
        workers_debug = {}
        for k, v in workers_raw.items():
            wk = k.decode() if isinstance(k, bytes) else k
            wi = json.loads(v)
            workers_debug[wk] = f"{wi.get('agent_count',0)}/{wi.get('max_agents',0)}"
        ft = fill_target.decode() if isinstance(fill_target, bytes) else fill_target
        logger.info(
            f"_assign_worker: agent_id={agent_id!r}, hint={instance_url_hint!r}, "
            f"fill_target={ft}, workers={workers_debug}"
        )
        result = await self.redis.eval(
            ASSIGN_WORKER_SCRIPT,
            3,
            "copaw:pool:agent_map",
            "copaw:pool:workers",
            "copaw:pool:fill_target",
            agent_id or "",
            instance_url_hint or "",
        )
        res = result.decode() if isinstance(result, bytes) else result
        logger.info(f"_assign_worker result: {res}")
        return result

    async def _release_reservation(self, worker_url: str):
        """回退 pick_worker() 的预留位置。"""
        await self.redis.eval(
            RELEASE_RESERVATION_SCRIPT,
            1,
            "copaw:pool:workers",
            worker_url,
        )

    async def _deallocate_agent(self, agent_id: str) -> Optional[str]:
        """原子地从 Redis 释放 agent，返回旧的 worker URL。"""
        result = await self.redis.eval(
            DEALLOCATE_AGENT_SCRIPT,
            2,
            "copaw:pool:agent_map",
            "copaw:pool:workers",
            agent_id,
        )
        # 清除活动记录
        try:
            await self.redis.hdel("copaw:pool:agent_activity", agent_id)
        except Exception as e:
            logger.warning(f"Failed to clear agent activity: {e}")
        if result:
            old_url = result.decode() if isinstance(result, bytes) else result
            # agent_count 递减后，检查是否需要缩容
            asyncio.create_task(self._check_and_shrink(old_url))
            return old_url
        return None

    # ── Local Worker State Sync ────────────────────────────────────────

    async def _ensure_worker_local(self, url: str) -> Optional[WorkerState]:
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

    # ── Public Routing API ─────────────────────────────────────────────

    async def pick_worker(self) -> WorkerState:
        """通过 Redis 原子选择一个有空位的 worker（预留位置）。

        用于 agent 创建场景：此时 agent_id 尚未生成，不能写入 agent_map。
        如果后续 create_agent 失败，调用方必须调用 release_reservation() 回退。
        """
        logger.info("pick_worker: entering")
        url = await self._assign_worker("", "")
        logger.info(f"pick_worker: Lua returned url={url}")

        if url is None:
            await self._ensure_pool_size()
            url = await self._assign_worker("", "")
            if url is None:
                raise RuntimeError("No available CoPaw workers (all full or unhealthy)")

        url = url.decode() if isinstance(url, bytes) else url
        logger.info(f"pick_worker: resolved url={url}")
        worker = await self._ensure_worker_local(url)
        if worker is None:
            raise RuntimeError(f"Worker {url} info lost from Redis")
        return worker

    async def release_reservation(self, worker_url: str):
        """回退 pick_worker() 的预留位置（create_agent 失败时调用）。"""
        await self._release_reservation(worker_url)

    async def register_agent(self, agent_id: str, worker_url: str):
        """agent 创建成功后，将 agent→worker 映射写入 Redis。

        与 pick_worker() 配合使用。注意：pick_worker 已经递增了 agent_count，
        此处只写入 agent_map 映射。
        """
        await self.redis.hset("copaw:pool:agent_map", agent_id, worker_url)
        await self._record_agent_activity(agent_id)

        info_raw = await self.redis.hget("copaw:pool:workers", worker_url)
        if info_raw:
            info = json.loads(info_raw)
            if info["agent_count"] >= info["max_agents"]:
                asyncio.create_task(self._ensure_pool_size())

    async def route(self, agent_id: str, instance_url_hint: str = None) -> WorkerState:
        """路由：Redis 查找 agent 所在 worker，未命中则委托 route_by_workspace。

        所有 agent 创建/分配统一由 route_by_workspace 处理（有 workspace 级锁），
        route() 只负责快速查找已知 agent，避免重复分配 slot。
        """
        # 1. 查 agent_map，找到且 agent 存在则直接返回
        try:
            url = await self.redis.hget("copaw:pool:agent_map", agent_id)
            if url:
                url = url.decode() if isinstance(url, bytes) else url
                worker = await self._ensure_worker_local(url)
                if worker and worker.status == "healthy":
                    exists = await self._agent_exists_on_worker(agent_id, worker)
                    if exists:
                        worker.last_activity = time.time()
                        await self._record_agent_activity(agent_id)
                        return worker
                    # agent 不存在（可能被 TTL 销毁，或另一个并发请求刚分配了 Lua slot
                    # 但 agent 尚未创建完成）。不直接 deallocate（可能误减正确计数），
                    # 而是委托 route_by_workspace 通过 workspace 级锁去重处理。
                    logger.info(
                        f"agent_map miss: {agent_id} -> {worker.url}, "
                        f"agent not found on worker, delegating to route_by_workspace"
                    )
        except Exception:
            pass

        # 2. instance_url_hint 优化路径：验证 agent 是否在 hint worker 上
        if instance_url_hint:
            worker = await self._ensure_worker_local(instance_url_hint)
            if worker and worker.status == "healthy":
                exists = await self._agent_exists_on_worker(agent_id, worker)
                if exists:
                    await self.redis.hset("copaw:pool:agent_map", agent_id, instance_url_hint)
                    worker.last_activity = time.time()
                    await self._record_agent_activity(agent_id)
                    return worker

        # 3. agent_map 未命中或 agent 不在 worker 上 → 查找对应的 workspace，
        #    委托 route_by_workspace（有 workspace 级锁，能正确处理并发去重）。
        ws_id = await self._find_workspace_by_agent_id(agent_id)
        if ws_id:
            worker, _actual_id = await self.route_by_workspace(ws_id)
            return worker

        # 4. 找不到对应的 workspace → 无法路由
        raise RuntimeError(f"Agent {agent_id} not found in agent_map and no matching workspace")

    async def _find_workspace_by_agent_id(self, agent_id: str) -> Optional[int]:
        """根据 copaw_agent_id 查找对应的 workspace_id。

        用于 route() 回退：agent 被 TTL 销毁后，通过 DB 中的
        copaw_agent_id 找到 workspace，再走 route_by_workspace 重建。
        """
        from app.models.workspace import BusinessWorkspace
        async with async_session_maker() as db:
            r = await db.execute(
                select(BusinessWorkspace.id)
                .where(BusinessWorkspace.copaw_agent_id == agent_id)
            )
            row = r.first()
            return row[0] if row else None

    async def route_by_workspace(
        self, workspace_id: int, agent_id: str = "",
    ) -> tuple["WorkerState", str]:
        """通过 workspace_id 路由到正确的 worker。

        返回 (worker, actual_agent_id)。
        使用 Redis 锁防止同一 workspace 并发路由到不同 worker。
        """
        from app.models.workspace import BusinessWorkspace

        # Per-workspace lock: 防止并发请求将同一 workspace 路由到不同 worker
        lock_key = f"copaw:pool:route_lock:ws-{workspace_id}"
        lock_owner = f"{self._worker_id}:{workspace_id}:{time.time()}"
        for _ in range(20):
            acquired = await self.redis.set(lock_key, lock_owner, nx=True, ex=10)
            if acquired:
                break
            await asyncio.sleep(0.5)
        else:
            logger.warning(
                f"route_lock timeout for ws-{workspace_id}, proceeding without lock"
            )
            acquired = False

        try:
            return await self._route_by_workspace_impl(workspace_id)
        finally:
            # 仅释放自己持有的锁，不删别人的
            if acquired:
                try:
                    await self.redis.eval(
                        RELEASE_LOCK_SCRIPT, 1, lock_key, lock_owner,
                    )
                except Exception:
                    pass

    async def _route_by_workspace_impl(
        self, workspace_id: int,
    ) -> tuple["WorkerState", str]:
        """实际的路由逻辑（由 route_by_workspace 加锁后调用）。"""
        from app.models.workspace import BusinessWorkspace
        async with async_session_maker() as db:
            ws = await db.get(BusinessWorkspace, workspace_id)
        if not ws:
            raise RuntimeError(f"Workspace {workspace_id} not found in DB")

        workspace_dir = f"/data/workspaces/{ws.org_id}/{ws.id}"

        # 1. 尝试 DB 中的 instance_url（仅在旧 worker 上已有该 workspace 的 agent 时才使用）
        if ws.copaw_instance_url:
            worker = await self._ensure_worker_local(ws.copaw_instance_url)
            if worker and worker.status == "healthy":
                # 检查旧 worker 上是否已有该 workspace 的 agent
                has_existing = False
                try:
                    agents_resp = await worker.client._request("GET", "/api/agents")
                    for a in agents_resp.get("agents", []):
                        if a.get("workspace_dir") == workspace_dir:
                            has_existing = True
                            actual_id = a["id"]
                            break
                except Exception as e:
                    logger.warning(f"Failed to check existing agent on {worker.url}: {e}")

                if has_existing:
                    # 旧 worker 上有 agent，直接复用
                    await self.redis.hset("copaw:pool:agent_map", actual_id, worker.url)
                    await self._record_agent_activity(actual_id)
                    if ws.copaw_agent_id != actual_id:
                        await db.execute(
                            update(BusinessWorkspace)
                            .where(BusinessWorkspace.id == ws.id)
                            .values(copaw_agent_id=actual_id, copaw_instance_url=worker.url)
                        )
                        await db.commit()
                    worker.last_activity = time.time()
                    asyncio.create_task(self._ensure_pool_size())
                    return worker, actual_id
                else:
                    # 旧 worker 上没有该 agent（重启后被 _clean_worker_config 清除了）。
                    # 同时清除 copaw_instance_url 和 copaw_agent_id，确保 Lua 分配
                    # 时跳过步骤 1（旧 agent_id 的亲和性查找），走步骤 3 的 fill_target。
                    logger.info(
                        f"Worker {worker.url} has no existing agent for ws {ws.id}, "
                        f"falling back to Lua assignment"
                    )
                    # 先清理 Redis 旧映射（在清空 copaw_agent_id 之前）
                    old_agent_id = ws.copaw_agent_id
                    ws.copaw_instance_url = None
                    ws.copaw_agent_id = None
                    if old_agent_id:
                        await self._deallocate_agent(old_agent_id)

        # 2. DB 无 instance_url 或目标 worker 不可用，用 Lua 分配
        #    alloc_id 始终用 "ws-{id}"，不使用 copaw_agent_id。
        #    copaw_agent_id 是动态变化的，暴露给 Lua 会导致并发请求读到
        #    临时的 agent_map 映射，触发额外的 Lua 分配和计数错误。
        alloc_id = f"ws-{ws.id}"
        url = await self._assign_worker(alloc_id, "")
        if url is None:
            await self._ensure_pool_size()
            url = await self._assign_worker(alloc_id, "")
            if url is None:
                raise RuntimeError("No available CoPaw workers (all full or unhealthy)")

        url = url.decode() if isinstance(url, bytes) else url
        worker = await self._ensure_worker_local(url)
        if worker is None:
            raise RuntimeError(f"Worker {url} info lost from Redis")

        actual_id = await self._find_or_create_agent_on_worker(
            ws, workspace_dir, worker, lua_assigned=True,
        )
        if alloc_id != actual_id:
            # Rename Lua's phantom alloc_id mapping without decrementing count.
            # The slot is consumed by actual_id, so count must stay.
            await self.redis.hdel("copaw:pool:agent_map", alloc_id)
        await self.redis.hset("copaw:pool:agent_map", actual_id, worker.url)
        await self._record_agent_activity(actual_id)
        if ws.copaw_agent_id != actual_id:
            await db.execute(
                update(BusinessWorkspace)
                .where(BusinessWorkspace.id == ws.id)
                .values(copaw_agent_id=actual_id, copaw_instance_url=worker.url)
            )
            await db.commit()
        worker.last_activity = time.time()
        asyncio.create_task(self._ensure_pool_size())
        return worker, actual_id

    async def _find_or_create_agent_on_worker(
        self, ws, workspace_dir: str, worker: WorkerState,
        lua_assigned: bool = False,
    ) -> str:
        """在 worker 上查找 workspace_dir 对应的 agent，找不到就创建。

        Args:
            lua_assigned: 如果为 True，说明 Lua 已经递增了 agent_count，
                          创建新 agent 时不再重复递增。
        """
        agents_resp = await worker.client._request("GET", "/api/agents")
        agents_list = agents_resp.get("agents", [])
        logger.info(
            f"_find_or_create on {worker.url}: ws_id={ws.id}, "
            f"target_dir={workspace_dir}, existing_agents={[a.get('workspace_dir') for a in agents_list]}"
        )
        for a in agents_list:
            if a.get("workspace_dir") == workspace_dir:
                logger.info(f"  -> found existing agent: {a['id']}")
                if lua_assigned:
                    await self._release_reservation(worker.url)
                return a["id"]

        logger.info(f"  -> not found, creating new agent")

        # 不存在，创建新 agent
        result = await worker.client.create_agent(
            name=ws.name or f"ws-{ws.id}",
            description=ws.description or "",
            workspace_dir=workspace_dir,
        )
        auto_id = result["id"]

        # 仅在非 Lua 分配路径下才递增 Redis agent_count
        if not lua_assigned:
            info_raw = await self.redis.hget("copaw:pool:workers", worker.url)
            if info_raw:
                info = json.loads(info_raw)
                info["agent_count"] = info.get("agent_count", 0) + 1
                await self.redis.hset("copaw:pool:workers", worker.url, json.dumps(info))

        # 设置 active model
        if ws.default_model_id:
            try:
                from app.models import ModelEntry, ModelProvider
                async with async_session_maker() as db2:
                    entry = await db2.get(ModelEntry, ws.default_model_id)
                    if entry:
                        provider = await db2.get(ModelProvider, entry.provider_id)
                        if provider:
                            await worker.client.set_active_model(
                                auto_id, provider.provider_key, entry.model_key,
                            )
            except Exception as e:
                logger.warning(f"Failed to set active model for {auto_id}: {e}")

        logger.info(f"Created agent {auto_id} for ws {ws.id} on {worker.url}")
        return auto_id


    async def _record_agent_activity(self, agent_id: str):
        """记录 agent 最后活动时间戳（Redis Hash）。"""
        try:
            await self.redis.hset(
                "copaw:pool:agent_activity", agent_id, str(int(time.time()))
            )
        except Exception as e:
            logger.warning(f"Failed to record agent activity: {e}")

    async def _agent_exists_on_worker(self, agent_id: str, worker: "WorkerState") -> bool:
        """检查 agent 是否存在于 worker 的 config.json。"""
        try:
            resp = await worker.client._request("GET", "/api/agents")
            return any(a["id"] == agent_id for a in resp.get("agents", []))
        except Exception:
            return False

    async def _update_db_instance_url(self, agent_id: str, worker_url: str):
        """异步更新 DB 中 workspace 的 copaw_instance_url。"""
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

    # ── Worker Lifecycle ───────────────────────────────────────────────

    def _clean_worker_config(self, working_dir: str):
        """清空 worker 的 config.json，只保留系统 agent（default + QA）。

        每次启动 worker 前调用，确保从干净的 config.json 开始，
        避免历史 agent 积累导致 config.json 膨胀和启动缓慢。
        """
        config_path = Path(working_dir) / "config.json"
        if not config_path.exists():
            return

        try:
            with open(config_path) as f:
                config = json.load(f)

            profiles = config.get("agents", {}).get("profiles", {})
            system_agents = {"default", "CoPaw_QA_Agent_0.1beta1"}
            to_keep = {k: v for k, v in profiles.items() if k in system_agents}
            removed_count = len(profiles) - len(to_keep)

            if removed_count > 0:
                config["agents"]["profiles"] = to_keep
                with open(config_path, "w") as f:
                    json.dump(config, f, indent=2, ensure_ascii=False)
                logger.info(
                    f"Cleaned {working_dir}/config.json: "
                    f"removed {removed_count} stale agents, "
                    f"kept {len(to_keep)} system agents"
                )
        except Exception as e:
            logger.warning(f"Failed to clean worker config at {working_dir}: {e}")

    async def _start_worker(self, port: int, index: int) -> WorkerState:
        """启动单个 CoPaw worker 进程。"""
        working_dir = f"/root/.copaw_instance_{index}"
        os.makedirs(working_dir, exist_ok=True)

        # 启动前清空 config.json（只保留 default + QA agent）
        self._clean_worker_config(working_dir)

        # 启动前清理残留进程
        await self._kill_port(port)

        env = os.environ.copy()
        env["COPAW_PORT"] = str(port)
        env["COPAW_WORKING_DIR"] = working_dir
        backend_port = str(settings.PORT_BACKEND)
        env["BACKEND_PORT"] = backend_port
        env["COPAW_LOOPBACK_API_BASE"] = f"http://127.0.0.1:{backend_port}/api/v1/internal/copaw-route"
        env["COPAW_LLM_MAX_CONCURRENT"] = str(
            int(os.getenv("COPAW_LLM_MAX_CONCURRENT_PER_WORKER", "3"))
        )
        # 统一日志到 CoPaw/logs/ 目录
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        )
        copaw_log_dir = os.path.join(project_root, "CoPaw", "logs")
        os.makedirs(copaw_log_dir, exist_ok=True)
        env["COPAW_LOG_FILE"] = os.path.join(copaw_log_dir, f"copaw_{port}.log")

        # 使用 CoPaw venv 中的 Python
        copaw_python = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "CoPaw", "venv", "bin", "python",
        )
        # Fallback: 如果相对路径不存在，使用绝对路径
        if not os.path.exists(copaw_python):
            copaw_python = "/root/cowork-sundray/CoPaw/venv/bin/python"

        proc = await asyncio.create_subprocess_exec(
            copaw_python,
            "-m", "copaw", "app",
            "--host", "127.0.0.1", "--port", str(port),
            env=env,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )

        self._worker_pids[port] = proc.pid

        url = f"http://127.0.0.1:{port}"
        await self._wait_for_ready(url, timeout=60)

        client = CoPawApiClient(url, self.service_secret)
        worker = WorkerState(
            url=url, client=client,
            index=index, started_at=time.time(),
        )

        return worker

    async def _sync_models_to_all_workers(self):
        """同步模型到所有已注册的 worker（启动时调用一次）。"""
        for url, worker in list(self.workers.items()):
            try:
                async with async_session_maker() as db:
                    await sync_all_models_to_copaw(db, worker.client)
            except Exception as e:
                logger.warning(f"Model sync to {url} failed: {e}")

    async def _kill_port(self, port: int):
        """清理占用指定端口的残留进程。"""
        try:
            proc = await asyncio.create_subprocess_exec(
                "fuser", f"{port}/tcp",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            if proc.returncode != 0:
                return  # 端口未被占用

            pid = stdout.decode().strip().lstrip()
            if not pid:
                return

            for single_pid in pid.split():
                single_pid = single_pid.strip()
                if not single_pid:
                    continue
                # 先尝试优雅关闭
                await asyncio.create_subprocess_exec("kill", single_pid)
                await asyncio.sleep(1)
                # 如果还没停，强制杀
                try:
                    await asyncio.create_subprocess_exec("kill", "-0", single_pid)
                    await asyncio.create_subprocess_exec("kill", "-9", single_pid)
                    await asyncio.sleep(0.5)
                except Exception:
                    pass
                logger.info(f"Killed process {single_pid} on port {port}")
        except Exception as e:
            logger.warning(f"Failed to clean port {port}: {e}")

    async def _wait_for_ready(self, url: str, timeout: int = 180):
        """等待 CoPaw worker 就绪。"""
        client = CoPawApiClient(url, self.service_secret)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                await client._request("GET", "/api/version")
                await client.close()
                return
            except Exception:
                await asyncio.sleep(1)
        await client.close()
        raise RuntimeError(f"CoPaw worker at {url} did not become ready within {timeout}s")

    async def _register_worker_in_redis(self, worker: WorkerState):
        """首次把新 worker 注册进 Redis。"""
        info = {
            "agent_count": 0,
            "max_agents": self.max_agents_per_worker,
            "status": worker.status,
            "index": worker.index,
        }
        await self.redis.hset("copaw:pool:workers", worker.url, json.dumps(info))

    async def _sync_worker_status_to_redis(self, worker: WorkerState):
        """健康检查后仅同步状态字段，保留 Redis 里权威的 agent_count。"""
        # Skip if worker was intentionally destroyed (prevents race re-registration)
        try:
            if await self.redis.sismember(self.DESTROYED_WORKERS_KEY, worker.url):
                return
        except Exception:
            pass
        info_raw = await self.redis.hget("copaw:pool:workers", worker.url)
        if not info_raw:
            await self._register_worker_in_redis(worker)
            return
        info = json.loads(info_raw)
        info["status"] = worker.status
        info["max_agents"] = self.max_agents_per_worker
        info["index"] = worker.index
        await self.redis.hset("copaw:pool:workers", worker.url, json.dumps(info))

    # ── Expansion ──────────────────────────────────────────────────────

    EXPAND_LOCK_KEY = "copaw:pool:expanding"
    EXPAND_LOCK_TTL = 60
    SHRINK_LOCK_KEY = "copaw:pool:shrinking"
    SHRINK_LOCK_TTL = 30  # 最坏情况：销毁多个 worker 串行约 2s/个，留足余量

    async def _ensure_pool_size(self):
        """确保空 Pool Worker 数量 >= pool_size，不足则异步创建。

        空 Pool = agent_count == 0 且 healthy 的 worker。
        使用 Redis SETNX 锁防止跨进程重复扩容。
        """
        acquired = await self.redis.set(
            self.EXPAND_LOCK_KEY, self._worker_id, nx=True, ex=self.EXPAND_LOCK_TTL,
        )
        if not acquired:
            return

        try:
            worker_data = await self.redis.hgetall("copaw:pool:workers")

            # 统计空 Pool 数量（agent_count == 0 的 healthy worker）
            empty_count = 0
            for info_bytes in worker_data.values():
                info = json.loads(info_bytes)
                if info["status"] == "healthy" and info["agent_count"] == 0:
                    empty_count += 1

            deficit = self.pool_size - empty_count
            if deficit <= 0:
                return

            logger.info(
                f"Pool deficit: {deficit} (empty={empty_count}, target={self.pool_size}), "
                f"creating {deficit} empty worker(s)"
            )
            for _ in range(deficit):
                try:
                    await self._expand_one()
                except Exception as e:
                    logger.error(f"Failed to expand worker: {e}")
                    break
        finally:
            await self.redis.eval(
                RELEASE_LOCK_SCRIPT, 1, self.EXPAND_LOCK_KEY, self._worker_id,
            )

    async def _expand_one(self):
        """启动一个新 worker 并加入池。"""
        # 二次检查：确认仍然需要扩容
        worker_data = await self.redis.hgetall("copaw:pool:workers")
        used_indices = set()
        empty_count = 0
        for info_bytes in worker_data.values():
            info = json.loads(info_bytes)
            used_indices.add(info.get("index", -1))
            if info["status"] == "healthy" and info["agent_count"] == 0:
                empty_count += 1
        if empty_count >= self.pool_size:
            logger.info(f"_expand_one skipped: empty_pool={empty_count} >= pool_size={self.pool_size}")
            return
        async with self._async_lock:
            used_indices |= {w.index for w in self.workers.values()}
        next_index = 0
        while next_index in used_indices:
            next_index += 1
        next_port = self.base_port + next_index

        new_worker = await self._start_worker(next_port, next_index)

        try:
            await self._register_worker_in_redis(new_worker)
            # 如果这个 worker 之前被 TTL 缩容故意销毁过，清除 destroyed 标记
            # 让后续 failover 机制能够正常工作
            try:
                await self.redis.srem(self.DESTROYED_WORKERS_KEY, new_worker.url)
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Failed to register worker in Redis, rolling back: {e}")
            await self._kill_port(next_port)
            raise

        async with self._async_lock:
            self.workers[new_worker.url] = new_worker
        logger.info(f"Pool expanded: {new_worker.url} (index={next_index})")

    # ── Shrink ─────────────────────────────────────────────────────────

    DESTROYED_WORKERS_KEY = "copaw:pool:destroyed_workers"  # Redis Set

    async def _destroy_worker(self, url: str):
        """销毁单个 worker。"""
        worker = self.workers.get(url)
        if not worker:
            # Worker 不在本地字典中（可能已被其他路径移除），但仍需清理 Redis
            # 和重新计算 fill_target，防止残留空 worker 堆积。
            logger.warning(f"Worker {url} not in self.workers, cleaning up Redis only")
            try:
                await self.redis.sadd(self.DESTROYED_WORKERS_KEY, url)
                await self.redis.expire(self.DESTROYED_WORKERS_KEY, 300)
            except Exception:
                pass
            await self.redis.hdel("copaw:pool:workers", url)
            await self._recalculate_fill_target()
            logger.info(f"Worker {url} cleaned up from Redis (not in self.workers)")
            return
        # 先标记为"故意销毁"（TTL 5分钟），防止后续健康检查触发 failover
        try:
            await self.redis.sadd(self.DESTROYED_WORKERS_KEY, url)
            await self.redis.expire(self.DESTROYED_WORKERS_KEY, 300)
        except Exception:
            pass
        worker.status = "draining"
        await asyncio.sleep(1)
        await worker.client.close()
        port = int(url.split(":")[-1])
        await self._kill_port(port)
        async with self._async_lock:
            del self.workers[url]
        await self.redis.hdel("copaw:pool:workers", url)
        await self._recalculate_fill_target()
        logger.info(f"Worker {url} destroyed")

    async def _check_and_shrink(self, trigger_url: str):
        """在 agent_count 变化后即时判断是否需要缩容。

        仅当 agent_count 归零、worker 重新变回空 Pool 时触发：
        如果空 Pool 数 > pool_size，立即销毁多余的空 worker。
        使用 Redis 锁防止并发缩容导致过度销毁。
        """
        logger.info(f"_check_and_shrink called for {trigger_url}")
        info_raw = await self.redis.hget("copaw:pool:workers", trigger_url)
        if not info_raw:
            logger.info(f"_check_and_shrink({trigger_url}): not in Redis, skipping")
            return
        info = json.loads(info_raw)
        logger.info(
            f"_check_and_shrink({trigger_url}): agent_count={info['agent_count']}, "
            f"status={info['status']}"
        )
        if info["agent_count"] > 0 or info["status"] != "healthy":
            logger.info(
                f"_check_and_shrink({trigger_url}): not empty or unhealthy, skipping"
            )
            return

        acquired = await self.redis.set(
            self.SHRINK_LOCK_KEY, self._worker_id, nx=True, ex=self.SHRINK_LOCK_TTL,
        )
        if not acquired:
            return

        try:
            worker_data = await self.redis.hgetall("copaw:pool:workers")
            empty_workers = []
            for url_bytes, info_bytes in worker_data.items():
                url = url_bytes.decode() if isinstance(url_bytes, bytes) else url_bytes
                winfo = json.loads(info_bytes)
                if winfo["status"] == "healthy" and winfo["agent_count"] == 0:
                    empty_workers.append((winfo.get("index", 0), url))

            empty_count = len(empty_workers)
            logger.info(
                f"_check_and_shrink({trigger_url}): empty_count={empty_count}, "
                f"pool_size={self.pool_size}"
            )
            if empty_count <= self.pool_size:
                logger.info(f"_check_and_shrink({trigger_url}): empty_count <= pool_size, skipping")
                return

            # 销毁多余的空 worker（优先高 index），不只是 trigger
            empty_workers.sort(reverse=True)
            to_destroy = empty_count - self.pool_size
            for _, destroy_url in empty_workers[:to_destroy]:
                logger.info(
                    f"Shrinking: empty_pool={empty_count} > pool_size={self.pool_size}, "
                    f"destroying {destroy_url}"
                )
                await self._destroy_worker(destroy_url)
        finally:
            await self.redis.eval(
                RELEASE_LOCK_SCRIPT, 1, self.SHRINK_LOCK_KEY, self._worker_id,
            )

    # ── Health Check & Failover ────────────────────────────────────────

    async def _health_check_loop(self):
        """定期健康检查。"""
        while True:
            await asyncio.sleep(self.health_interval)
            for url, worker in list(self.workers.items()):
                if worker.status == "draining":
                    continue
                was_unhealthy = worker.status == "unhealthy"
                try:
                    await worker.client._request("GET", "/api/version")
                    worker.status = "healthy"
                    worker.consecutive_failures = 0
                    if was_unhealthy:
                        logger.info(f"Worker {url} recovered from unhealthy")
                except Exception:
                    worker.consecutive_failures += 1
                    if worker.consecutive_failures >= self.max_failures:
                        worker.status = "unhealthy"
                        asyncio.create_task(self._failover_worker(url))
                worker.last_health_check = time.time()
                await self._sync_worker_status_to_redis(worker)

            # 兜底：清理 Redis 中多余的空 worker
            await self._cleanup_excess_empty_workers()

            # 回收空闲 agent（统一 TTL：agent + sandbox 一起清理）
            await self._reap_idle_agents()

    async def _reap_idle_agents(self):
        """回收空闲超过 idle_timeout 的 agent（含 sandbox）。

        统一 TTL 机制：backend leader 扫描 agent_activity，
        对超时 agent 调用 CoPaw DELETE（触发 workspace.stop → runner.stop
        → _destroy_sandbox），然后释放 Redis slot。
        """
        try:
            activity_data = await self.redis.hgetall(
                "copaw:pool:agent_activity"
            )
        except Exception as e:
            logger.warning(f"_reap_idle_agents: failed to read activity: {e}")
            return

        if not activity_data:
            return

        now = int(time.time())
        reaped = 0
        errors = 0

        for agent_id_raw, ts_raw in activity_data.items():
            agent_id = (
                agent_id_raw.decode()
                if isinstance(agent_id_raw, bytes)
                else agent_id_raw
            )
            if agent_id == "default":
                continue

            try:
                last_ts = int(ts_raw)
            except (ValueError, TypeError):
                continue

            idle = now - last_ts
            if idle < self.idle_timeout:
                continue

            try:
                worker_url_raw = await self.redis.hget(
                    "copaw:pool:agent_map", agent_id
                )
                if worker_url_raw:
                    worker_url = (
                        worker_url_raw.decode()
                        if isinstance(worker_url_raw, bytes)
                        else worker_url_raw
                    )
                    worker = await self._ensure_worker_local(worker_url)
                    if worker and worker.status == "healthy":
                        try:
                            await worker.client._request(
                                "DELETE", f"/api/agents/{agent_id}"
                            )
                        except Exception:
                            pass

                old_url = await self._deallocate_agent(agent_id)
                reaped += 1
                logger.info(
                    f"Reaped idle agent {agent_id} "
                    f"(idle {idle}s, from {old_url or 'orphan'})"
                )
            except Exception as e:
                errors += 1
                logger.warning(
                    f"_reap_idle_agents: failed for {agent_id}: {e}"
                )

        if reaped or errors:
            logger.info(
                f"_reap_idle_agents: scanned={len(activity_data)}, "
                f"reaped={reaped}, errors={errors}"
            )

    async def _cleanup_excess_empty_workers(self):
        """兜底清理：Redis 中空 worker 数 > pool_size 时销毁多余的（优先高 index）。"""
        try:
            # 与 _check_and_shrink 共用同一把锁，避免并发过度缩容
            acquired = await self.redis.set(
                self.SHRINK_LOCK_KEY, self._worker_id, nx=True, ex=self.SHRINK_LOCK_TTL,
            )
            if not acquired:
                return

            try:
                worker_data = await self.redis.hgetall("copaw:pool:workers")
                empty_workers = []
                for url_bytes, info_bytes in worker_data.items():
                    url = url_bytes.decode() if isinstance(url_bytes, bytes) else url_bytes
                    info = json.loads(info_bytes)
                    if info["status"] == "healthy" and info["agent_count"] == 0:
                        empty_workers.append((info.get("index", 0), url))

                excess = len(empty_workers) - self.pool_size
                if excess <= 0:
                    return

                empty_workers.sort(reverse=True)
                for _, url in empty_workers[:excess]:
                    logger.info(
                        f"Cleanup excess empty worker: {url} "
                        f"(empty={len(empty_workers)}, pool_size={self.pool_size})"
                    )
                    await self._destroy_worker(url)
            finally:
                await self.redis.eval(
                    RELEASE_LOCK_SCRIPT, 1, self.SHRINK_LOCK_KEY, self._worker_id,
                )
        except Exception as e:
            logger.warning(f"_cleanup_excess_empty_workers failed: {e}")

    async def _reconcile_worker_agent_count(self, worker_url: str):
        """Failover 后对账：将 Redis agent_count 重置为 worker 上的实际值。"""
        worker = self.workers.get(worker_url)
        if not worker:
            return

        actual_ids = set()
        try:
            resp = await worker.client._request("GET", "/api/agents")
            for a in resp.get("agents", []):
                aid = a.get("id")
                if aid and aid not in ("default",):
                    actual_ids.add(aid)
        except Exception as e:
            logger.warning(
                f"Reconcile: failed to query agents on {worker_url}: {e}"
            )
            actual_ids = set()

        all_mappings = await self.redis.hgetall("copaw:pool:agent_map")
        stale_ids = []
        for aid_b, url_b in all_mappings.items():
            aid = aid_b.decode() if isinstance(aid_b, bytes) else aid_b
            url = url_b.decode() if isinstance(url_b, bytes) else url_b
            if url == worker_url and aid not in actual_ids:
                stale_ids.append(aid)

        for aid in stale_ids:
            await self.redis.hdel("copaw:pool:agent_map", aid)
            await self.redis.hdel("copaw:pool:agent_activity", aid)
            logger.info(
                f"Reconcile: removed stale mapping {aid} -> {worker_url}"
            )

        info_raw = await self.redis.hget("copaw:pool:workers", worker_url)
        if info_raw:
            info = json.loads(info_raw)
            old_count = info.get("agent_count", 0)
            new_count = len(actual_ids)
            if old_count != new_count:
                info["agent_count"] = new_count
                await self.redis.hset(
                    "copaw:pool:workers", worker_url, json.dumps(info),
                )
                logger.info(
                    f"Reconcile: {worker_url} agent_count "
                    f"{old_count} -> {new_count}"
                )

    async def _failover_worker(self, dead_url: str):
        """Worker 不健康时，尝试在原端口重启。"""
        dead = self.workers.get(dead_url)
        if not dead:
            return
        # Check destroyed_workers set (intentionally shrunk workers)
        try:
            is_destroyed = await self.redis.sismember(self.DESTROYED_WORKERS_KEY, dead_url)
            logger.info(
                f"_failover_worker check: {dead_url}, "
                f"destroyed_set={is_destroyed}"
            )
            if is_destroyed:
                logger.info(f"Skipping failover for {dead_url}: worker was intentionally destroyed")
                async with self._async_lock:
                    self.workers.pop(dead_url, None)
                return
        except Exception as e:
            logger.warning(f"Failed to check destroyed_workers set: {e}")
        # Check Redis: if worker was removed, skip failover
        info_raw = await self.redis.hget("copaw:pool:workers", dead_url)
        if not info_raw:
            logger.info(f"Skipping failover for {dead_url}: worker was removed from Redis")
            async with self._async_lock:
                self.workers.pop(dead_url, None)
            return
        # Only failover pool workers (index < pool_size)
        if dead.index >= self.pool_size:
            logger.warning(f"Skipping failover for non-pool worker {dead_url} (index={dead.index})")
            async with self._async_lock:
                self.workers.pop(dead_url, None)
            await self.redis.hdel("copaw:pool:workers", dead_url)
            return
        info = json.loads(info_raw)
        agent_count = info.get("agent_count", 0)
        logger.critical(f"Worker {dead_url} down, {agent_count} agents affected")

        try:
            new_worker = await self._start_worker(
                self.base_port + dead.index, dead.index,
            )
            async with self._async_lock:
                self.workers[dead_url] = new_worker
            await self._sync_worker_status_to_redis(new_worker)
            await self._reconcile_worker_agent_count(dead_url)
            logger.info(f"Worker {dead_url} restarted successfully")
        except Exception as e:
            logger.critical(
                f"Worker {dead_url} restart failed, manual intervention needed: {e}",
            )
            async with self._async_lock:
                self.workers.pop(dead_url, None)
            await self.redis.hdel("copaw:pool:workers", dead_url)
            await self._ensure_pool_size()

    # ── Leader Election ────────────────────────────────────────────────

    BG_TASK_LOCK_KEY = "copaw:pool:bg_tasks_leader"
    BG_TASK_LOCK_TTL = 60

    async def _try_become_leader(self) -> bool:
        """尝试成为后台任务 leader。"""
        return await self.redis.set(
            self.BG_TASK_LOCK_KEY, self._worker_id, nx=True, ex=self.BG_TASK_LOCK_TTL
        )

    async def _renew_leadership(self) -> bool:
        """原子续期 leader 锁。"""
        result = await self.redis.eval(
            RENEW_LEADER_SCRIPT, 1, self.BG_TASK_LOCK_KEY,
            self._worker_id, str(self.BG_TASK_LOCK_TTL),
        )
        return result == 1

    async def _bg_leader_loop(self):
        """每个 backend worker 都运行此循环，竞争成为 leader。"""
        while True:
            is_leader = await self._try_become_leader()
            if is_leader:
                logger.info("Became bg task leader, starting health check & shrink loops")
                try:
                    await asyncio.gather(
                        self._health_check_loop(),
                        self._leadership_renewal_loop(),
                    )
                except Exception as e:
                    logger.error(f"Leader loop failed: {e}")
                    await self.redis.eval(
                        RELEASE_LOCK_SCRIPT,
                        1, self.BG_TASK_LOCK_KEY, self._worker_id,
                    )
            else:
                await asyncio.sleep(self.BG_TASK_LOCK_TTL // 2)

    async def _leadership_renewal_loop(self):
        """定期续期 leader 锁。"""
        while True:
            await asyncio.sleep(self.BG_TASK_LOCK_TTL // 3)
            if not await self._renew_leadership():
                raise RuntimeError("Lost leadership")

    async def _recalculate_fill_target(self):
        """找到第一个未满的 worker 作为填充目标。"""
        worker_data = await self.redis.hgetall("copaw:pool:workers")
        candidates = []
        for wurl_bytes, info_bytes in worker_data.items():
            worker_url = wurl_bytes.decode() if isinstance(wurl_bytes, bytes) else wurl_bytes
            info = json.loads(info_bytes)
            if info["status"] == "healthy" and info["agent_count"] < info["max_agents"]:
                candidates.append((info.get("index", 0), worker_url))
        if candidates:
            candidates.sort()
            await self.redis.set("copaw:pool:fill_target", candidates[0][1])
            return
        await self.redis.delete("copaw:pool:fill_target")
        await self._ensure_pool_size()

    # ── Helpers ────────────────────────────────────────────────────────

    def healthy_workers(self) -> list[WorkerState]:
        """返回所有 healthy 状态的 worker。"""
        return [w for w in self.workers.values() if w.status == "healthy"]
