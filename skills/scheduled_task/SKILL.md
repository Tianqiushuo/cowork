---
name: scheduled_task
description: "创建、管理平台级定时任务（Web UI 可见，宿主机执行）。当用户说'每天/每周/定时/提醒我/scheduled'等时使用。优先于内置 cron skill。"
metadata:
  builtin_skill_version: "1.0"
  copaw:
    emoji: "📅"
---

# Scheduled Task Skill

创建和管理平台级定时任务的 Skill。

## 何时使用

**使用场景：**
- 用户需要创建持久化的、在 Web UI 可见的定时任务
- 用户提到"每天/每周/定时/提醒我/按时/定期/scheduled/cron"等关键词
- 需要在特定时间自动执行某个操作

**不使用场景：**
- 临时的、容器内部的调度（使用内置 cron skill）
- 一次性的立即执行（直接执行即可）

## 与内置 cron skill 的区别

| 特性 | scheduled_task (本 skill) | cron (内置) |
|------|--------------------------|-------------|
| 执行位置 | 宿主机 crontab | 容器内 APScheduler |
| 持久化 | 是（数据库） | 否（容器重启丢失） |
| Web UI 可见 | 是 | 否 |
| 适用场景 | 生产级定时任务 | 临时测试任务 |

**重要：应优先使用本 skill 创建定时任务。**

## 自然语言解析指南

### 时间解析

**时间格式（24小时制）：**
- "早上9点" / "上午9点" → `"09:00"`
- "中午12点" → `"12:00"`
- "下午3点" / "下午三点" → `"15:00"`
- "晚上8点半" → `"20:30"`
- "凌晨2点" → `"02:00"`

### 星期解析（ISO 8601 标准）

**重要：1=周一, 7=周日**

- "每天" → `[1,2,3,4,5,6,7]`
- "工作日" / "周一到周五" → `[1,2,3,4,5]`
- "周末" → `[6,7]`
- "周一" → `[1]`
- "周一和周三" → `[1,3]`

### 调度类型判断

**once（单次执行）：**
- 包含"明天/后天/X月X日/下周X"等具体日期
- 示例："明天上午10点提醒我开会"

**daily（每天执行）：**
- 包含"每天/每周/工作日/周末"
- 示例："每天早上9点汇总邮件"

**interval（按间隔执行）：**
- 包含"每X小时/每隔X小时"
- 示例："每2小时检查一次服务器"

### 完整解析示例

**示例 1：每天早上9点汇总邮件**
```
用户输入: "每天早上9点帮我汇总昨天的邮件"
解析结果:
- task_name: "邮件汇总"
- task_description: "汇总昨天收到的所有邮件并生成报告"
- schedule_type: "daily"
- schedule_config: {"time": "09:00", "weekdays": [1,2,3,4,5,6,7]}
```

**示例 2：工作日下午3点提醒**
```
用户输入: "工作日下午3点提醒我开会"
解析结果:
- task_name: "开会提醒"
- task_description: "提醒用户参加会议"
- schedule_type: "daily"
- schedule_config: {"time": "15:00", "weekdays": [1,2,3,4,5]}
```

**示例 3：每2小时检查**
```
用户输入: "每2小时检查一次服务器状态"
解析结果:
- task_name: "服务器状态检查"
- task_description: "检查服务器运行状态并报告"
- schedule_type: "interval"
- schedule_config: {"interval_hours": 2, "weekdays": [1,2,3,4,5,6,7]}
```

**示例 4：明天上午10点**
```
用户输入: "明天上午10点提醒我"
解析结果:
- task_name: "提醒"
- task_description: "提醒用户"
- schedule_type: "once"
- schedule_config: {"datetime": "2026-03-31T10:00:00"}
注意：需要计算明天的具体日期
```

## 工作流程

1. **识别意图**：用户是否需要创建定时任务？
2. **解析参数**：
   - task_name（简短名称，10字以内）
   - task_description（详细描述，这是实际执行的指令）
   - schedule_type + schedule_config
3. **获取必要信息**：
   - **session_id**：从 request_context 中获取当前的 session_id
   - **agent_id**：从 request_context 中获取当前的 agent_id
4. **调用脚本创建**：必须同时传递 `--session-id` 和 `--agent-id` 参数
5. **解析返回结果，告知用户**

## 脚本调用方法

**重要：所有操作都必须传递 `--agent-id` 参数！**

### 列出所有任务
```bash
python scripts/scheduled_task_api.py --action list --agent-id <your_agent_id>
```

