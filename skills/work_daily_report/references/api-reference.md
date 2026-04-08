# API 与参数说明

**文档分工**：**对话行为、列表版式、P/A 字段顺序**等以 [SKILL.md](../SKILL.md) 为准；本文档侧重 **HTTP 路径、Query/Body 字段、鉴权**。

**调用方式**：业务与助手侧**必须**通过 **`scripts/tools.py` 中暴露的方法**（`build_add_plan_url` / `fetch_workday_reports` / `save_workday_report_result`）完成拼参、请求与返回解析。**禁止**使用 `curl`、`wget`、手写 `fetch`/HTTP 直连下文 URL 代替上述方法（助手侧不得输出 `curl` 命令让用户或自己代调接口）。

下文 HTTP 说明**仅**供排查、联调与读 `scripts/tools.py` 源码时对照。

基址与路径以 **`scripts/tools.py`** 为准：`BASE`（默认 `https://filebase.sundray.com`）用于列表/更新接口；**`BASE_ADD_PLAN_EMBED`**（`https://filebase-sundray.atrust.sangfor.com`）**仅**用于 **`build_add_plan_url`** 返回的 add-plan 嵌入 URL；`PATH_ADD_PLAN`、`PATH_WORK_DAY_DETAIL`、`PATH_EDIT_LOG` 见源码。

## 方法与 HTTP 对应关系

| 用户意图 | `scripts/tools.py` 方法 | HTTP |
|----------|-----------------|------|
| 新增计划预填页（对话内展示表单） | `build_add_plan_url` | 无写接口；仅拼 `GET` 式 query 的落地 URL |
| 查询日报列表 | `fetch_workday_reports` | `GET {BASE}/sf/api/report/WorkDayDetail` |
| 更新日报总结 | `save_workday_report_result` | `POST {BASE}/sf/api/report/editLogDayDetail` |

---

## 1. 新增计划页（add-plan URL）

**拜访对象（Worktype）与 `build_add_plan_url`：**

- **1** = 客户，**2** = 渠道，**9** = 其他（与 [SKILL.md](../SKILL.md) 枚举一致）。
- **有客户名** → `Worktype=1`（可带陪同渠道 `ChaName`）；**仅有渠道名、无客户名** → `Worktype=2`。
- **客户名与渠道名均为空**时：由工具参数 **`object_worktype`** 决定——传 **`1`** 或 **`客户`** → **1**；**`2`** 或 **`渠道`** → **2**；**`9`** 或 **`其他`** → **9**（若此时工作方式仍为拜访/公关/电话 1–3，工具会报错，须改用营销活动等 4–7）。**未传 `object_worktype`** 时 → 默认 **1**（客户）。
- **工作方式为 4–7**（营销活动、文档、内部、其他事项）时，无论名称与 `object_worktype` 如何，最终 **`Worktype=9`** 且不带主对象名称 query（与既有互斥规则一致）。

- **URL**：`{BASE_ADD_PLAN_EMBED}/agent/add-plan`（由 **`build_add_plan_url`** 拼入该主机与 query，见 `scripts/tools.py`）
- **Query**（有值才拼接）：

| 参数 | 含义 |
|------|------|
| Worktype | 由 `scripts/tools.py` 按上表规则写入：**1** 客户、**2** 渠道、**9** 其他。列表接口另可能出现 **3**，含义同客户，**仅列表展示**时与 **1** 一样显示为「客户」（见 [SKILL.md](../SKILL.md)）。 |
| CusOrChaName | 主对象名称；仅识别到客户或渠道时写入 |
| ChaName | 陪同渠道（选填）；仅客户场景且识别到渠道名时写入 |
| LogType | **1** 拜访、**2** 公关、**3** 电话、**4** 营销活动、**5** 文档、**6** 内部、**7** 其他事项。**客户/渠道**（且带了名称）时**仅允许 1–3**；**4–7** 仅与 **Worktype=9** 同用（`scripts/tools.py` 会校验并报错）。 |
| LogDate | **计划日期**（选填）：`YYYY-MM-DD`，例如 `2026-04-03`。由 `build_add_plan_url` 的 `log_date` 传入，`scripts/tools.py` 校验格式与合法公历日后写入 query。 |
| EmployeeNo | **工号**（选填）：能解析当前工作区 access JWT 时由 `build_add_plan_url` / `list_reports_query_params`（WorkDayDetail GET）自动写入 query，值为 JWT 的 **`user_code`**（`str`）。**禁止**从用户对话提取、**禁止**助手/用户向工具传工号或手改 URL 拼此键。无有效 token 或 payload 无 `user_code` 时不带此键。 |
| Uuid | **唯一标识**（必选，由 `build_add_plan_url` 自动生成）：**32 位十六进制**字符串，**无连字符**（与标准 UUID 去掉 `-` 相同）。每次生成嵌入用 add-plan URL 时写入，用于区分本次打开。 |
| WorkItem | 计划正文 |
| Result | 工作总结（选填） |

