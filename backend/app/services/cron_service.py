import secrets
import subprocess
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models import ScheduledTask, ScheduledTaskLog, BusinessWorkspace, Session
from app.core.exceptions import NotFoundException

logger = logging.getLogger(__name__)

CST = timezone(timedelta(hours=8))


def generate_trigger_token() -> str:
    """生成随机触发 token"""
    return secrets.token_urlsafe(48)


def generate_cron_expr(schedule_type: str, schedule_config: dict) -> str:
    """从调度配置生成 cron 表达式"""
    if schedule_type == 'once':
        # 单次任务：解析 datetime（UTC），转为本地时间后生成 cron
        dt = datetime.fromisoformat(schedule_config['datetime'])
        if dt.tzinfo is not None:
            dt = dt.astimezone(CST).replace(tzinfo=None)
        return f"{dt.minute} {dt.hour} {dt.day} {dt.month} *"

    elif schedule_type == 'daily':
        # 每天：time + weekdays
        time_str = schedule_config['time']  # "09:30"
        hour, minute = time_str.split(':')
        weekdays = schedule_config.get('weekdays', [1, 2, 3, 4, 5])
        weekday_str = ','.join(str(w) for w in weekdays)
        return f"{minute} {hour} * * {weekday_str}"

    elif schedule_type == 'interval':
        # 按间隔：每 N 小时 + weekdays
        interval_hours = schedule_config['interval_hours']
        weekdays = schedule_config.get('weekdays', [1, 2, 3, 4, 5])
        weekday_str = ','.join(str(w) for w in weekdays)
        return f"0 */{interval_hours} * * {weekday_str}"

    elif schedule_type == 'weekly':
        time_str = schedule_config['time']
        hour, minute = time_str.split(':')
        weekday = schedule_config['weekday']  # 1-7 ISO
        return f"{minute} {hour} * * {weekday}"

    elif schedule_type == 'monthly':
        time_str = schedule_config['time']
        hour, minute = time_str.split(':')
        day_option = schedule_config['day_option']
        if day_option == 'first':
            return f"{minute} {hour} 1 * *"
        elif day_option == 'mid':
            return f"{minute} {hour} 15 * *"
        elif day_option == 'last':
            return f"{minute} {hour} 28-31 * *"
        raise ValueError(f"Unknown day_option: {day_option}")

    raise ValueError(f"Unknown schedule_type: {schedule_type}")


def calculate_next_run(schedule_type: str, schedule_config: dict) -> Optional[datetime]:
    """计算下次执行时间"""
    now = datetime.now()

    if schedule_type == 'once':
        dt = datetime.fromisoformat(schedule_config['datetime'])
        # UTC → 本地时间（naive），与 datetime.now() 比较
        if dt.tzinfo is not None:
            dt = dt.astimezone(CST).replace(tzinfo=None)
        return dt if dt > now else None

    elif schedule_type == 'daily':
        time_str = schedule_config['time']
        hour, minute = map(int, time_str.split(':'))
        weekdays = schedule_config.get('weekdays', [1, 2, 3, 4, 5])

        # 从今天开始找下一个符合条件的日期
        for i in range(8):
            candidate = now + timedelta(days=i)
            if candidate.isoweekday() in weekdays:
                next_dt = candidate.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if next_dt > now:
                    return next_dt
        return None

    elif schedule_type == 'interval':
        interval_hours = int(schedule_config['interval_hours'])
        weekdays = schedule_config.get('weekdays', [1, 2, 3, 4, 5])

        # 从下一个整点开始
        next_dt = (now + timedelta(hours=interval_hours)).replace(minute=0, second=0, microsecond=0)
        # 找到下一个符合星期的时间
        for i in range(7):
            candidate = next_dt + timedelta(days=i)
            if candidate.isoweekday() in weekdays:
                return candidate
        return None

    elif schedule_type == 'weekly':
        time_str = schedule_config['time']
        hour, minute = map(int, time_str.split(':'))
        target_weekday = schedule_config['weekday']
        for i in range(8):
            candidate = now + timedelta(days=i)
            if candidate.isoweekday() == target_weekday:
                next_dt = candidate.replace(
                    hour=hour, minute=minute, second=0, microsecond=0,
                )
                if next_dt > now:
                    return next_dt
        return None

    elif schedule_type == 'monthly':
        import calendar
        time_str = schedule_config['time']
        hour, minute = map(int, time_str.split(':'))
        day_option = schedule_config['day_option']
        for month_offset in range(2):
            year = now.year + (now.month + month_offset - 1) // 12
            month = (now.month + month_offset - 1) % 12 + 1
            if day_option == 'first':
                day = 1
            elif day_option == 'mid':
                day = 15
            elif day_option == 'last':
                day = calendar.monthrange(year, month)[1]
            else:
                return None
            candidate = datetime(year, month, day, hour, minute)
            if candidate > now:
                return candidate
        return None

    return None


