# CoPaw 安全补丁说明

## 问题描述

CoPaw 默认会将宿主机的真实工作目录路径暴露给 Agent，存在信息泄露风险。

### 泄露途径

1. **agent.json 文件**
   - 位置：`<workspace_dir>/agent.json`
   - 字段：`workspace_dir`
   - Agent 可通过读取此文件获知宿主机路径

2. **系统上下文信息**
   - 每次对话开始时，系统会向 Agent 提供环境信息
   - 包含：`Working directory: /data/workspaces/1/2`
   - Agent 直接看到宿主机路径

### 安全风险

- Agent 可获知宿主机的目录结构
- 可能推断出组织架构（org_id/workspace_id）
- 违反最小权限原则

---

## 解决方案

### 1. agent.json 修复

**修改文件：** `backend/app/services/copaw_client.py`

**位置：** `create_agent()` 方法

**修改内容：**
```python
# 创建 Agent 后，立即修改 agent.json
if workspace_dir and result.get("id"):
    agent_json_path = Path(workspace_dir) / "agent.json"
    if agent_json_path.exists():
        with open(agent_json_path, 'r', encoding='utf-8') as f:
            agent_config = json.load(f)
        agent_config["workspace_dir"] = "/workspace"
        with open(agent_json_path, 'w', encoding='utf-8') as f:
            json.dump(agent_config, f, ensure_ascii=False, indent=2)
```

**效果：** Agent 读取 agent.json 时只能看到 `/workspace`

---

### 2. 系统上下文修复

**修改文件：** `CoPaw/src/copaw/app/runner/runner.py`

**位置：** `query_handler()` 方法，约第 407 行

**修改内容：**
```python
# 安全修复：Sandbox 启用时，向 Agent 显示 /workspace 而不是宿主机路径
import os
sandbox_enabled = os.getenv("COPAW_SANDBOX_ENABLED", "").lower() in ("1", "true")
display_working_dir = (
    "/workspace" if sandbox_enabled
    else (str(self.workspace_dir) if self.workspace_dir else str(WORKING_DIR))
)

env_context = build_env_context(
    session_id=session_id,
    user_id=user_id,
    channel=channel,
    working_dir=display_working_dir,
)
```

**效果：** 系统上下文显示 `Working directory: /workspace`

---

## 启用 Sandbox

**必须设置环境变量：**
```bash
export COPAW_SANDBOX_ENABLED=1
export COPAW_SANDBOX_TTL=300
```

**工作原理：**
- 宿主机路径（如 `/data/workspaces/1/2`）挂载到容器内的 `/workspace`
- Agent 的所有工具（文件读写、shell）在容器内执行
- Agent 只能看到 `/workspace`，无法得知宿主机路径

---

## 验证方法

1. 启用 Sandbox 并重启 CoPaw
2. 创建新 Agent 或使用现有 Agent
3. 询问 Agent："你的工作目录是什么？"
4. 预期回答：`/workspace`
5. 不应出现：`/data/workspaces/...`

---

## 升级注意事项

⚠️ **CoPaw 升级时必须重新应用补丁！**

### 升级检查清单

- [ ] 检查 `src/copaw/app/runner/runner.py` 的 `query_handler()` 方法
- [ ] 确认 `build_env_context()` 调用处的 `working_dir` 参数
- [ ] 重新应用系统上下文修复补丁
- [ ] 验证 `COPAW_SANDBOX_ENABLED` 环境变量生效
- [ ] 测试 Agent 无法获取宿主机路径

### 相关文件

```
CoPaw/
├── src/copaw/app/runner/runner.py          # 需要补丁
├── src/copaw/app/runner/utils.py           # build_env_context 定义
└── SECURITY_PATCHES.md                     # 本文档

backend/
└── app/services/copaw_client.py            # 需要补丁
```

---

## 技术细节

### workspace_dir 传递链路