**未识别客户与渠道时**：若工作方式为 1–3，则 `Worktype=1`，**不**传 `CusOrChaName`、`ChaName`，用户在页内补全。若工作方式为 4–7，则 `Worktype=9`，名称在表单补全。助手侧**禁止**为凑参而猜测客户/渠道名。

**名称与原文**：助手填入 `CusOrChaName` / `ChaName` 的字符串须与用户说法**逐字一致**；`scripts/tools.py` 对极少数已知形近误写（如「比亚迋」→「比亚迪」）做兜底替换，**不能**替代从用户原文正确拷贝。

**用户仅笼统要「创建日报」**：仍应调用 `build_add_plan_url`；未识别工作方式时工具默认拜访，计划等可空，由表单补全。

---

## 2. 查询日报列表

- **URL**：`{BASE}/sf/api/report/WorkDayDetail`
- **Method**：GET
- **Query**（以 `scripts/tools.py` 中 `list_reports_query_params` 为准）：**始终**带 **`Worktype=1`**；若 `fetch_workday_reports` 传入非空的 **`cus_or_cha_name`**，则再带 **`CusOrChaName`**（主对象名称）。**不再**通过 `customer_name` / `channel_name` 推导 `Worktype=2`；列表收窄仅依赖上述 `CusOrChaName`。能解析当前工作区 access JWT 且含 **`user_code`** 时**自动**带 **`EmployeeNo`**（工号字符串）；无有效 token 或缺 `user_code` 时不带。

**常用返回字段**（实现/排错用）：`ID`、`LogDate`、`Worktype`、`CusOrCha`（编码）、`CusOrChaName`（主对象名称）、`ChaID`、`ChaName`（陪同渠道名，可为 `null` / 空）、`LogType`、`WorkItem`、`Result`、`LogItenType`、`PlanType`（若有）。与 add-plan 一致：`Worktype` **1/3**→客户主名称在 `CusOrChaName`；**2**→渠道主名称在 `CusOrChaName`；客户拜访场景下**陪同渠道**可能在 `ChaName`（无则勿杜撰）。

**展示与接口差异**：即使用户关键词已写入 GET 的 `CusOrChaName`，`WorkDayDetail` 仍可能返回多于该主体的行。助手须在**总结类列表出表前**按 [SKILL.md](../SKILL.md)「点名后的展示筛选」与 **「客户/渠道名称」二次过滤**，用用户关键词与每行 **`CusOrChaName`**（与用户表「客户/渠道名称」列一致）做子串匹配，勿将无关行与用户话术中的「XX 的日报」混为一谈。

**`LogDate`**：常见为含时分秒的字符串（如 `2026-04-03 00:00:00`）。对用户展示时一般**截到日期**（`YYYY-MM-DD`），见 [SKILL.md](../SKILL.md) 跟进列表说明。

**响应体信封**（列表与更新常见）：顶层可有 **`Code`**、**`Message`**、**`Data`**。助手解析时：HTTP **2xx** 且 body 可解析后，若存在 **`Code`**，宜以 **`Code == 0`** 为业务成功再解读 `Data`/`Message`；非 0 对用户只转述「失败及原因」（勿展示 `Code` 字面）。`scripts/tools.py` 当前不因 `Code≠0` 改 HTTP 行为，故 **SKILL 要求助手侧做业务成功判断**；若联调确认接口从不返回 `Code`，可仅以 2xx 为准。

**`LogItenType`（总结状态）**：**`1`** = 已完成（已总结）；**`0`**、空字符串、缺省、null 均视为**未完成**（未总结）。解析时：仅当值为 **`"1"`** 时判为已总结，其余按未总结。

**`LogType`（列表里常有，对用户勿露字段名）**：**1** 拜访、**2** 公关、**3** 电话、**4** 营销活动、**5** 文档、**6** 内部、**7** 其他事项。

**对用户展示**：

- **版式**：列表须为 Markdown **表格**。单条 / 多条、列顺序、**对象/工作方式**写法等，以 [SKILL.md](../SKILL.md) **「跟进列表版式（权威速查）」** 为准（单条为两列五行小表，多条为六列宽表）。
- **字段映射**：**对象/工作方式** = 对象中文 + **中文全角括号** + 工作方式中文（如 **客户（拜访）**），由 **Worktype** + **LogType** 映射；勿写「拜访 (LogType=1)」。宽表中 **总结状态**（未总结/已总结）紧接 **客户/渠道名称** 之后。
- **用语**：列表用 **未总结/已总结**；保存确认用 **未完成/已完成**（见 SKILL）。对象段：**1 或 3**→客户，**2**→渠道，**9**→其他（**3** 仅列表返回，展示同客户）。
- **兜底**：响应 JSON 的英文键名、**`键=值`** 括注、整段 JSON **不得**出现在用户可见正文（常见键如 `LogDate`、`LogType`、`LogItenType`、`WorkItem`、`CusOrChaName` 等，未列举的键名亦同禁）。**不展示 `ID`**；内部映射到 `ID` 再调更新。

