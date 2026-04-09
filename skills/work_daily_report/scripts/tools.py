"""Work daily report skill tools.

新增计划预填 URL、日报列表查询、日报总结更新。基址与路径以本文件常量为准。

Skill 约定：助手侧查列表/更新须调用本模块暴露的方法，禁止改用 curl 等绕过本实现。
EmployeeNo 仅由本模块从 JWT 的 user_code 写入，禁止从用户对话提取或拼入请求。
向用户说明时不要使用「iframe」字样；使用 build_add_plan_url 返回的 embed_block 原样发出即可。
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import uuid
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from typing import Any, Optional

try:
    from claude_agent_sdk import skill
except ImportError:
    class skill:  # type: ignore[no-redef]
        @staticmethod
        def tool(description: str = ""):
            def decorator(func):
                return func

            return decorator


BASE = "https://filebase.sundray.com"
# 仅 build_add_plan_url 返回的对话内嵌入页；列表/更新接口仍用 BASE
BASE_ADD_PLAN_EMBED = "https://filebase-sundray.atrust.sangfor.com"
PATH_ADD_PLAN = "/agent/add-plan"
PATH_WORK_DAY_DETAIL = "/sf/api/report/WorkDayDetail"
PATH_GET_PROJECT_LIST = "/sf/api/report/getProjectList"
PATH_UPDATE_NEXT_WORK_PLAN = "/sf/api/report/updateNextWorkPlan"
PATH_EDIT_LOG = "/sf/api/report/editLogDayDetail"

ENV_AUTH_HEADER = "WORK_DAILY_REPORT_AUTHORIZATION"
# 显式指定平台授权文件路径（绝对或相对当前进程 CWD），便于 CLI / 本机联调
ENV_AUTH_FILE = "WORK_DAILY_REPORT_AUTH_FILE"
ENV_COOKIE = "WORK_DAILY_REPORT_COOKIE"
# 工作区根目录单行 Authorization（平台下发）
DC_PLATFORM_AUTH_BASENAME = ".dc_platform_authorization"

_cowork_jwt_mod: Any = None


def _cowork_jwt():
    """懒加载同级 cowork_jwt（避免包名随加载方式变化）。"""
    global _cowork_jwt_mod
    if _cowork_jwt_mod is None:
        path = Path(__file__).resolve().parent / "cowork_jwt.py"
        spec = importlib.util.spec_from_file_location(
            "work_daily_report.cowork_jwt", path
        )
        if spec is None or spec.loader is None:
            raise ImportError("cannot load cowork_jwt from {!r}".format(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _cowork_jwt_mod = mod
    return _cowork_jwt_mod


def _dc_platform_auth_file_path() -> Optional[Path]:
    """定位 ``.dc_platform_authorization``：显式路径优先，否则从 CWD 逐级向父目录查找。

    依赖平台下发的单行 ``Bearer <jwt>``；Web 对话或企微 im-auth 后文件通常在工作区根，
    执行技能时 CWD 常为该目录。本地从子目录跑 CLI 时向上查找可减少「必须 cd 到工作区根」的摩擦。
    """
    explicit = os.environ.get(ENV_AUTH_FILE, "").strip()
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return p
        return None
    here = Path.cwd()
    for d in (here, *here.parents):
        candidate = d / DC_PLATFORM_AUTH_BASENAME
        if candidate.is_file():
            return candidate
    return None


def _workspace_authorization() -> str:
    """当前请求的 Authorization 全文（含 Bearer）。

    顺序：``WORK_DAILY_REPORT_AUTHORIZATION`` → ``WORK_DAILY_REPORT_AUTH_FILE``
    指向的文件 → 自 CWD 向上查找 ``.dc_platform_authorization``（平台对话下发）。
    不对外暴露。
    """
    env = os.environ.get(ENV_AUTH_HEADER, "").strip()
    if env:
        return env
    path = _dc_platform_auth_file_path()
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _decode_workspace_token_user_info() -> Any | None:
    """用平台密钥解析当前工作区 access JWT；成功则仅返回工号 user_code，否则 None。不对外暴露。

    ``decode_cowork_token_base`` 成功时 ``user_code`` 仅在 ``payload`` 内（与顶层 ``user_id`` 并列）。
    """
    out = _cowork_jwt().decode_cowork_token_base(_workspace_authorization())
    if not out.get("success"):
        return None
    payload = out.get("payload")
    if not isinstance(payload, dict):
        return None
    return payload.get("user_code")


def _employee_no_str_from_workspace_token() -> Optional[str]:
    """当前会话 JWT 的 user_code 转字符串，供 query/body 的 EmployeeNo；不可解析或空串则 None。"""
    code = _decode_workspace_token_user_info()
    if code is None:
        return None
    s = str(code).strip()
    return s if s else None


def _norm(s: Optional[str]) -> str:
    return (s or "").strip()


_LOG_DATE_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_plan_log_date(value: Optional[str]) -> Optional[str]:
    """计划日期 LogDate，须为 YYYY-MM-DD（如 2026-04-03）；空则不上传。"""
    raw = _norm(value)
    if not raw:
        return None
    if not _LOG_DATE_ISO.match(raw):
        raise ValueError(
            "计划日期须为 YYYY-MM-DD，例如 2026-04-03，现为 {!r}".format(raw)
        )
    try:
        date.fromisoformat(raw)
    except ValueError as e:
        raise ValueError(
            "计划日期不是有效公历日: {!r}".format(raw)
        ) from e
    return raw


def _parse_object_worktype(label: Optional[str]) -> Optional[str]:
    """拜访对象 Worktype：1 客户、2 渠道、9 其他。空则 None。"""
    raw = _norm(label)
    if not raw:
        return None
    if raw in ("1", "客户"):
        return "1"
    if raw in ("2", "渠道"):
        return "2"
    if raw in ("9", "其他"):
        return "9"
    raise ValueError(
        "拜访对象 object_worktype 须为 1|客户、2|渠道、9|其他，现为 {!r}".format(raw)
    )


def derive_worktype_cus_cha(
    customer_name: Optional[str],
    channel_name: Optional[str],
    object_worktype: Optional[str] = None,
) -> tuple[str, Optional[str], Optional[str]]:
    """推导 Worktype 与主对象名。

    有客户名 → 1；仅有渠道名 → 2；均无名称时：object_worktype 有值则采用（1/2/9），否则默认 1。

    Worktype=9 且 LogType 1–3 的校验在 build_add_plan_params；LogType 4–7 时强制 Worktype=9。
    """
    c = _norm(customer_name)
    ch = _norm(channel_name)
    if c:
        return "1", c, ch if ch else None
    if ch:
        return "2", ch, None
    ow = _parse_object_worktype(object_worktype)
    if ow is not None:
        return ow, None, None
    return "1", None, None


def log_type_from_label(label: str) -> str:
    """LogType 1–7，见 references/api-reference.md 与 SKILL 枚举。"""
    raw = _norm(label)
    x = raw.lower()
    if x in ("1", "visit", "拜访"):
        return "1"
    if x in ("2", "pr", "公关"):
        return "2"
    if x in ("3", "phone", "电话"):
        return "3"
    if x == "4" or raw == "营销活动":
        return "4"
    if x == "5" or raw == "文档":
        return "5"
    if x == "6" or raw == "内部":
        return "6"
    if x == "7" or raw in ("其他事项", "其他工作"):
        return "7"
    raise ValueError(
        "未知工作方式: {!r}；客户/渠道请用 拜访|公关|电话 或 1|2|3；"
        "其他类对象请用 营销活动|文档|内部|其他事项 或 4|5|6|7".format(label)
    )


def build_add_plan_params(
    *,
    customer_name: Optional[str] = None,
    channel_name: Optional[str] = None,
    log_type: str = "1",
    work_item: Optional[str] = None,
    result: Optional[str] = None,
    log_date: Optional[str] = None,
    object_worktype: Optional[str] = None,
) -> dict[str, str]:
    lt = log_type_from_label(log_type)
    worktype, cus_or_cha, cha_name = derive_worktype_cus_cha(
        customer_name, channel_name, object_worktype
    )
    if lt in ("4", "5", "6", "7"):
        if worktype in ("1", "2") and (cus_or_cha or cha_name):
            raise ValueError(
                "客户/渠道类拜访对象仅支持工作方式：拜访、公关、电话（LogType 1–3）。"
                "营销活动、文档、内部、其他事项（4–7）仅适用于「其他」类（Worktype 9）。"
            )
        worktype = "9"
        cus_or_cha = None
        cha_name = None
    elif worktype == "9" and lt in ("1", "2", "3"):
        raise ValueError(
            "拜访对象为「其他」（Worktype 9）时，工作方式须为：营销活动、文档、内部、"
            "其他事项（LogType 4–7）。"
        )
    params: dict[str, str] = {"Worktype": worktype, "LogType": lt}
    if cus_or_cha:
        params["CusOrChaName"] = cus_or_cha
    if cha_name:
        params["ChaName"] = cha_name
    wi = _norm(work_item)
    if wi:
        params["WorkItem"] = wi
    rs = _norm(result)
    if rs:
        params["Result"] = rs
    ld = normalize_plan_log_date(log_date)
    if ld:
        params["LogDate"] = ld
    return params


def _attach_employee_no_to_add_plan_params(params: dict[str, str]) -> dict[str, str]:
    """从当前工作区 access JWT 取 user_code（工号），写入 query 键 EmployeeNo（字符串）；无则原样返回。"""
    out = dict(params)
    eno = _employee_no_str_from_workspace_token()
    if eno is not None:
        out["EmployeeNo"] = eno
    return out


def _new_embed_uuid32() -> str:
    """add-plan 嵌入 URL 用唯一标识：32 位十六进制，无连字符（等价于标准 UUID 去掉 \"-\"）。"""
    return uuid.uuid4().hex