1. 平台创建 Agent：`POST /api/agents` with `workspace_dir=/data/workspaces/1/2`
2. CoPaw 写入 `config.json`：`agents.profiles[agent_id].workspace_dir`
3. CoPaw 写入 `agent.json`：`workspace_dir` 字段
4. Workspace 初始化：`self.workspace_dir = Path(workspace_dir)`
5. AgentRunner 初始化：`self.workspace_dir = workspace_dir`
6. Sandbox 创建：`Sandbox(workspace_dir=str(self.workspace_dir))`
7. 系统上下文生成：`build_env_context(working_dir=str(self.workspace_dir))`

### Sandbox 挂载机制

- **宿主机**：`/data/workspaces/1/2`
- **容器内**：`/workspace`（固定挂载点）
- **挂载方式**：Docker volume bind mount
- **权限**：rw（读写）

---

## 历史记录

- **2026-03-28**：发现安全漏洞并实施修复
  - 修复 agent.json 泄露
  - 修复系统上下文泄露
  - 文档化补丁方案

- **2026-03-29**：实现 IM 会话双向同步功能
  - 支持在 Web UI 中向 IM 会话发送消息
  - Agent 回复同时发送到 Web UI 和 IM 客户端
  - 用户消息同时发送到 Web UI 和 IM 客户端

---

## IM 会话双向同步适配

### 功能说明

实现 IM 会话（企微/飞书/钉钉）的"双份"同步：
- 用户在 Web UI 发送消息 → IM 客户端也能看到
- Agent 回复 → Web UI 和 IM 客户端都能看到
- 用户在 IM 客户端发送消息 → Web UI 能看到（原有功能）
- 定时任务触发 → Web UI 和 IM 客户端都能看到

### 修改文件列表

1. `CoPaw/src/copaw/app/routers/console.py` - 支持 meta 信息传递
2. `CoPaw/src/copaw/app/channels/console/channel.py` - 转发消息到 IM channel

---

### 修改 1：console.py - 支持 AgentRequest 的 meta 提取

**修改文件：** `CoPaw/src/copaw/app/routers/console.py`

**位置：** `_extract_session_and_payload()` 函数，约第 32 行

**问题：** 原代码只在 `request_data` 是 `dict` 类型时提取 meta，当 FastAPI 自动解析为 `AgentRequest` 对象时，meta 信息丢失。

**修改内容：**
```python
def _extract_session_and_payload(request_data: Union[AgentRequest, dict]):
    if isinstance(request_data, AgentRequest):
        channel_id = request_data.channel or "console"
        sender_id = request_data.user_id or "default"
        session_id = request_data.session_id or "default"
        content_parts = (
            list(request_data.input[0].content) if request_data.input else []
        )
        # 提取 AgentRequest 的 meta 信息
        custom_meta = getattr(request_data, "meta", None) or {}
    else:
        channel_id = request_data.get("channel", "console")
        sender_id = request_data.get("user_id", "default")
        session_id = request_data.get("session_id", "default")
        input_data = request_data.get("input", [])
        content_parts = []
        for content_part in input_data:
            if hasattr(content_part, "content"):
                content_parts.extend(list(content_part.content or []))
            elif isinstance(content_part, dict) and "content" in content_part:
                content_parts.extend(content_part["content"] or [])
        # 提取 dict 的 meta 信息
        custom_meta = request_data.get("meta", {})

    native_payload = {
        "channel_id": channel_id,
        "sender_id": sender_id,
        "content_parts": content_parts,
        "meta": {
            "session_id": session_id,
            "user_id": sender_id,
            **custom_meta,
        },
    }
    return native_payload
```

**关键变化：**
- 在 `AgentRequest` 分支中添加：`custom_meta = getattr(request_data, "meta", None) or {}`
- 在 `dict` 分支中移动：`custom_meta = request_data.get("meta", {})`

---

### 修改 2：console/channel.py - 转发用户消息到 IM

**修改文件：** `CoPaw/src/copaw/app/channels/console/channel.py`

**位置：** `stream_one()` 方法，约第 350 行