async def sync_host_crontab(db: AsyncSession, backend_port: int = 8001):
    """同步所有 active 任务到宿主机 crontab"""
    try:
        # 查询所有 active 任务
        result = await db.execute(
            select(ScheduledTask).where(ScheduledTask.status == 'active')
        )
        tasks = result.scalars().all()

        # 生成 crontab 内容
        lines = ["# Auto-generated by Digital Colleague - DO NOT EDIT"]
        for task in tasks:
            lines.append(f"# Task: {task.task_name} (ID: {task.id})")
            curl_cmd = f"curl -s -X POST http://127.0.0.1:{backend_port}/api/v1/internal/cron/trigger/{task.id} -H \"X-Trigger-Token: {task.trigger_token}\" > /dev/null 2>&1"
            is_monthly_last = (
                task.schedule_type == 'monthly'
                and isinstance(task.schedule_config, dict)
                and task.schedule_config.get('day_option') == 'last'
            )
            if is_monthly_last:
                lines.append(
                    f'{task.cron_expr} [ "$(date -d tomorrow +\\%d)" = "01" ] && {curl_cmd}'
                )
            else:
                lines.append(f"{task.cron_expr} {curl_cmd}")

        crontab_content = "\n".join(lines)

        # 读取现有 crontab
        result = subprocess.run(['crontab', '-l'], capture_output=True, text=True)
        existing_crontab = result.stdout if result.returncode == 0 else ""

        # 移除旧的自动生成部分（从标记行开始到文件末尾）
        new_lines = []
        for line in existing_crontab.split('\n'):
            if '# Auto-generated by Digital Colleague' in line:
                break
            if line.strip():
                new_lines.append(line)

        # 组合：保留的旧任务 + 新生成的任务
        if new_lines:
            final_crontab = '\n'.join(new_lines) + '\n' + crontab_content + '\n'
        else:
            final_crontab = crontab_content + '\n'

        # 应用 crontab
        result = subprocess.run(['crontab', '-'], input=final_crontab, text=True, capture_output=True)
        if result.returncode != 0:
            logger.error(f"Failed to apply crontab: {result.stderr}")
            raise Exception(f"Crontab update failed: {result.stderr}")
        logger.info(f"Synced {len(tasks)} tasks to crontab")

    except Exception as e:
        logger.error(f"Failed to sync crontab: {e}")
        raise