def platform_embed_block(
    url: str, preamble: str = "", height_px: int | None = None
) -> str:
    """拼平台解析所需的嵌入协议；内容含 [[...]] 仅为协议，勿向用户口头称为 iframe。

    块内为紧凑 JSON：{"src":"https://...","height":596}；height 省略或 None 则不写入键。
    前端亦兼容旧式「URL height: Npx」。
    """
    lines = []
    if _norm(preamble):
        lines.append(preamble.rstrip())
        lines.append("")
    payload: dict[str, Any] = {"src": url.strip()}
    if height_px is not None and int(height_px) > 0:
        payload["height"] = int(height_px)
    inner = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    lines.append(f"[[iframe:{inner}]]")
    return "\n".join(lines)


def _request_headers() -> dict[str, str]:
    h: dict[str, str] = {"Accept": "application/json"}
    auth = _workspace_authorization()
    if auth:
        h["Authorization"] = auth
    cookie = os.environ.get(ENV_COOKIE, "").strip()
    if cookie:
        h["Cookie"] = cookie
    return h


def list_reports_query_params(
    cus_or_cha_name: Optional[str] = None,
) -> dict[str, str]:
    """WorkDayDetail GET：固定 Worktype=1；有主对象名时写入 query 键 CusOrChaName。"""
    p: dict[str, str] = {"Worktype": "1"}
    name = _norm(cus_or_cha_name)
    if name:
        p["CusOrChaName"] = name
    eno = _employee_no_str_from_workspace_token()
    if eno is not None:
        p["EmployeeNo"] = eno
    return p