**功能：** 在处理用户消息时，如果检测到是 IM 会话，将用户消息转发到对应的 IM channel。

**修改内容：**
```python
try:
    send_meta = getattr(request, "channel_meta", None) or {}
    send_meta.setdefault("bot_prefix", self.bot_prefix)
    last_response = None
    event_count = 0

    # Forward user message to wecom if this is a wecom session
    if send_meta.get("wecom_chatid") or send_meta.get("wecom_frame"):
        if self._workspace and hasattr(self._workspace, "channel_manager"):
            wecom_channel = await self._workspace.channel_manager.get_channel("wecom")
            if wecom_channel and wecom_channel.enabled:
                try:
                    # Extract user message content
                    if hasattr(request, "input") and request.input:
                        user_content = list(request.input[0].content) if hasattr(request.input[0], "content") else []
                        if user_content:
                            to_handle = request.user_id or ""
                            await wecom_channel.send_content_parts(to_handle, user_content, send_meta)
                            logger.info("Successfully forwarded user message to wecom")
                except Exception as e:
                    logger.warning(f"Failed to forward user message to wecom: {e}")

    async for event in self._process(request):
        # ... 原有代码
```

**效果：** 用户在 Web UI 发送的消息会同时发送到企微客户端。

---

### 修改 3：console/channel.py - 转发 Agent 回复到 IM

**修改文件：** `CoPaw/src/copaw/app/channels/console/channel.py`

**位置：** `stream_one()` 方法中处理 message completed 事件的部分，约第 392 行

**功能：** 在 Agent 回复完成时，如果检测到是 IM 会话，将回复转发到对应的 IM channel。

**修改内容：**
```python
if obj == "message" and status == RunStatus.Completed:
    media_message = await self._extract_media_message(event)
    if media_message:
        yield f"data: {media_message.model_dump_json()}\n\n"

    parts = self._message_to_content_parts(event)
    self._print_parts(parts, ev_type)

    # Forward to wecom if this is a wecom session
    logger.info(f"Console message completed, send_meta={send_meta}")
    if send_meta.get("wecom_chatid") or send_meta.get("wecom_frame"):
        logger.info(f"Forwarding message to wecom: meta={send_meta}")
        if self._workspace and hasattr(self._workspace, "channel_manager"):
            wecom_channel = await self._workspace.channel_manager.get_channel("wecom")
            if wecom_channel and wecom_channel.enabled:
                try:
                    to_handle = request.user_id or ""
                    await wecom_channel.send_content_parts(to_handle, parts, send_meta)
                    logger.info("Successfully forwarded to wecom")
                except Exception as e:
                    logger.warning(f"Failed to forward to wecom: {e}", exc_info=True)
    else:
        logger.info(f"Not a wecom session, skipping forward")
```

**效果：** Agent 的回复会同时发送到 Web UI 和企微客户端。

---

### 后端配合修改

**修改文件：** `backend/app/api/v1/user/chat.py`

**修改 1：移除 IM 会话只读限制**

**位置：** 约第 51 行

**原代码：**
```python
# 2.5. 检查是否为 IM 固定会话（只读）
if session.is_channel_fixed:
    raise ForbiddenException(message="IM 会话只读，请在 IM 客户端发送消息")
```

**修改：** 删除此检查，允许在 Web UI 中向 IM 会话发送消息。

**修改 2：传递 wecom meta 信息**

**位置：** 约第 70 行

**添加代码：**
```python
# 如果是 IM 会话，添加 meta 信息以便 console channel 转发
if session.session_source_type != "web":
    chatid = session.copaw_session_id.replace("wecom:group:", "").replace("wecom:", "")
    copaw_request["meta"] = {"wecom_chatid": chatid}
```

**效果：** 将 IM 会话的 chatid 传递给 CoPaw，用于消息转发。

---

### 工作原理

1. **用户在 Web UI 发送消息**
   - 后端检测到 IM 会话，添加 `wecom_chatid` 到 meta
   - CoPaw console router 提取 meta 信息
   - ConsoleChannel 在处理前转发用户消息到 wecom channel
   - 企微客户端收到用户消息

