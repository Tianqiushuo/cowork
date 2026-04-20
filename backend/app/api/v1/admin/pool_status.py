import json
from fastapi import APIRouter, Depends, Request
from app.deps import require_admin

router = APIRouter(tags=["admin-pool"])


@router.get("/copaw-pool-status")
async def copaw_pool_status(request: Request, _=Depends(require_admin)):
    """CoPaw worker 池状态（管理端点）"""
    agent_router = request.app.state.agent_router
    redis = agent_router.redis

    worker_data = await redis.hgetall("copaw:pool:workers")
    redis_info = {}
    for url_bytes, info_bytes in worker_data.items():
        url = url_bytes.decode() if isinstance(url_bytes, bytes) else url_bytes
        redis_info[url] = json.loads(info_bytes)

    workers = []
    total_agents = 0
    for url, w in agent_router.workers.items():
        info = redis_info.get(url, {})
        agent_count = info.get("agent_count", 0)
        max_agents = info.get("max_agents", agent_router.max_agents_per_worker)
        total_agents += agent_count
        workers.append({
            "url": url,
            "status": w.status,
            "agents": agent_count,
            "full": agent_count >= max_agents,
            "last_health_check": w.last_health_check,
            "consecutive_failures": w.consecutive_failures,
            "started_at": w.started_at,
        })

    return {
        "pool_size": agent_router.pool_size,
        "max_agents_per_worker": agent_router.max_agents_per_worker,
        "workers": workers,
        "total_agents": total_agents,
    }