def get_project_list_query_params(cus_or_cha: str) -> dict[str, str]:
    """getProjectList GET：query 键 CusOrCha（客户/渠道 ID）、EmployeeNo（JWT user_code）。"""
    cid = _norm(cus_or_cha)
    if not cid:
        raise ValueError("CusOrCha（客户/渠道 ID）不能为空")
    p: dict[str, str] = {"CusOrCha": cid}
    eno = _employee_no_str_from_workspace_token()
    if eno is not None:
        p["EmployeeNo"] = eno
    return p


def _normalize_project_list_item(row: dict[str, Any]) -> dict[str, Any]:
    """接口 Data 单行 → 助手可用字段（键名为英文 snake_case）。"""
    return {
        "prj_id": row.get("PrjId"),
        "prj_name": row.get("PrjName"),
        "user_name": row.get("UserName"),
        "customer_name": row.get("CustomerName"),
        "channel_name": row.get("ChannelName"),
        "next_work_plan": row.get("NextWorkPlan"),
    }


def fetch_project_list_raw(
    cus_or_cha: str,
    timeout: int = 30,
) -> dict[str, Any]:
    """GET getProjectList；入参为客户/渠道编码 CusOrCha。"""
    try:
        params = get_project_list_query_params(cus_or_cha)
    except ValueError as e:
        return {"error": True, "detail": str(e)}
    q = urllib.parse.urlencode(params, encoding="utf-8")
    url = f"{BASE}{PATH_GET_PROJECT_LIST}?{q}"
    req = urllib.request.Request(url, headers=_request_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        return {"error": True, "status": e.code, "detail": body}
    except Exception as e:
        return {"error": True, "detail": str(e)}


def fetch_workday_reports_raw(
    cus_or_cha_name: Optional[str] = None,
    timeout: int = 30,
) -> dict[str, Any]:
    params = list_reports_query_params(cus_or_cha_name)
    q = urllib.parse.urlencode(params, encoding="utf-8")
    url = f"{BASE}{PATH_WORK_DAY_DETAIL}"
    if q:
        url = f"{url}?{q}"
    req = urllib.request.Request(url, headers=_request_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        return {"error": True, "status": e.code, "detail": body}
    except Exception as e:
        return {"error": True, "detail": str(e)}


def update_next_work_plan_raw(
    prj_id: str,
    next_work_plan: str,
    timeout: int = 30,
) -> dict[str, Any]:
    """POST updateNextWorkPlan；JSON 体 PrjId、NextWorkPlan（必填）；能解析 JWT 时带 EmployeeNo。"""
    pid = _norm(prj_id)
    nwp = _norm(next_work_plan)
    if not pid:
        return {"error": True, "detail": "PrjId 不能为空"}
    if not nwp:
        return {"error": True, "detail": "NextWorkPlan 不能为空"}
    body: dict[str, Any] = {"PrjId": pid, "NextWorkPlan": nwp}
    eno = _employee_no_str_from_workspace_token()
    if eno is not None:
        body["EmployeeNo"] = eno
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {**_request_headers(), "Content-Type": "application/json"}
    url = f"{BASE}{PATH_UPDATE_NEXT_WORK_PLAN}"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        b = e.read().decode() if e.fp else ""
        return {"error": True, "status": e.code, "detail": b}
    except Exception as e:
        return {"error": True, "detail": str(e)}


def save_workday_report_raw(
    report_id: str,
    result: str,
    log_item_type: str = "0",
    timeout: int = 30,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "ID": _norm(report_id),
        "LogItenType": _norm(log_item_type) or "0",
        "Result": result,
    }
    eno = _employee_no_str_from_workspace_token()
    if eno is not None:
        body["EmployeeNo"] = eno
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {**_request_headers(), "Content-Type": "application/json"}
    url = f"{BASE}{PATH_EDIT_LOG}"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        b = e.read().decode() if e.fp else ""
        return {"error": True, "status": e.code, "detail": b}
    except Exception as e:
        return {"error": True, "detail": str(e)}


@skill.tool(
    description=(
        "工作日报-新增计划：生成「新增计划」预填页链接。"
        "用户只说「创建日报」等笼统话时也必须调用：customer_name/channel_name/work_item/result 能抽则抽，抽不到就空字符串；"
        "未说工作方式时默认 log_type=拜访。log_type：客户/渠道仅 拜访|公关|电话(1–3)；"
        "营销活动|文档|内部|其他事项(4–7)仅与「其他」类对象同用，有客户/渠道名时勿传 4–7。"
        "object_worktype（拜访对象 Worktype）：客户与渠道名称均为空时生效——"
        "1或客户、2或渠道、9或其他；均为空且未传时默认客户(1)。有客户名或渠道名时以名称为准，忽略本参数。"
        "可选 log_date：计划日期，格式 YYYY-MM-DD（如 2026-04-03），写入 query 的 LogDate。"
        "每次调用自动在 query 增加 Uuid（32 位十六进制、无连字符）作为本次嵌入唯一标识。"
        "EmployeeNo 仅由当前会话 JWT 的 user_code（工号）自动写入 query；勿向本工具传入工号，勿从用户对话提取或手改 URL。"
        "返回 embed_block 须原样拼进助手消息；不要因缺字段就先追问不调用。详见 skill 内 references/api-reference.md 与 SKILL 枚举。"
    )
)
def build_add_plan_url(
    customer_name: str = "",
    channel_name: str = "",
    log_type: str = "拜访",
    work_item: str = "",
    result: str = "",
    log_date: str = "",
    object_worktype: str = "",
    iframe_height_px: int | None = 596,
) -> dict[str, Any]:
    params = build_add_plan_params(
        customer_name=customer_name or None,
        channel_name=channel_name or None,
        log_type=log_type,
        work_item=work_item or None,
        result=result or None,
        log_date=log_date or None,
        object_worktype=object_worktype or None,
    )
    params = _attach_employee_no_to_add_plan_params(params)
    params["Uuid"] = _new_embed_uuid32()
    q = urllib.parse.urlencode(params, safe="", encoding="utf-8")
    url = f"{BASE_ADD_PLAN_EMBED}{PATH_ADD_PLAN}?{q}"
    block = platform_embed_block(url, "", height_px=iframe_height_px)
    return {
        "url": url,
        "embed_block": block,
        "query_params": params,
        "hint": (
            "将 embed_block 与用户说明拼接后发出；协议行须原样保留。"
            "向用户说明时只用「下方预填表单」「新增计划页面」等，不要写 iframe。"
        ),
    }


@skill.tool(
    description=(
        "工作日报-查询列表：GET WorkDayDetail。可选 cus_or_cha_name：主对象名称，写入 query 键 CusOrChaName；"
        "未传或空则仅 Worktype=1，不带 CusOrChaName（与创建日报默认一致，具体以接口行为为准）。"
        "能解析当前会话 JWT 时自动带 query EmployeeNo（user_code）；勿从用户对话提取工号。"
        "用户点名某客户/渠道时须传入 cus_or_cha_name；接口 Data 可能仍含多条，助手在总结类列表出表前须再按「客户/渠道名称」对应主名称（CusOrChaName）与用户关键词子串匹配（二次过滤），勿把无关行标成「XX 相关」（详见 SKILL 跟进流程）。"
        "对用户 Markdown 列表：仅一条用两列小表（字段名|内容，五行，无序号）；两条及以上用宽表，列顺序为 序号、日期、对象/工作方式（如 客户（拜访））、客户/渠道名称、总结状态、计划摘要；勿再分「对象类型」「工作方式」两列（详见 SKILL）。"
        "列表项：1 已总结/已完成；0、null、缺省均为未总结/未完成（未完成即未总结）。"
        "需登录时请设置 WORK_DAILY_REPORT_COOKIE；Authorization 可用 "
        "WORK_DAILY_REPORT_AUTHORIZATION，或在 Web 对话中依赖工作区 "
        ".dc_platform_authorization（见 skill 内 references/api-reference.md 鉴权节）。"
    )
)
def fetch_workday_reports(
    cus_or_cha_name: str = "",
) -> dict[str, Any]:
    return fetch_workday_reports_raw(cus_or_cha_name=cus_or_cha_name or None)


# 未挂 @skill.tool：项目列表/下一步计划暂不纳入本技能对外能力，保留实现供日后启用。
def fetch_project_list(cus_or_cha: str) -> dict[str, Any]:
    raw = fetch_project_list_raw(cus_or_cha)
    if raw.get("error"):
        return raw
    data = raw.get("Data")
    rows: list[dict[str, Any]] = []
    if isinstance(data, list):
        for x in data:
            if isinstance(x, dict):
                rows.append(_normalize_project_list_item(x))
    return {
        "projects": rows,
        "code": raw.get("Code"),
        "message": raw.get("Message"),
    }


# 未挂 @skill.tool：同上。
def update_project_next_work_plan(prj_id: str, next_work_plan: str) -> dict[str, Any]:
    return update_next_work_plan_raw(prj_id, next_work_plan)


@skill.tool(
    description=(
        "工作日报-更新总结：POST editLogDayDetail。仅在用户已明确日报 ID、且 SKILL 要求的预保存表（P）经用户确认后调用；P 须为两列 Markdown 小表格（字段名|内容，六行；日报状态在日报计划时间之后），见 SKILL。"
        "能解析当前会话 JWT 时 JSON 体自动带 EmployeeNo（user_code）；勿从用户对话提取工号。"
        "report_id 为列表项 ID；result 为工作总结正文；log_item_type 对应接口 LogItenType：1 已总结/已完成，0 与空为未总结/未完成；默认 0。"
        "向用户反馈时勿展示 log_item_type、Code、接口字段名或返回码字面量，只用中文说明结果与 SKILL 要求的确认块。"
    )
)
def save_workday_report_result(
    report_id: str,
    result: str,
    log_item_type: str = "0",
) -> dict[str, Any]:
    return save_workday_report_raw(report_id, result, log_item_type)