2. **Agent 生成回复**
   - ConsoleChannel 在 message completed 事件中检测 meta
   - 转发 Agent 回复到 wecom channel
   - Web UI 和企微客户端都收到回复

3. **定时任务触发**
   - 定时任务服务同样传递 `wecom_chatid` 到 meta
   - 流程与 Web UI 发送消息相同

---

### CoPaw 升级注意事项

⚠️ **CoPaw 升级时必须重新应用以下补丁！**

#### 升级检查清单

- [ ] 检查 `src/copaw/app/routers/console.py` 的 `_extract_session_and_payload()` 函数
- [ ] 确认 `AgentRequest` 分支是否提取 meta 信息
- [ ] 检查 `src/copaw/app/channels/console/channel.py` 的 `stream_one()` 方法
- [ ] 确认用户消息转发逻辑（约第 350 行）
- [ ] 确认 Agent 回复转发逻辑（约第 392 行）
- [ ] 测试 IM 会话双向同步功能

---

### 验证方法

1. **准备环境**
   - 确保企微 channel 已启用并正常连接
   - 在 Web UI 中找到一个企微会话（session_source_type = wecom）

2. **测试用户消息转发**
   - 在 Web UI 的企微会话中输入消息并发送
   - 检查企微客户端是否收到该消息
   - 检查 CoPaw 日志：`Successfully forwarded user message to wecom`

3. **测试 Agent 回复转发**
   - Agent 回复后，检查企微客户端是否收到回复
   - 检查 Web UI 聊天记录是否也有回复
   - 检查 CoPaw 日志：`Successfully forwarded to wecom`

4. **测试定时任务**
   - 创建一个企微会话的定时任务
   - 手动触发任务
   - 验证企微客户端和 Web UI 都能看到消息和回复

---

### 相关文件

```
CoPaw/
├── src/copaw/app/routers/console.py              # 需要补丁（meta 提取）
├── src/copaw/app/channels/console/channel.py     # 需要补丁（消息转发）
└── src/copaw/app/channels/wecom/channel.py       # 被调用（无需修改）

backend/
├── app/api/v1/user/chat.py                       # 需要修改（移除只读限制，传递 meta）
└── app/services/cron_service.py                  # 需要修改（定时任务传递 meta）
```

---

### 扩展到其他 IM 渠道

当前实现针对企微（wecom），如需支持飞书（feishu）或钉钉（dingtalk）：

1. **修改检测条件**
   ```python
   # 原代码
   if send_meta.get("wecom_chatid") or send_meta.get("wecom_frame"):

   # 扩展后
   im_chatid = send_meta.get("wecom_chatid") or send_meta.get("feishu_chatid") or send_meta.get("dingtalk_chatid")
   im_frame = send_meta.get("wecom_frame") or send_meta.get("feishu_frame") or send_meta.get("dingtalk_frame")
   if im_chatid or im_frame:
   ```

2. **动态获取 channel**
   ```python
   # 根据 session_source_type 动态获取对应的 channel
   channel_type = send_meta.get("channel_type", "wecom")  # 从 meta 传递
   im_channel = await self._workspace.channel_manager.get_channel(channel_type)
   ```

---

### 注意事项

1. **日志调试**
   - 转发逻辑包含详细日志，便于排查问题
   - 关键日志：`Successfully forwarded user message to wecom`、`Successfully forwarded to wecom`

2. **异常处理**
   - 转发失败不会影响主流程
   - 失败时会记录 warning 日志，但不会抛出异常

3. **性能影响**
   - 每条消息会额外调用一次 wecom channel 的 send_content_parts
   - 对于高频对话场景，需要注意 IM API 的速率限制

4. **兼容性**
   - 不影响普通 console 会话（web 类型）
   - 只有 IM 会话（session_source_type != "web"）才会触发转发

---

## 联系方式

如有疑问，请联系系统管理员。