async def trigger_task_execution(task: ScheduledTask, db: AsyncSession, copaw_client, agent_id: str, is_test: bool = False):
    """执行定时任务：发送消息到目标 session。

    copaw_client 和 agent_id 由调用方通过 route_by_workspace() 获取，
    确保即使 agent 被 TTL 销毁或 worker 被缩容，也能拿到正确的值。
    """
    from app.models import Session, BusinessWorkspace
    from datetime import datetime
    from app.core.security import decrypt_aes
    from app.services.dc_platform_auth_file import (
        write_dc_platform_authorization_file,
        remove_dc_platform_authorization_file,
    )

    wrote_auth_file = False
    workspace = None
    try:
        # 查询目标 session 和 workspace
        sess_result = await db.execute(select(Session).where(Session.id == task.target_session_id))
        session = sess_result.scalar_one_or_none()
        if not session:
            raise Exception("目标会话不存在")

        ws_result = await db.execute(select(BusinessWorkspace).where(BusinessWorkspace.id == task.workspace_id))
        workspace = ws_result.scalar_one_or_none()
        if not workspace:
            raise Exception("工作区不存在")

        # 投递目标：web 直接 drain SSE，wecom 需要解析 SSE 后通过 gateway 投递
        delivery_target = session.session_source_type  # "web" or "wecom"

        meta: dict = {}

        snapshot_auth = ""
        if task.platform_auth_encrypted:
            try:
                snapshot_auth = decrypt_aes(task.platform_auth_encrypted).strip()
            except Exception as dec_exc:
                logger.warning(
                    "Task %s: decrypt platform auth failed: %s",
                    task.id,
                    dec_exc,
                )
        if snapshot_auth:
            meta["dc_platform_authorization"] = snapshot_auth
            wrote_auth_file = write_dc_platform_authorization_file(
                workspace.org_id,
                workspace.id,
                snapshot_auth,
            )

        copaw_request = {
            "input": [{"role": "user", "content": [{"type": "text", "text": task.task_description}]}],
            "session_id": session.copaw_session_id,
            "user_id": session.copaw_user_id,
            "channel": "console",
            "stream": True,
            "reconnect": False,
        }
        if meta:
            copaw_request["meta"] = meta

        response = await copaw_client.chat_stream(agent_id, copaw_request)
        try:
            if delivery_target == "web":
                async for _ in response.aiter_bytes():
                    pass
            else:
                # 企微 session：解析 SSE 流，收集结果，投递到企微
                final_text_parts = []
                import json as _json
                buffer = ""
                async for chunk in response.aiter_bytes():
                    buffer += chunk.decode("utf-8", errors="replace")
                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)
                        line = line.strip()
                        if not line or not line.startswith("data: "):
                            continue
                        try:
                            event = _json.loads(line[6:])
                        except Exception:
                            continue
                        evt_type = event.get("type", "")
                        if evt_type in ("tool_call", "tool_output", "reasoning"):
                            continue
                        if event.get("object") == "message" and event.get("status") == "completed":
                            for part in event.get("content", []):
                                if part.get("type") == "text":
                                    final_text_parts.append(part["text"])

                # 投递到企微
                final_text = "\n".join(final_text_parts).strip()
                if final_text:
                    await _deliver_to_wecom(db, workspace, session, final_text)
        finally:
            await response.aclose()

        # 测试模式下不记录日志和更新状态
        if not is_test:
            # 记录成功
            log = ScheduledTaskLog(task_id=task.id, triggered_at=datetime.utcnow(), status='success')
            task.last_run_at = datetime.utcnow()
            task.last_run_status = 'success'
            task.run_count += 1

            # 单次任务执行后标记完成
            if task.schedule_type == 'once':
                task.status = 'completed'
            else:
                task.next_run_at = calculate_next_run(task.schedule_type, task.schedule_config)

            db.add(log)
            await db.commit()

    except Exception as e:
        logger.error(f"Task {task.id} execution failed: {e}")
        if not is_test:
            log = ScheduledTaskLog(task_id=task.id, triggered_at=datetime.utcnow(), status='failed', error_message=str(e))
            task.last_run_at = datetime.utcnow()
            task.last_run_status = 'failed'
            db.add(log)
            await db.commit()
        raise
    finally:
        if wrote_auth_file and workspace is not None:
            remove_dc_platform_authorization_file(workspace.org_id, workspace.id)


async def _resolve_wecom_bot_id(db: AsyncSession, workspace) -> str:
    """从 workspace 的企微配置中获取 bot_id。"""
    if workspace.wecom_bot_id:
        return workspace.wecom_bot_id

    if workspace.source_template_id:
        from app.models.template import PlazaTemplate
        tpl = await db.get(PlazaTemplate, workspace.source_template_id)
        if tpl and tpl.wecom_bot_id:
            return tpl.wecom_bot_id

    raise Exception(f"Workspace {workspace.id} 未配置企微 bot_id")


async def _deliver_to_wecom(
    db: AsyncSession,
    workspace,
    session,
    text: str,
) -> None:
    """通过 wecom_gateway 将定时任务结果投递到企微。"""
    try:
        import httpx

        bot_id = await _resolve_wecom_bot_id(db, workspace)
        target_chatid = session.copaw_session_id.replace("wecom:group:", "").replace("wecom:", "")

        from app.config import settings
        gateway_url = settings.WECOM_GATEWAY_URL.rstrip("/")
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{gateway_url}/messages/send",
                json={
                    "bot_id": bot_id,
                    "target_chatid": target_chatid,
                    "content": text,
                    "msg_type": "markdown",
                },
            )
            if resp.status_code != 200:
                logger.error(
                    "Deliver to wecom failed: status=%s body=%s",
                    resp.status_code,
                    resp.text,
                )
    except Exception:
        logger.error("Failed to deliver cron result to wecom", exc_info=True)