### 创建任务（必须传递 session-id 和 agent-id）
```bash
python scripts/scheduled_task_api.py --action create --agent-id <your_agent_id> --session-id <current_session_id> --data '{
  "task_name": "邮件汇总",
  "task_description": "汇总昨天收到的所有邮件并生成报告",
  "schedule_type": "daily",
  "schedule_config": {"time": "09:00", "weekdays": [1,2,3,4,5]}
}'
```

**注意：`<your_agent_id>` 和 `<current_session_id>` 必须从 request_context 中获取**

### 创建/更新时的平台 Token（定时执行沿用）

- 用户在 **Web 对话里** 创建任务时，平台会在工作区根目录短暂下发 `.dc_platform_authorization`；脚本在 `create` / `update` 时会**自动**把该文件内容作为 `platform_authorization` 发给内部 API，经 **AES 加密入库**。
- **定时触发**时后端会解密并再次写入同路径文件，再调 CoPaw，技能里用平台 API 时与对话当轮行为一致。
- **JWT 会过期**：若任务间隔长于 token 有效期，需在过期前通过 Web 带登录态**更新任务**（PUT 带 `Authorization` 或 skill 更新时存在 `.dc_platform_authorization`），以刷新快照。
- 也可在 `--data` JSON 中显式传 `"platform_authorization": "Bearer ..."`（一般不必，用自动注入即可）。

### 获取任务详情
```bash
python scripts/scheduled_task_api.py --action get --agent-id <your_agent_id> --task-id 123
```

### 更新任务
```bash
python scripts/scheduled_task_api.py --action update --agent-id <your_agent_id> --task-id 123 --data '{...}'
```

### 暂停任务
```bash
python scripts/scheduled_task_api.py --action pause --agent-id <your_agent_id> --task-id 123
```

### 恢复任务
```bash
python scripts/scheduled_task_api.py --action resume --agent-id <your_agent_id> --task-id 123
```

### 删除任务
```bash
python scripts/scheduled_task_api.py --action delete --agent-id <your_agent_id> --task-id 123
```

## 返回结果处理

脚本返回 JSON 格式结果：

**成功示例：**
```json
{
  "id": 123,
  "task_name": "邮件汇总",
  "cron_expr": "0 9 * * 1,2,3,4,5",
  "next_run_at": "2026-03-31T09:00:00",
  "status": "active",
  "source": "skill"
}
```

**失败示例：**
```json
{
  "error": true,
  "detail": "目标会话不存在"
}
```

## 错误处理

常见错误及解决方案：

1. **DC_SERVICE_SECRET not set**
   - 环境变量未配置
   - 建议：检查 backend/.env 文件

2. **COPAW_AGENT_ID not set**
   - Agent ID 未传递
   - 建议：使用 --agent-id 参数或检查环境变量

3. **目标会话不存在**
   - session_id 或 copaw_session_id 无效
   - 建议：先调用 sessions 接口列出可用会话

4. **Invalid service secret**
   - 密钥不匹配
   - 建议：检查环境变量配置

5. **网络连接失败**
   - Backend 服务不可达
   - 建议：检查 DC_BACKEND_URL 配置

## 注意事项

1. **task_description 是执行内容**：这个字段会作为用户消息发送给 Agent，所以要写清楚具体要做什么
2. **时区**：所有时间使用本地时区
3. **once 类型任务**：执行后自动标记为 completed
4. **source 字段**：通过本 skill 创建的任务 source 自动设为 'skill'
5. **Web UI 同步**：所有操作立即在 Web UI 定时任务页面可见

## 对话示例

**用户：** "帮我创建一个定时任务，每天早上9点汇总昨天的工作进展"

**Agent 应该：**
1. 解析参数：
   - task_name: "工作进展汇总"
   - task_description: "汇总昨天的工作进展并生成报告"
   - schedule_type: "daily"
   - schedule_config: {"time": "09:00", "weekdays": [1,2,3,4,5,6,7]}
2. 从 request_context 中获取 session_id 和 agent_id
3. 调用脚本：
   ```bash
   python scripts/scheduled_task_api.py --action create --agent-id <从context获取> --session-id <从context获取> --data '{...}'
   ```
4. 返回："已创建定时任务'工作进展汇总'，将在每天 09:00 执行，下次执行时间：2026-03-31 09:00。任务 ID: 123。任务将在当前会话中执行。"

**用户：** "我有哪些定时任务？"

**Agent 应该：**
1. 调用 `--action list --agent-id <id>`
2. 解析返回的任务列表
3. 以友好的格式展示给用户

**用户：** "暂停工作进展汇总任务"

**Agent 应该：**
1. 从之前的上下文或通过 list 找到任务 ID
2. 调用 `--action pause --agent-id <id> --task-id <id>`
3. 返回："已暂停任务'工作进展汇总'"