---

## 3. 更新日报信息

- **URL**：`{BASE}/sf/api/report/editLogDayDetail`
- **Method**：POST
- **Content-Type**：`application/json`

| 字段 | 说明 |
|------|------|
| ID | 日报 ID |
| Result | 工作总结 |
| LogItenType | **`1`** 已总结/已完成；**`0`**、空、缺省、null 均按未总结/未完成（一般传字符串 `"0"` / `"1"`） |
| EmployeeNo | **工号**（选填）：能解析 JWT 且含 `user_code` 时由 `save_workday_report_raw` 自动写入（字符串）。**禁止**从用户对话提取或手改请求体。无有效 token 或缺 `user_code` 时不带。 |

**助手调用时机**：须遵守 [SKILL.md](../SKILL.md)「总结与更新」——在 **C / S/B / P（预保存表经用户确认）** 之后，**方可**调用 `save_workday_report_result` / `save_workday_report_raw`；**禁止**未确认即 POST。**P 预保存表**对用户须为 **两列** Markdown 小表格（字段名 | 拟写入内容，共六行），见 SKILL「P. 预保存确认」。

**响应**：成功时常为顶层 **`Code`: 0** 与 **`Message`**；与列表接口相同，助手宜按 **`Code == 0`** 判业务成功后再对用户下结论（勿向用户复述 `Code`）。

---

## 4. 数字同事对话中的表单展示（协议行）

助手最终消息须**原样**包含 `build_add_plan_url` 返回的 **`embed_block`**（换行如实）。其文本结构为：一行平台固定解析标记、下一行仅为完整 add-plan URL（见 `scripts/tools.py` 中 `platform_embed_block`）。

**对用户说明**：勿在话术里出现「iframe」字样；可称「下方表单」「预填页」。

仅该域名的 https 链接会在客户端中展示为可填写的计划表单。

---

## 5. 鉴权环境变量与授权文件

与平台 **Web 对话** / **企微 im-auth** 下发约定一致：平台 JWT 可落在工作区根的 **`.dc_platform_authorization`**（单行，一般为 `Bearer <jwt>`）。`scripts/tools.py` 读取顺序如下：

| 优先级 | 来源 | 说明 |
|--------|------|------|
| 1 | `WORK_DAILY_REPORT_AUTHORIZATION` | 环境变量直接给整条 Authorization，适合本机脚本联调。 |
| 2 | `WORK_DAILY_REPORT_AUTH_FILE` | 指向授权文件的**路径**（绝对或相对**进程 CWD**），文件内容同上单行；显式设置后**仅读该路径**，不再向上查找。 |
| 3 | `.dc_platform_authorization` | 自 **`os.getcwd()`** 起向**父目录逐级**查找第一个存在的同名文件；便于在仓库子目录跑 CLI 而文件落在仓库/工作区上级目录。 |

`fetch_workday_reports` / `save_workday_report_result` 常还需 `WORK_DAILY_REPORT_COOKIE`。

未配置有效 token 时，`build_add_plan_url` 仍可用，但 URL/请求中可能**不带** `EmployeeNo`；查询/更新可能返回 401。

---

## 6. 本机调试（无 CLI）

本模块不再提供 `python -m` 式子命令。联调时在技能包的 **`scripts`** 目录下启动 Python 并 **`import tools`**，或将 **`scripts`** 目录加入 `PYTHONPATH` 后再 `import tools`（须已配置 `WORK_DAILY_REPORT_*` 与 Cookie），**禁止**手写 `curl` 直连接口。

```python
# 方式一：在 work_daily_report/scripts 目录下、已配置环境变量后
import tools

# 方式二：从任意工作目录
# import sys
# from pathlib import Path
# sys.path.insert(0, str(Path("/path/to/work_daily_report") / "scripts"))
# import tools

print(tools.build_add_plan_url(customer_name="招商证券", log_type="拜访", work_item="上门沟通"))
print(tools.fetch_workday_reports_raw(cus_or_cha_name="招商证券"))
print(tools.save_workday_report_raw("<UUID>", "今日已确认下周提方案", "0"))
```

对话内须使用 **`build_add_plan_url(...)`** 返回的 **`embed_block`**（URL 已含 **Uuid**、嵌入主机与 `platform_embed_block` 协议行）。

---

## 7. 宿主加载工具（集成说明）

- 本技能的可执行实现位于技能包内的 **`scripts/tools.py`**（与同级 **`cowork_jwt.py`** 配套）。
- Claude Agent SDK、自定义宿主等在注册 `@skill.tool` 时，应将工具模块指向上述路径（或确保 `PYTHONPATH` 包含 **`scripts`** 且导入名为 `tools`），**勿**假设仓库根目录仍存在平铺的 `tools.py`。
- 无 **`claude_agent_sdk`** 时仍可 `import tools`；装饰器退化为空操作，函数行为不变。可选依赖说明见 **`scripts/requirements-optional.txt`**。
