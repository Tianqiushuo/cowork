import json
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.database import get_db
from app.deps import require_admin, Principal
from app.models import User, BusinessWorkspace, PlazaTemplate, Session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["admin-dashboard"])


@router.get("/overview")
async def dashboard_overview(
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    org_id = principal.org_id
    total_users = await db.scalar(
        select(func.count()).where(User.org_id == org_id, User.status == 'active')
    )
    total_templates = await db.scalar(
        select(func.count()).where(
            PlazaTemplate.org_id == org_id, PlazaTemplate.status == 'published',
        )
    )
    total_workspaces = await db.scalar(
        select(func.count()).where(
            BusinessWorkspace.org_id == org_id,
            BusinessWorkspace.status == 'active',
        )
    )
    total_sessions = await db.scalar(
        select(func.count())
        .select_from(Session)
        .join(
            BusinessWorkspace,
            Session.workspace_id == BusinessWorkspace.id,
        )
        .where(BusinessWorkspace.org_id == org_id)
    )

    # --- 活跃用户（北京时间过去 24h 内登录）---
    # last_login_at 存的是 UTC，比较时用 UTC 减去 (24 - 8)h
    # 等价于北京时间 now - 24h
    utc_24h_ago = datetime.utcnow() - timedelta(hours=24)
    recent_users_result = await db.execute(
        select(User.id, User.user_code, User.name)
        .where(
            User.org_id == org_id,
            User.status == 'active',
            User.last_login_at >= utc_24h_ago,
        )
        .order_by(User.last_login_at.desc())
    )
    recent_user_list = [
        {"id": uid, "user_code": ucode, "name": uname}
        for uid, ucode, uname in recent_users_result.all()
    ]

    # --- CoPaw pool 状态 ---
    pool_size = 0
    workers = []
    worker_agent_details = {}
    agent_router = getattr(request.app.state, "agent_router", None)
    if agent_router:
        pool_size = agent_router.pool_size
        redis_client = agent_router.redis
        worker_data = await redis_client.hgetall("copaw:pool:workers")
        for wurl_bytes, info_bytes in worker_data.items():
            wurl = (
                wurl_bytes.decode()
                if isinstance(wurl_bytes, bytes)
                else wurl_bytes
            )
            info = json.loads(info_bytes)
            workers.append({
                "url": wurl,
                "status": info.get("status", "unknown"),
                "agent_count": 0,
                "max_agents": info.get("max_agents", 0),
                "index": info.get("index", 0),
                "last_health_check": info.get("last_health_check", 0),
                "consecutive_failures": info.get("consecutive_failures", 0),
            })
        workers.sort(key=lambda w: w["index"])

        # 构建 workspace_id → (name, user_id) 映射
        all_ws = await db.execute(
            select(BusinessWorkspace.id, BusinessWorkspace.name, BusinessWorkspace.user_id)
            .where(BusinessWorkspace.status == "active")
        )
        ws_info_map = {
            str(wid): (wname or f"ws-{wid}", wuid)
            for wid, wname, wuid in all_ws.all()
        }
        logger.info(f"ws_info_map keys: {list(ws_info_map.keys())[:20]}")

        # 查询各 worker 实际存在的 agent
        worker_agents: dict[str, list[dict]] = {w["url"]: [] for w in workers}
        online_user_ids: set[int] = set()
        for worker_url in worker_agents:
            worker = agent_router.workers.get(worker_url)
            if not worker:
                logger.warning(f"Worker {worker_url} not in agent_router.workers")
                continue
            try:
                resp = await worker.client._request("GET", "/api/agents")
                logger.info(f"Worker {worker_url}: {len(resp.get('agents', []))} agents, "
                            f"dirs={[a.get('workspace_dir', '') for a in resp.get('agents', [])]}")
                for agent_info in resp.get("agents", []):
                    aid = agent_info["id"]
                    ws_dir = agent_info.get("workspace_dir", "")
                    parts = ws_dir.rstrip("/").split("/")
                    ws_id = parts[-1] if parts else ""
                    info = ws_info_map.get(ws_id)
                    if info:
                        ws_name, ws_user_id = info
                        online_user_ids.add(ws_user_id)
                        worker_agents[worker_url].append({
                            "id": aid, "name": ws_name,
                        })
                    else:
                        logger.warning(
                            f"Agent {aid} ws_id={ws_id!r} not in ws_info_map, "
                            f"ws_dir={ws_dir!r}"
                        )
            except Exception as e:
                logger.warning(f"Failed to query agents on {worker_url}: {e}")

        worker_agent_details = worker_agents
        for w in workers:
            w["agent_count"] = len(worker_agents.get(w["url"], []))

        # 在线用户详情（有 agent 在任一 worker 上的用户）
        if online_user_ids:
            online_users_result = await db.execute(
                select(User.id, User.user_code, User.name)
                .where(User.id.in_(online_user_ids))
            )
            online_user_list = [
                {"id": uid, "user_code": ucode, "name": uname}
                for uid, ucode, uname in online_users_result.all()
            ]
        else:
            online_user_list = []

    # --- 用户 → 工作区分布 + 会话数 ---
    ws_subq = (
        select(
            BusinessWorkspace.user_id,
            func.count(BusinessWorkspace.id).label("ws_count"),
        )
        .where(
            BusinessWorkspace.org_id == org_id,
            BusinessWorkspace.status == 'active',
        )
        .group_by(BusinessWorkspace.user_id)
        .subquery()
    )
    sess_subq = (
        select(
            BusinessWorkspace.user_id,
            func.count(Session.id).label("sess_count"),
        )
        .join(Session, Session.workspace_id == BusinessWorkspace.id)
        .where(BusinessWorkspace.org_id == org_id)
        .group_by(BusinessWorkspace.user_id)
        .subquery()
    )
    ws_dist_result = await db.execute(
        select(
            User.id,
            User.user_code,
            User.name,
            func.coalesce(ws_subq.c.ws_count, 0),
            func.coalesce(sess_subq.c.sess_count, 0),
        )
        .join(ws_subq, ws_subq.c.user_id == User.id)
        .outerjoin(sess_subq, sess_subq.c.user_id == User.id)
        .where(User.org_id == org_id)
        .order_by(func.coalesce(sess_subq.c.sess_count, 0).desc())
    )
    user_workspace_list = [
        {
            "user_id": uid,
            "user_code": ucode,
            "name": uname,
            "count": ws_cnt,
            "session_count": sess_cnt,
        }
        for uid, ucode, uname, ws_cnt, sess_cnt in ws_dist_result.all()
    ]

    # --- 按渠道统计会话 ---
    session_ch_result = await db.execute(
        select(Session.session_source_type, func.count())
        .join(
            BusinessWorkspace,
            Session.workspace_id == BusinessWorkspace.id,
        )
        .where(BusinessWorkspace.org_id == org_id)
        .group_by(Session.session_source_type)
    )
    session_by_channel = {k: v for k, v in session_ch_result.all()}

    return {
        "total_users": total_users or 0,
        "total_templates": total_templates or 0,
        "total_workspaces": total_workspaces or 0,
        "total_sessions": total_sessions or 0,
        "online_users": len(online_user_list),
        "online_user_list": online_user_list,
        "recent_users": recent_user_list,
        "recent_user_count": len(recent_user_list),
        "pool_size": pool_size,
        "workers": workers,
        "worker_agent_details": worker_agent_details,
        "user_workspace_list": user_workspace_list,
        "session_by_channel": session_by_channel,
    }
