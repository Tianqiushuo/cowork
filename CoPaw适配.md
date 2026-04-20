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

- **2026-04-03**：广场 Agent 企微 IM 网关（CoPaw）
  - 网关企微 channel 经 `im-auth` 解析用户后，将对话 **HTTP 代理**到用户专属 Agent 的 `console/chat` SSE
  - 远端 Agent 的 meta 去掉 `wecom_frame`；**ConsoleChannel** 识别广场场景后 **不再**向本机 wecom 重复转发，由网关侧 `on_event_message_completed` 回推
  - 企微侧：入站图片/语音/视频/文件下载、**WS 分片上传**发媒体、`send_message` 长耗时单聊路径、WS 保活与轮次结束拉活
  - 详见下文「2026-04-03 广场 Agent 企微 IM（CoPaw 侧）」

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
2. `CoPaw/src/copaw/app/channels/console/channel.py` - 转发消息到 IM channel；**广场网关**场景下完成事件转发规则见「2026-04-03 广场 Agent 企微 IM」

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
- [ ] 确认 Agent 回复转发逻辑（约第 408 行起）：含 **`has_wecom_route` / `plaza_wecom_hint`** 的广场分流（见「2026-04-03 广场 Agent 企微 IM」）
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
├── src/copaw/app/channels/console/channel.py     # 需要补丁（消息转发 + 广场分流）
├── src/copaw/app/channels/manager.py             # 企微 channel 为 dict 时默认合并 WecomConfig
├── src/copaw/app/channels/renderer.py            # 工具输出媒体块 / internal_tools（如 view_image）
├── src/copaw/app/routers/config.py               # 单渠道热更新用 model_copy，避免 agent.json 嵌套字段丢失
└── src/copaw/app/channels/wecom/channel.py       # 广场代理、媒体上下行、im-auth 扩展等（见专节）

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

## CoPaw 沙盒功能修复适配

### 问题描述

CoPaw 升级后（当前版本对比 CoPaw_old），**沙盒（Sandbox）功能被完全删除**，导致工具调用（shell 命令、文件操作等）直接在宿主机执行，存在严重安全隐患：

1. **无隔离执行**：Agent 的工具调用直接在宿主机通过 `subprocess` 执行
2. **配置失效**：虽然 `.env` 中保留了 `COPAW_SANDBOX_ENABLED=1`，但代码中只用于修改显示路径
3. **安全风险**：提示词注入或恶意指令直接威胁宿主机

### 解决方案

从 CoPaw_old 恢复沙盒功能代码，确保工具调用在 Docker 容器中执行。

**核心原则**：沙盒启用但不可用时，**必须失败**而不是回退到宿主机执行。

---

### 修改文件列表

1. `CoPaw/src/copaw/app/runner/_sandbox_recovery.py` - **新增** - 沙盒故障恢复模块
2. `CoPaw/src/copaw/config/context.py` - **修改** - 添加沙盒上下文变量
3. `CoPaw/src/copaw/agents/tools/shell.py` - **修改** - 添加沙盒路由逻辑
4. `CoPaw/src/copaw/agents/tools/file_io.py` - **可选修改** - 如需沙盒化文件操作
5. `CoPaw/src/copaw/app/runner/runner.py` - **修改** - 添加沙盒生命周期管理

---

### 修改 1：_sandbox_recovery.py（新增文件）

**文件路径：** `CoPaw/src/copaw/app/runner/_sandbox_recovery.py`

**来源：** 从 `CoPaw_old/src/copaw/app/runner/_sandbox_recovery.py` 复制

**功能：** 当沙盒容器崩溃或不可用时，销毁并重建沙盒容器

**关键代码：**
```python
async def recover_sandbox() -> Any:
    """Destroy the current runner's sandbox and recreate it."""
    from ..agent_context import get_current_agent_id
    agent_id = get_current_agent_id()
    # ... 通过 MultiAgentManager 获取当前 runner，销毁并重建沙盒
    runner._destroy_sandbox()
    await asyncio.to_thread(runner._init_sandbox)
    return runner._sandbox
```

**安全要点：**
- 恢复失败时返回 `None`，调用方必须处理失败情况
- 不允许回退到宿主机执行

---

### 修改 2：context.py - 添加沙盒上下文变量

**文件路径：** `CoPaw/src/copaw/config/context.py`

**位置：** 在 `current_recent_max_bytes` 之前添加

**修改内容：**
```python
from typing import Any

# Context variable to store the current agent's sandbox instance
current_sandbox: ContextVar[Any] = ContextVar(
    "current_sandbox",
    default=None,
)


def get_current_sandbox() -> Any:
    """Get the current agent's sandbox instance from context."""
    return current_sandbox.get()


def set_current_sandbox(sandbox: Any) -> None:
    """Set the current agent's sandbox instance in context."""
    current_sandbox.set(sandbox)
```

**作用：**
- 通过 `ContextVar` 在同一会话中传递沙盒实例
- 工具函数通过 `get_current_sandbox()` 获取当前沙盒

---

### 修改 3：shell.py - 添加沙盒路由逻辑

**文件路径：** `CoPaw/src/copaw/agents/tools/shell.py`

**修改 1：添加 logging 导入（确保存在）**
```python
import logging  # 确保这行存在
logger = logging.getLogger(__name__)
```

**修改 2：在 `execute_shell_command()` 开头添加沙盒路由**

**位置：** `cmd = (command or "").strip()` 之后

**修改内容：**
```python
    cmd = (command or "").strip()

    # Route through sandbox container when enabled.
    if os.getenv("COPAW_SANDBOX_ENABLED", "").lower() in ("1", "true"):
        from ...config.context import get_current_sandbox, set_current_sandbox

        sandbox = get_current_sandbox()
        if sandbox is None:
            # 安全失败：沙盒未初始化，返回错误而不是回退
            return ToolResponse(
                content=[
                    TextBlock(
                        type="text",
                        text="Sandbox is not available. Shell execution "
                        "is disabled for security.",
                    ),
                ],
            )

        for attempt in range(2):
            try:
                # 在沙盒容器中执行命令
                raw = await asyncio.to_thread(
                    sandbox.call_tool, "run_shell_command", {"command": cmd},
                )
                text_parts = []
                if isinstance(raw, dict):
                    for item in raw.get("content", []):
                        if isinstance(item, dict) and "text" in item:
                            text_parts.append(item["text"])
                text = "\n".join(text_parts) if text_parts else str(raw)
                return ToolResponse(
                    content=[TextBlock(type="text", text=text)],
                )
            except Exception as exc:
                if attempt == 0:
                    # 第一次失败：尝试恢复沙盒
                    logger.warning("Sandbox call failed, recreating: %s", exc)
                    from ...app.runner._sandbox_recovery import recover_sandbox
                    sandbox = await recover_sandbox()
                    if sandbox is None:
                        # 恢复失败，返回错误
                        return ToolResponse(
                            content=[
                                TextBlock(
                                    type="text",
                                    text=f"Sandbox error: {exc}",
                                )
                            ],
                        )
                    set_current_sandbox(sandbox)
                    continue
                # 第二次失败：返回错误
                return ToolResponse(
                    content=[
                        TextBlock(type="text", text=f"Sandbox error: {exc}")
                    ],
                )

    # 只有沙盒未启用时才走本地执行
```

**安全要点：**
- 沙盒启用但 `sandbox is None` → 返回错误
- 沙盒调用失败 → 尝试恢复（最多2次），恢复失败 → 返回错误
- **绝不回退到宿主机执行**

---

### 修改 4：runner.py - 添加沙盒生命周期管理

**文件路径：** `CoPaw/src/copaw/app/runner/runner.py`

**修改 1：`__init__` 方法添加沙盒字段**

**位置：** 第 79 行之后

```python
        self._task_tracker = task_tracker
        self._sandbox = None  # Per-workspace sandbox (lazy, on first query)
        self._sandbox_last_activity = 0.0  # Last query timestamp
        self._sandbox_in_use = False  # True while query_handler is running
```

**修改 2：添加沙盒生命周期方法**

**位置：** `_is_approval()` 函数之后，`_resolve_pending_approval()` 之前

```python
    # ---- Sandbox lifecycle ------------------------------------------------

    def _init_sandbox(self) -> None:
        """Create and start a per-workspace sandbox container."""
        import threading
        from agentscope_runtime.sandbox.box.sandbox import Sandbox

        sandbox = Sandbox(
            workspace_dir=str(self.workspace_dir if self.workspace_dir else WORKING_DIR),
        )
        sandbox.__enter__()
        self._sandbox = sandbox
        self._sandbox_last_activity = time.time()
        logger.info("Sandbox ready for agent %s (container: %s)", self.agent_id, sandbox.sandbox_id)
        # Start background TTL monitor
        threading.Thread(
            target=self._sandbox_ttl_monitor,
            daemon=True,
            name=f"sandbox-ttl-{self.agent_id}",
        ).start()

    def _sandbox_ttl_monitor(self) -> None:
        """Background thread: destroy sandbox when idle > TTL."""
        ttl = int(os.getenv("COPAW_SANDBOX_TTL", "300"))
        check_interval = max(ttl // 4, 15)
        while self._sandbox is not None:
            time.sleep(check_interval)
            if self._sandbox_in_use:
                self._sandbox_last_activity = time.time()
                continue
            idle = time.time() - self._sandbox_last_activity
            if idle >= ttl:
                logger.info("Sandbox TTL expired for agent %s (idle %.0fs), destroying.", self.agent_id, idle)
                self._destroy_sandbox()
                break

    def _destroy_sandbox(self) -> None:
        """Stop and release the sandbox container."""
        if self._sandbox is not None:
            try:
                self._sandbox.__exit__(None, None, None)
            except Exception as exc:
                logger.warning("Error stopping sandbox for agent %s: %s", self.agent_id, exc)
            self._sandbox = None

    async def _ensure_sandbox(self) -> None:
        """Lazily init sandbox on first query, or recreate after TTL/kill."""
        if os.getenv("COPAW_SANDBOX_ENABLED", "").lower() not in ("1", "true"):
            return
        if self._sandbox is not None:
            alive = await asyncio.to_thread(self._is_container_alive)
            if alive:
                return
            logger.warning("Sandbox container dead for agent %s, recreating...", self.agent_id)
            self._destroy_sandbox()
        logger.info("Starting sandbox for agent %s...", self.agent_id)
        await asyncio.to_thread(self._init_sandbox)

    def _is_container_alive(self) -> bool:
        """Check if the sandbox container is still running."""
        try:
            info = self._sandbox.get_info()
            if not info:
                return False
            container_id = info.get("container_id")
            if not container_id:
                return False
            status = self._sandbox.manager_api.client.get_status(container_id)
            return status == "running"
        except Exception:
            return False

    def stop_sandbox(self) -> None:
        """Stop the sandbox container if running."""
        if self._sandbox is not None:
            try:
                self._sandbox.__exit__(None, None, None)
            except Exception as exc:
                logger.warning("Error stopping sandbox for agent %s: %s", self.agent_id, exc)
            self._sandbox = None
```

**修改 3：`query_handler` 开头添加沙盒初始化**

**位置：** `query_handler()` 方法开头

```python
    async def query_handler(self, msgs, request: AgentRequest = None, **kwargs):
        """Handle agent query."""
        # Lazy sandbox init: create container on first query
        await self._ensure_sandbox()
        self._sandbox_in_use = True
        self._sandbox_last_activity = time.time()

        # Set sandbox in context so shell tools can use it
        from ...config.context import set_current_sandbox
        set_current_sandbox(self._sandbox)
        
        # ... 原有代码 ...
```

**修改 4：`finally` 块中释放沙盒**

**位置：** `query_handler()` 的 `finally` 块

```python
        finally:
            # Release sandbox in-use flag and refresh TTL
            self._sandbox_in_use = False
            self._sandbox_last_activity = time.time()
            
            if agent is not None and session_state_loaded:
                # ... 原有代码 ...
```

---

### 环境变量配置

**必须设置（在启动 copaw app 前）：**

```bash
# 启用沙盒
export COPAW_SANDBOX_ENABLED=1

# 沙盒空闲超时时间（秒）
export COPAW_SANDBOX_TTL=300

# Docker 镜像配置（可选，使用默认值）
export RUNTIME_SANDBOX_REGISTRY=agentscope-registry.ap-southeast-1.cr.aliyuncs.com
export RUNTIME_SANDBOX_IMAGE_NAMESPACE=agentscope
export RUNTIME_SANDBOX_IMAGE_TAG=latest
```

---

### 工作原理

```
用户发送消息
    ↓
AgentRunner.query_handler()
    ├── _ensure_sandbox()          # 懒加载：第一次查询时创建沙盒容器
    ├── set_current_sandbox()      # 将沙盒注入上下文
    ↓
Agent 处理消息
    ↓
工具调用（如 shell_command）
    ├── 检查 COPAW_SANDBOX_ENABLED
    ├── get_current_sandbox()      # 从上下文获取沙盒
    ├── sandbox.call_tool()        # 在 Docker 容器中执行
    └── 结果返回
    ↓
finally:
    释放沙盒使用标志，刷新 TTL
```

**沙盒容器生命周期：**
1. **懒加载**：第一次查询时才创建
2. **TTL 监控**：后台线程每 75 秒检查空闲时间
3. **自动销毁**：空闲超过 300 秒自动销毁
4. **故障恢复**：容器崩溃时自动重建（最多 2 次尝试）

---

### CoPaw 升级注意事项

⚠️ **CoPaw 升级时必须重新应用以下补丁！**

#### 升级检查清单

- [ ] 检查 `src/copaw/app/runner/_sandbox_recovery.py` 文件是否存在
- [ ] 检查 `src/copaw/config/context.py` 是否有 `current_sandbox` 上下文变量
- [ ] 检查 `src/copaw/agents/tools/shell.py` 是否有沙盒路由逻辑
- [ ] 检查 `src/copaw/agents/tools/shell.py` 是否有 `import logging`
- [ ] 检查 `src/copaw/app/runner/runner.py` 是否有沙盒生命周期方法
- [ ] 确认 `__init__` 中初始化了 `_sandbox`、`_sandbox_last_activity`、`_sandbox_in_use`
- [ ] 确认 `query_handler` 开头调用了 `_ensure_sandbox()` 和 `set_current_sandbox()`
- [ ] 确认 `finally` 块中释放了沙盒标志
- [ ] 测试工具调用是否在 Docker 容器中执行（`docker ps` 查看容器）

---

### 验证方法

1. **检查沙盒容器是否创建**
   ```bash
   docker ps | grep agentscope
   # 应该看到类似：agentscope/agentscope-runtime:latest
   ```

2. **检查日志**
   ```bash
   # 启动时应该看到：
   "Sandbox ready for agent xxx (container: yyy)"
   
   # 查询时应该看到容器活动
   ```

3. **测试工具调用**
   - 在 Chat 中让 Agent 执行 `pwd`
   - 应该返回 `/workspace`（容器内路径）
   - 不应返回宿主机路径

4. **测试沙盒故障**
   - 手动删除沙盒容器：`docker rm -f <container_id>`
   - 再次查询，应该自动重建沙盒
   - 日志应显示：`"Sandbox container dead for agent xxx, recreating..."`

5. **测试安全失败**
   - 设置 `COPAW_SANDBOX_ENABLED=1`
   - 修改代码让沙盒初始化失败（如错误的镜像名）
   - 工具调用应该返回错误，而不是在宿主机执行

---

### 相关文件

```
CoPaw/
├── src/copaw/app/runner/_sandbox_recovery.py       # 新增：故障恢复
├── src/copaw/config/context.py                     # 修改：沙盒上下文
├── src/copaw/agents/tools/shell.py                 # 修改：沙盒路由
└── src/copaw/app/runner/runner.py                  # 修改：生命周期管理

agentscope_runtime (pip 包)
└── sandbox/box/sandbox.py                          # Docker 容器管理
```

---

### 历史记录

- **2026-03-31**：修复 CoPaw 沙盒功能被删除的问题
  - 新增 `_sandbox_recovery.py` 故障恢复模块
  - 恢复 `current_sandbox` 上下文变量
  - 恢复 shell 工具的沙盒路由逻辑
  - 恢复 runner 的沙盒生命周期管理
  - 确保安全失败：沙盒不可用时绝不回退到宿主机

---

## 联系方式

如有疑问，请联系系统管理员。

---

## 2026-04-02 CoPaw 升级适配 - 路径映射与工具宿主机执行

### 问题描述

CoPaw 升级后出现三个问题：
1. `sandbox_tools.py` 硬编码了 `/root/cowork-sundray/workspaces/default`，破坏了 user+agent 对应独立 workspace 的隔离设计
2. 内置工具默认使用宿主机路径，但 Agent 传入容器路径（`/workspace/...`），导致文件找不到
3. `write_file`、`append_file`、`get_current_time`、`send_file_to_user` 调用容器内 HTTP 端点返回 404（容器内无这些端点）

### 修改文件列表

1. `CoPaw/src/copaw/agents/tools/path_mapper.py` — **新增** — 统一路径映射函数
2. `CoPaw/src/copaw/agents/tools/sandbox_tools.py` — **修改** — 移除 default 硬编码，工具改为宿主机执行
3. `CoPaw/src/copaw/agents/tools/file_io.py` — **修改** — `_resolve_file_path()` 支持容器路径
4. `CoPaw/src/copaw/agents/tools/file_search.py` — **修改** — `_resolve_search_root()` 支持容器路径
5. `CoPaw/src/copaw/agents/tools/shell.py` — **修改** — `cwd` 参数支持容器路径
6. `CoPaw/src/copaw/agents/tools/browser_control.py` — **修改** — `_resolve_output_path()` 支持容器路径
7. `CoPaw/src/copaw/app/runner/runner.py` — **修改** — `query_handler` 中设置 workspace_dir context

---

### 修改 1：path_mapper.py（新增文件）

**文件路径：** `CoPaw/src/copaw/agents/tools/path_mapper.py`

**功能：** 统一的容器路径 ↔ 宿主机路径转换，含路径遍历防护

```python
def map_container_to_host_path(container_path: str) -> str:
    """将容器路径转换为宿主机路径"""
    path = Path(container_path).expanduser()

    # 绝对路径且不是 /workspace，直接返回
    if path.is_absolute() and not str(path).startswith("/workspace"):
        return str(path)

    workspace_dir = get_current_workspace_dir() or WORKING_DIR
    workspace_dir_abs = Path(workspace_dir).resolve()

    if str(path).startswith("/workspace"):
        relative = str(path).removeprefix("/workspace").lstrip("/")
        host_path = (workspace_dir_abs / relative).resolve()
    else:
        host_path = (workspace_dir_abs / path).resolve()

    # 防止路径遍历
    try:
        host_path.relative_to(workspace_dir_abs)
    except ValueError:
        raise ValueError(f"Path traversal detected: {container_path}")

    return str(host_path)

def map_host_to_container_path(host_path: str) -> str:
    """将宿主机路径转换为容器路径"""
    workspace_dir = get_current_workspace_dir() or WORKING_DIR
    workspace_dir_abs = Path(workspace_dir).resolve()
    host_path_abs = Path(host_path).resolve()
    try:
        relative = host_path_abs.relative_to(workspace_dir_abs)
        return f"/workspace/{relative}"
    except ValueError:
        return str(host_path_abs)
```

---

### 修改 2：sandbox_tools.py — 移除 default 硬编码 + 工具改宿主机执行

**文件路径：** `CoPaw/src/copaw/agents/tools/sandbox_tools.py`

**修改点 1：** 移除 default 目录硬编码

```python
# 修改前
workspace_dir = "/root/cowork-sundray/workspaces/default"

# 修改后
from copaw.constant import WORKING_DIR
workspace_dir = str(WORKING_DIR)
```

**修改点 2：** `write_file`、`append_file`、`get_current_time`、`send_file_to_user` 从调用容器 HTTP 端点改为宿主机直接执行

```python
# 修改前（会 404）
def write_file(path: str, content: str) -> dict:
    return _call_tool_endpoint("write_file", {"path": path, "content": content})

# 修改后
def write_file(path: str, content: str) -> dict:
    """写入文件 - 宿主机执行"""
    try:
        host_path = _safe_path(path)
        os.makedirs(os.path.dirname(host_path), exist_ok=True)
        with open(host_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return {"content": [{"type": "text", "text": f"File written: {path}"}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}

def append_file(path: str, content: str) -> dict:
    """追加文件 - 宿主机执行"""
    try:
        host_path = _safe_path(path)
        os.makedirs(os.path.dirname(host_path), exist_ok=True)
        with open(host_path, 'a', encoding='utf-8') as f:
            f.write(content)
        return {"content": [{"type": "text", "text": f"Content appended: {path}"}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}

def get_current_time() -> dict:
    """获取当前时间 - 宿主机执行"""
    from datetime import datetime
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {"content": [{"type": "text", "text": now}]}

def send_file_to_user(file_path: str) -> dict:
    """发送文件给用户 - 宿主机执行"""
    try:
        host_path = _safe_path(file_path)
        if not os.path.exists(host_path):
            return {"content": [{"type": "text", "text": f"Error: File not found: {file_path}"}]}
        return {"content": [{"type": "text", "text": f"File ready to send: {file_path}"}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

---

### 修改 3：file_io.py — `_resolve_file_path()` 支持容器路径

**文件路径：** `CoPaw/src/copaw/agents/tools/file_io.py`

```python
def _resolve_file_path(file_path: str) -> str:
    from .path_mapper import map_container_to_host_path

    # 处理容器路径 (/workspace/...)
    if str(file_path).startswith("/workspace"):
        return map_container_to_host_path(file_path)

    path = Path(file_path).expanduser()
    if path.is_absolute():
        return str(path)
    else:
        workspace_dir = get_current_workspace_dir() or WORKING_DIR
        return str(workspace_dir / file_path)
```

---

### 修改 4：file_search.py — `_resolve_search_root()` 支持容器路径

**文件路径：** `CoPaw/src/copaw/agents/tools/file_search.py`

```python
def _resolve_search_root(path, require_dir=False):
    if path:
        resolved_path = _resolve_file_path(path)  # 已支持容器路径
        search_root = Path(resolved_path)
    else:
        search_root = get_current_workspace_dir() or WORKING_DIR
    # ... 原有验证逻辑
```

---

### 修改 5：shell.py — `cwd` 参数支持容器路径

**文件路径：** `CoPaw/src/copaw/agents/tools/shell.py`

```python
if cwd is not None:
    from .path_mapper import map_container_to_host_path
    if str(cwd).startswith("/workspace"):
        working_dir = Path(map_container_to_host_path(str(cwd)))
    else:
        working_dir = cwd
else:
    working_dir = get_current_workspace_dir() or WORKING_DIR
```

---

### 修改 6：browser_control.py — `_resolve_output_path()` 支持容器路径

**文件路径：** `CoPaw/src/copaw/agents/tools/browser_control.py`

```python
def _resolve_output_path(path: str) -> str:
    from .path_mapper import map_container_to_host_path

    if str(path).startswith("/workspace"):
        return map_container_to_host_path(path)

    if Path(path).is_absolute():
        return path
    base_dir = (get_current_workspace_dir() or WORKING_DIR) / "browser"
    base_dir.mkdir(parents=True, exist_ok=True)
    return str(base_dir / path)
```

---

### 修改 7：runner.py — 设置 workspace_dir context

**文件路径：** `CoPaw/src/copaw/app/runner/runner.py`

**位置：** `query_handler()` 方法开头

```python
from ...config.context import set_current_sandbox, set_current_workspace_dir
set_current_sandbox(self._sandbox)
set_current_workspace_dir(self.workspace_dir)  # 新增这行
```

**作用：** 确保 `get_current_workspace_dir()` 在工具函数中返回正确的工作区路径（如 `/data/workspace/1/49`），而不是 None。

---

### CoPaw 升级检查清单

- [ ] 检查 `sandbox_tools.py` 是否有 default 目录硬编码
- [ ] 检查 `sandbox_tools.py` 中 `write_file`、`append_file`、`get_current_time`、`send_file_to_user` 是否调用了不存在的 HTTP 端点
- [ ] 检查 `path_mapper.py` 是否存在
- [ ] 检查 `file_io.py` 的 `_resolve_file_path()` 是否处理 `/workspace` 前缀
- [ ] 检查 `runner.py` 的 `query_handler()` 是否调用了 `set_current_workspace_dir()`
- [ ] 测试 `read_file`、`write_file` 等工具是否能正确操作文件

---

### 历史记录

- **2026-04-02**：CoPaw 升级适配
  - 新增 `path_mapper.py` 路径映射模块
  - 移除 `sandbox_tools.py` 中 default 目录硬编码
  - 将 `write_file`、`append_file`、`get_current_time`、`send_file_to_user` 改为宿主机执行
  - 所有内置工具集成容器路径映射
  - `runner.py` 添加 `set_current_workspace_dir()` 调用

- **2026-04-02**：隐藏 Skills 路径信息
  - 修改文件：`CoPaw/src/copaw/agents/react_agent.py`
  - 位置：`_register_skills()` 方法末尾
  - 修改内容：覆盖 `toolkit._agent_skill_template`，将绝对路径改为相对路径
  - 效果：Agent 看到 `workspace/skills/{name}/SKILL.md` 而不是 `/data/workspaces/1/29/skills/{name}/SKILL.md`

- **2026-04-02**：企微 IM 与数字同事平台鉴权（Web + IM Token）
  - 提交：`f6c2720`、`21ce0d6`、`1fc986c`、`c02c34a`（见下文专节）

- **2026-04-03**：广场 Agent 企微 IM（CoPaw 网关 + 控制台分流 + 媒体/配置）
  - 提交：`ec91b397` … `253ff2a2`（完整表见「2026-04-03 广场 Agent 企微 IM（CoPaw 侧）」）

---

## 2026-04-02 企微 IM 与数字同事平台鉴权（Web + IM Token）

以下变更对应提交（按时间顺序）：

| 提交 | 说明 |
|------|------|
| `f6c2720b46f405e2c9e3a64fe74fb3b960e9fc41` | web+IM token 处理：BaseChannel 钩子、企微 channel 调 `/im-auth`/`/clear-im-auth`、WecomConfig 字段、`.env` 示例 |
| `21ce0d6ad6e7b60e141845f63bd921d163bb46b8` | 企微 token 创建：`from_config` 回退环境变量、跳过 im-auth 时的 debug 日志 |
| `1fc986c1ef75515a216e8741442141cd55bb118d` | 企微 token 创建2：`.env` 注释（端口/主机）、im-auth 非 200 日志带 URL |
| `c02c34a215712cd40f93df366698babec68c2bf1` | 企微 token 创建3：WebSocket 断连时用 `send_message` 按 chatid 兜底发 Markdown |

### 背景与目标

- 企微侧用户以 **userid** 进入会话；数字同事平台以 **user_code** 等与组织、工作区绑定。
- 在企微消息进入 Agent 处理前，由 CoPaw **调用后端 internal 接口** 完成校验并拿到短期 **Authorization**，写入本轮请求的 `meta`（`dc_platform_authorization`），供后续请求平台 API（含 Web 控制台与 IM 同源逻辑）使用。
- 一轮 Agent 处理结束后调用 **`/clear-im-auth`** 清理后端侧为该 Agent 写入的临时授权文件（与后端 `platform_auth` 设计配套）。

### CoPaw 修改文件总览

| 文件 | 变更类型 |
|------|----------|
| `CoPaw/.env` | 增加/注释 `WECOM_DC_INTERNAL_BASE`、`WECOM_DC_SERVICE_SECRET`（**勿将真实密钥提交 Git**） |
| `CoPaw/src/copaw/config/config.py` | `WecomConfig` 增加 `dc_internal_wecom_base`、`dc_resolve_user_url`、`dc_service_secret` |
| `CoPaw/src/copaw/app/channels/base.py` | 处理循环 `finally` 中调用 `_after_agent_round_for_payload_meta`；新增可被子类覆盖的空钩子 |
| `CoPaw/src/copaw/app/channels/wecom/channel.py` | 数字同事 im-auth/clear、错误文案、配置推导、`from_config` 回退 env、HTTP 日志、WS 断连兜底发送 |

---

### 1. `config.py` — `WecomConfig` 扩展

**文件：** `CoPaw/src/copaw/config/config.py`

在 `WecomConfig`（继承 `BaseChannelConfig`）中新增字段（默认空字符串）：

- **`dc_internal_wecom_base`**：数字同事后端 `internal/wecom` 的**基 URL**（不含尾斜杠），实际请求为 `{base}/im-auth` 与 `{base}/clear-im-auth`。
- **`dc_resolve_user_url`**：兼容旧配置；若只配置了 `.../resolve-user` 形式的 URL，可通过去掉后缀推导与 `dc_internal_wecom_base` 等价的基路径。
- **`dc_service_secret`**：与后端服务间认证一致，请求头 **`X-Service-Secret`**（与 `backend` 的 `COPAW_SERVICE_SECRET` 等配置对齐）。

Workspace YAML 里可写上述字段；未写时由 `wecom/channel.py` 的 `from_env` / **`from_config`**（加载 workspace 渠道配置时）回退到进程环境变量（见下）。

---

### 2. `base.py` — 每轮 Agent 结束后的 meta 钩子

**文件：** `CoPaw/src/copaw/app/channels/base.py`

- 在两处处理用户消息的异步流程里，在原有 `try/except` 之后增加 **`finally`**，统一执行：
  - `await self._after_agent_round_for_payload_meta(send_meta)`
- 新增方法：
  - **`async def _after_agent_round_for_payload_meta(self, send_meta: Optional[Dict[str, Any]]) -> None`**
  - 基类默认为空实现；**子类可覆盖**，用于在「一轮」处理结束后做清理（企微 channel 用于调用 `clear-im-auth`）。

这样无论本轮是正常结束还是异常路径，只要在流程里带了 `send_meta`，都有机会执行清理逻辑。

---

### 3. `wecom/channel.py` — 数字同事 im-auth / clear-im-auth 与发送兜底

#### 3.1 依赖与模块级辅助

- 增加 **`import httpx`**，用于异步 POST internal 接口。
- 模块级中文固定回复字符串（与后端 internal 语义对齐），例如：
  - 用户未找到、多账号、平台不可用、组织不匹配、工作区未绑定、账号停用等。
- **`_wecom_dc_internal_base_url(internal_base, legacy_resolve_url)`**：
  - 若 `WECOM_DC_INTERNAL_BASE`（或配置字段）非空，规范化（去尾 `/`）后返回；
  - 否则若 `legacy_resolve_url` 以 `/resolve-user` 结尾，则去掉该后缀作为基 URL；
  - 都为空则返回 `""`，后续 **静默跳过** im-auth（`21ce0d6` 起在 debug 中说明需配置 env 或 YAML）。

#### 3.2 `WecomChannel` 构造与配置来源

- 构造函数新增参数：`dc_internal_wecom_base`、`dc_resolve_user_url`、`dc_service_secret`，在 `__init__` 内用 `_wecom_dc_internal_base_url` 归一化得到 **`self._dc_internal_wecom_base`**，以及 **`self._dc_service_secret`**。
- **`from_env`**：从 `WECOM_DC_INTERNAL_BASE`、`WECOM_DC_RESOLVE_USER_URL`、`WECOM_DC_SERVICE_SECRET` 读取。
- **`from_config`（`21ce0d6` 及后续）**：Workspace YAML 里 **`dc_*` 常为空**。逻辑改为：先读 config 上的三个字段；**任一为空则回退到与 `from_env` 相同的环境变量**。避免「YAML 带了空字符串导致永远不读 env、im-auth 被静默跳过」的问题。

#### 3.3 `_dc_platform_wecom_prepare_meta(sender_id, meta)`

在企微侧收到消息、准备进入 Agent 前调用（在发送「处理中」等逻辑之前）：

- 若 **`_dc_internal_wecom_base` 或 `_dc_service_secret` 为空**：返回 `None`（不拦截）；`21ce0d6` 起打 **debug** 说明需配置。
- 从 **`self._workspace.agent_id`** 取当前 Agent ID；缺失则返回「当前智能体未绑定数字工作区」类文案。
- **POST** `{base}/im-auth`，JSON：`{"wecom_userid": sender_id}`，请求头：
  - `X-Service-Secret`: secret
  - `X-Agent-Id`: agent_id
- 响应处理概要：
  - **`status == "ok"`**：将返回的 `authorization` 写入 **`meta["dc_platform_authorization"]`**，并设 **`meta["_dc_im_auth_cleanup"] = True`**，返回 `None` 表示继续走 Agent。
    - **广场网关（2026-04-03）**：若响应体含非空 **`target_agent_id`**，同时写入 **`meta["dc_target_agent_id"]`** 与 **`meta["dc_clear_target_agent_id"]`**。后续 `_consume_one_request` 发现该字段则 **不走本机 `super()._consume_one_request`**，改为 HTTP 调用用户 Agent 的 `console/chat`（见「广场 Agent 企微 IM」）。
  - 若存在非空 **`user_message`**：优先将该字符串作为 **直接回复用户的文案** 返回（不进入 Agent）。
  - **`not_found` / `ambiguous` / `org_mismatch` / `workspace_not_found` / `user_inactive`**：返回对应中文固定句，由上层 **直接发企微文本** 并 **return**，不进入 Agent。
  - **`template_unavailable` / `provision_failed`**（2026-04-03）：分别映射为固定中文提示（模板不可用 / 开通失败类文案）。
  - 网络错误、非 200、非法 JSON、未知 status：返回「暂时无法连接平台服务」类文案。
- **`1fc986c`**：非 200 的 **warning** 日志增加 **`im_auth_url`** 全文，并提示应为 **POST `/api/v1/internal/wecom/im-auth`**，若经网关需放行该路径（便于排查 404/反代错误）。

#### 3.4 `_after_agent_round_for_payload_meta`（企微覆盖）

- 先 `await super()._after_agent_round_for_payload_meta(send_meta)`。
- 若 `send_meta` 无 **`_dc_im_auth_cleanup`** 则返回。
- 否则 **POST** `{base}/clear-im-auth`，请求头同样带 `X-Service-Secret`、`X-Agent-Id`（网关 **`agent_id`**）。
- **广场场景（2026-04-03）**：若 `send_meta` 含 **`dc_clear_target_agent_id`**（与用户专属 Agent 一致），额外设置请求头 **`X-Target-Agent-Id`**，便于后端清理 **目标 Agent** 侧临时授权，而非仅网关 Agent。
- 异常仅打 warning，不抛给上层。

#### 3.5 WebSocket 断连时按 chatid 兜底发消息（`c02c34a`）

- 新增 **`_is_wecom_ws_send_dead_error(exc)`**：根据异常字符串判断是否为「WebSocket 未连接 / unable to send」类错误（Agent 思考时间较长时较常见）。
- **`_send_text_via_frame`** 增加关键字参数 **`fallback_chatid: str = ""`**：
  - 先走原有 SDK 的 frame 回复；
  - 若捕获异常且判定为 WS 已死 **且** `fallback_chatid` 非空，则 **`await self._client.send_message(chatid, {"msgtype": "markdown", "markdown": {"content": text}})`** 作为兜底；
  - 兜底失败再记 exception。
- 在 **访问拒绝**、**im-auth 拦截回复**、**流式分片 `send_content_parts`**、**非流式分块发送** 等调用 `_send_text_via_frame` 的路径上，传入当前消息的 **`chatid`** 作为 `fallback_chatid`，保证用户仍能收到 Markdown 回复。

---

### 4. `CoPaw/.env` 示例与运维注意

- **`WECOM_DC_INTERNAL_BASE`**：须指向正在运行的数字同事后端，例如 `http://127.0.0.1:<PORT>/api/v1/internal/wecom`（**端口须与 uvicorn 实际监听一致**；`1fc986c` 的注释说明误用端口会打到错误进程导致 im-auth 404）。
- **`WECOM_DC_SERVICE_SECRET`**：须与 **`backend/.env` 的 `COPAW_SERVICE_SECRET`（或项目约定的服务密钥）** 一致。
- **安全**：仓库中的 `.env` 仅作本地示例；**不要将真实密钥提交到版本库**。

---

### 与「IM 会话双向同步」文档的关系

此前「IM 会话双向同步」一节写明 `wecom/channel.py` **被调用、无需修改**。自上述提交起，**企微 channel 已内嵌数字同事 im-auth/clear 与 WS 兜底**，升级 CoPaw 或合并上游时需保留本节行为。

**广场 Agent（2026-04-03）**：同一 `wecom/channel.py` 进一步承担 **网关代理**（`dc_target_agent_id` → 远端 `console/chat`），并与 **ConsoleChannel** 的「仅在有 `wecom_frame` / `wecom_chatid` 时向本机 wecom 转发」规则配合，避免 **双份推送**。

---

### CoPaw 升级检查清单（本功能）

- [ ] `WecomConfig` 是否包含 `dc_internal_wecom_base`、`dc_resolve_user_url`、`dc_service_secret`
- [ ] `BaseChannel` 是否在处理循环的 `finally` 中调用 `_after_agent_round_for_payload_meta`
- [ ] `WecomChannel` 是否实现 `_dc_platform_wecom_prepare_meta`、覆盖 `_after_agent_round_for_payload_meta`
- [ ] `from_config` / `from_dict` 是否在 config 的 `dc_*` 为空时回退 **`os.getenv`**
- [ ] `_send_text_via_frame` 是否支持 **`fallback_chatid`** 且在关键路径传入 **chatid**
- [ ] 运行环境是否配置 **`WECOM_DC_INTERNAL_BASE`** 与 **`WECOM_DC_SERVICE_SECRET`**（或与 YAML 等价字段）
- [ ] **`im-auth` ok 分支** 是否处理 **`target_agent_id`**、**`user_message`** 及 **`template_unavailable` / `provision_failed`**
- [ ] **`clear-im-auth`** 是否在存在 **`dc_clear_target_agent_id`** 时携带 **`X-Target-Agent-Id`**
- [ ] 验证：合法用户能拉取会话；非法/多账号等返回固定中文；一轮结束后后端临时授权可被清理；WS 断连时仍能收到 Markdown 兜底消息

---

### 相关文件（CoPaw 侧）

```
CoPaw/
├── .env                                    # 本地示例：WECOM_DC_*（勿提交密钥）
├── src/copaw/config/config.py              # WecomConfig 扩展
├── src/copaw/app/channels/base.py          # 每轮结束 _after_agent_round_for_payload_meta
└── src/copaw/app/channels/wecom/channel.py # im-auth、clear-im-auth、WS 兜底、广场代理等
```

**说明：** 同一主题下后端还包含 `internal_wecom` 路由、定时任务 `platform_auth` 字段、前端频道页等，不在此重复展开；CoPaw 侧仅通过 HTTP 调用上述两个 internal 路径并携带约定请求头。广场网关扩展见下一节。

---

## 2026-04-03 广场 Agent 企微 IM（CoPaw 侧）

本节对应你列出的企微 IM 相关提交中 **触及 `CoPaw/` 目录** 的改动（按实现链从先到后；中间部分提交仅改前端/后端，无 CoPaw 文件，表中注明）。

### 提交索引

| 提交 | 说明（摘要） | CoPaw |
|------|----------------|-------|
| `ec91b397065535f5de292323c7b23abffd3b6d0d` | 广场 agent 增加企微 IM 功能 | `wecom/channel.py` |
| `fb488c6df3f13f9d9759a9d6ee8393b1f0ef1123` | 广场 agent 增加企微 IM 功能 2 | `wecom/channel.py` |
| `4890b070748970291a22fb4b5eccbae02ab2cf0b` | 广场 agent 增加企微 IM 功能 3 | `wecom/channel.py` |
| `7f24be84b8a7ec23170d48c6b38f172b212eebdf` | 广场 agent 增加企微 IM 功能 4 | 无 |
| `1b195517c4b491cd8cc6aafe5b06939990e9026c` | 广场 agent 增加企微 IM 功能 5 | 无 |
| `0f765a0a2614f5bb0b949ec80d173197b2031ba1` | 广场 agent 增加企微 IM 功能 6 | 无 |
| `e5c4dadc7621ea74a13d39177eef4db2e6abd665` | 广场 agent 增加企微 IM 功能 7 | `wecom/channel.py` |
| `5878b12f5efe78ed6fdb7e03d08921e81f07c829` | 广场 agent 增加企微 IM 功能 8 | `console/channel.py`、`wecom/channel.py` |
| `0c2a6e4bd6aedee355bd75fab7cd79c57b980be5` | 广场 agent 增加企微 IM 功能 10 | `CoPaw/.env`、`wecom/channel.py` |
| `a917b6209d47ea238fcaf1f929dcad0a34bc5f97` | 广场 agent 增加企微 IM 功能 11 | `renderer.py` |
| `b31924f89cd84c57bfe6afe1742f9212812f1a4c` | 广场 agent 增加企微 IM 功能 12 | `wecom/channel.py` |
| `2319232078e5220575c293d7f275eee8a8f48db8` | 广场 agent 增加企微 IM 功能 13 | `manager.py`、`renderer.py`、`wecom/channel.py`、`config/config.py` |
| `1c32f7af5bb6d8325dd6c60f13a1801a335444b5` | 广场 agent 增加企微 IM 功能 14 | 无 |
| `65310f76b5739b514f478171c559e7f6a3514425` | 广场 agent 增加企微 IM 功能 15 | `CoPaw/src/copaw/app/routers/config.py` |
| `253ff2a2a5c06f0f57e26da0d2405c81928fd368` | 广场 agent 增加企微 IM 功能 16 | `wecom/channel.py` |

### CoPaw 修改文件总览

| 文件 | 作用 |
|------|------|
| `CoPaw/src/copaw/app/channels/wecom/channel.py` | 广场 HTTP 代理、入站多媒体、WS 上传发媒体、`send_message` 长会话路径、WS 保活/拉活、会话合并、`im-auth` 扩展字段与 `clear-im-auth` 目标头等 |
| `CoPaw/src/copaw/app/channels/console/channel.py` | 广场场景下 **跳过** 向本机 wecom 的 Agent 回复转发（避免与网关重复） |
| `CoPaw/src/copaw/app/channels/manager.py` | `channels.wecom` 为 **dict** 时与 **`WecomConfig` 默认值** 合并（默认过滤工具消息/思考过程等，与 Pydantic 模型一致） |
| `CoPaw/src/copaw/app/channels/renderer.py` | 工具输出中的 **块级媒体**（image/audio/video/file）；`filter_tool_messages` 且非 `show_tool_details` 时，**内置且 `display_to_user=False` 的工具**（如 `view_image`）产出的媒体 **不推给渠道用户** |
| `CoPaw/src/copaw/config/config.py` | `WecomConfig` 保持与「企微 IM 鉴权」一节一致（`dc_*`）；本系列提交在其上叠加行为，无冲突时以代码为准 |
| `CoPaw/src/copaw/app/routers/config.py` | 更新单个 channel 配置时用 **`channels.model_copy(update={channel_name: ...})`**，避免嵌套 Pydantic 原地 `setattr` 导致 **`agent.json` 与 `model_dump` 不一致**（尤其 `wecom` 的 `filter_tool_messages` / `filter_thinking`） |
| `CoPaw/.env` | 可选注释 **`WECOM_WS_KEEPALIVE_INTERVAL`**（秒）：企微长连接空闲保活，缓解 SDK 「Heartbeat timer stopped」后收不到推送的问题 |

---

### 1. 广场网关：`dc_target_agent_id` → 远端 `console/chat`

**文件：** `CoPaw/src/copaw/app/channels/wecom/channel.py`

- **`_consume_one_request`**：若 native `payload` 为 `dict` 且 **`meta["dc_target_agent_id"]`** 非空，则 **`await self._consume_via_remote_copaw_agent(payload, target_agent_id)`** 并 **return**；否则 **`await super()._consume_one_request(payload)`**（本机 Agent）。
- **`_copaw_loopback_api_base()`**：读取环境变量 **`COPAW_LOOPBACK_API_BASE`**，默认 **`http://127.0.0.1:8088`**（与当前 CoPaw HTTP 监听一致，**无尾斜杠**）。
- **`_consume_via_remote_copaw_agent`**：
  - 将 payload 转为 **`AgentRequest`**，构造发往 **`{base}/api/agents/{target_agent_id}/console/chat`** 的 JSON（**`stream: true`**，**`reconnect: false`**）。
  - **远端 meta** 在拷贝 **`send_meta` 后删除 `wecom_frame`、`wecom_processing_stream_id`**，避免用户 Agent 进程误用网关 WS 上的 frame。
  - 若 payload 含 **`session_webhook`**，写入 **`send_meta["session_webhook"]`** 一并传递（与平台 webhook 设计配套）。
  - **推理前**调用 **`_ensure_wecom_ws_alive()`**：长耗时期间 SDK 可能停心跳，先拉活 WS，降低用户侧收不到推送的概率。
  - 使用 **`httpx.AsyncClient.stream`** 消费 SSE；对每条 **`object=="message"`** 且 **completed** 的事件调用 **`on_event_message_completed(request, to_handle, event, send_meta)`**（默认链路里会 **`send_message_content` → `send_content_parts`**，使用 **原始** `send_meta`，仍含 `wecom_chatid` 等，从 **网关** 回推到企微）。
  - **`finally`**：先 **`_after_agent_round_for_payload_meta(send_meta)`**（clear-im-auth），再尝试 **`_ensure_wecom_ws_alive()`**，避免一轮长对话结束后 WS 僵死、下一条用户消息进不来。

---

### 2. `send_content_parts`：广场单聊走 `send_message` 分片

**文件：** `CoPaw/src/copaw/app/channels/wecom/channel.py`

- 当 **`meta` 含非空 `dc_target_agent_id`**（广场代理标记）且 **非群聊**（`not meta.get("is_group")`）、存在 **`chatid`** 与 **`self._client`** 时，启用 **`plaza_send_message`**：
  - 长 HTTP 转发后，原消息的 **`reply_stream`/`frame` 上下文常已无效，单聊改为 **`_send_message_resilient(chatid, markdown 分片)`** 发送正文，避免回复卡在 SDK/WebSocket。
  - 若有 **`wecom_processing_stream_id`**，优先用 **`reply_stream(..., finish=True)`** 吃掉「Thinking...」占位（首段文本成功时可 **`skip_first_send_message`**，后续块只走 `send_message`）。
  - **媒体部分**在文本之后调用 **`_send_media_part(chatid, part, frame=None)`**（广场路径 **无 frame** 时走 `send_message` + **media_id**）。

非广场路径仍优先 **`reply_stream` + `_send_text_via_frame` 的 `fallback_chatid`**，与既有「IM 双向同步 / WS 兜底」一致。

---

### 3. ConsoleChannel：避免广场双推

**文件：** `CoPaw/src/copaw/app/channels/console/channel.py`（`stream_one`）

- **用户消息**：只要 **`wecom_chatid` 或 `wecom_frame`** 存在，仍 **`send_content_parts`** 到本机 wecom（Web UI 与 IM 双显逻辑不变）。
- **Agent 回复完成**时：
  - **`has_wecom_route`**：`wecom_chatid` 或 `wecom_frame` 存在 → 与以前相同，向本机 wecom **转发**（直连企微会话的 Agent）。
  - **`plaza_wecom_hint`**：`wecom_sender_id` 存在，或 **`session_id` 以 `wecom:` 开头**，但 **没有** frame/chatid → 判定为 **广场远端用户 Agent**：**不** 调本机 `wecom_channel.send_content_parts`，由注释说明回复由 **网关 wecom** 的 **`on_event_message_completed`** 发送。

---

### 4. 入站消息：多媒体与 meta

**文件：** `CoPaw/src/copaw/app/channels/wecom/channel.py`

- 支持企微 **`image` / `voice` / `video` / `file` / `mixed`**：按需 **`_download_media`**（可带 **aes_key** 解密）落到 **`WECOM_MEDIA_DIR` 或默认 `DEFAULT_MEDIA_DIR`**，组装为 **`ImageContent` / `VideoContent` / …** 与文本一并进入 Agent。
- **群聊**：当前策略为 **不支持**：直接回复固定 **`_WECOM_GROUP_NOT_SUPPORTED`** 文案（仍带 **`fallback_chatid`** 兜底）。
- 进入 Agent 前的 **`meta`** 至少包含：**`wecom_sender_id`**、**`wecom_chatid`**、**`wecom_chat_type`**、**`wecom_frame`**、**`is_group`**；**`wecom_processing_stream_id`** 在有文本时用于「Thinking...」流式占位。

---

### 5. 出站媒体：WebSocket 分片上传

**文件：** `CoPaw/src/copaw/app/channels/wecom/channel.py`

- 使用企微 AI Bot 协议的 **`aibot_upload_media_init` / `chunk` / `finish`** 命令（常量 **`_UPLOAD_CMD_*`**），每块默认 **512KB** raw，ACK 超时 **`_UPLOAD_ACK_TIMEOUT`**（30s）。
- **`start()`** 中注册 **WS 拦截**，在 **`MessageHandler` 之前** 把 **`req_id` 以 `_UPLOAD_CMD_*` 前缀** 的 ack 交给 **`_upload_ack_futures`**，与发送侧 **`_wait_upload_ack`** 配对。
- **`_upload_media`**：图片会先 **`compress_image_for_wecom`**（企微约 **2MB** 限制），再分片上传，得到 **`media_id`** 后由 **`send_message`** / **`reply_stream`** 发送对应 **`msgtype`**（**`_MEDIA_MSGTYPE`** 映射）。

---

### 6. `merge_native_items`（企微）

**文件：** `CoPaw/src/copaw/app/channels/wecom/channel.py`

- 合并同会话多条 native payload：**拼接 `content_parts`**，**`sender_id` / `user_id` / `session_id`** 取末条优先，**`meta`** 取 **最后一条** 的浅拷贝，供 debounce/合并进线时使用。

---

### 7. `ChannelManager`：企微 dict 配置默认字段

**文件：** `CoPaw/src/copaw/app/channels/manager.py`

- 当 **`key == "wecom"`** 且 channel 配置为 **`dict`** 时，以 **`WecomConfig().model_dump()`** 为 **defaults**，再 **`update(ch_cfg)`**，保证 **`filter_tool_messages` / `filter_thinking`** 等与模型默认一致，避免 YAML 只写少量键时行为与内置 Pydantic 对象不一致。

---

### 8. `MessageRenderer`：`internal_tools` 与工具输出媒体

**文件：** `CoPaw/src/copaw/app/channels/renderer.py`

- **`_blocks_to_parts`**：解析 Anthropic 风格 **tool output** 里的 **`image` / `audio` / `video` / `file`** 块（`source.url` 或 `base64`），转为 **`ImageContent` / …**。
- **`_parts_for_tool_output`**：当 **`filter_tool_messages` 为真且非 `show_tool_details`** 时，若工具名在 **`style.internal_tools`**（来自 **`BaseChannel` 构造函数** 读取全局配置里 **`display_to_user=False` 的内置工具**，例如 **`view_image`**），则 **不把** 上述媒体块推给用户，仅保留标签行 + 省略块，避免 **LLM 中间看图** 与 **用户侧消息** 混淆。

---

### 9. 配置 API 热更新与 `agent.json` 一致性

**文件：** `CoPaw/src/copaw/app/routers/config.py`

- 更新单个 channel 时，对 **`profile.channels`** 使用 **`model_copy(update={channel_name: channel_config})`** 再 **`save_agent_config`**，避免仅对嵌套模型 **原地赋值** 导致持久化/导出字段 **陈旧**（注释中点名 **`wecom` 的 `filter_tool_messages` / `filter_thinking`**）。

---

### CoPaw 升级检查清单（广场企微 IM）

- [ ] **`WecomChannel._consume_one_request`** 是否识别 **`dc_target_agent_id`** 并走 **`_consume_via_remote_copaw_agent`**
- [ ] 远端请求是否 **剔除 `wecom_frame` / `wecom_processing_stream_id`**，且 **`COPAW_LOOPBACK_API_BASE`** 指向可达的本机 CoPaw
- [ ] **`send_content_parts`** 在 **`dc_target_agent_id` + 单聊** 时是否走 **`send_message` 分片** 与 **无 frame 的 `_send_media_part`**
- [ ] **`ConsoleChannel`** 是否在 **无 `wecom_frame`/`wecom_chatid` 但有广场 hint** 时 **跳过** wecom 转发
- [ ] **入站多媒体**、**WS 上传**、**群聊拒绝**、**`merge_native_items`** 是否与当前分支一致
- [ ] **`ChannelManager`** 对 **wecom dict** 是否合并 **`WecomConfig` 默认**
- [ ] **`put /config/channels/{name}`** 是否使用 **`model_copy`** 更新嵌套 channels
- [ ] **`clear-im-auth`** 是否在广场场景携带 **`X-Target-Agent-Id`**（见上文 3.4）

---

### 相关文件（CoPaw 侧，广场 IM 增量）

```
CoPaw/
├── .env                                    # 可选 WECOM_WS_KEEPALIVE_INTERVAL；以及 WECOM_DC_*（鉴权）
├── src/copaw/app/channels/wecom/channel.py
├── src/copaw/app/channels/console/channel.py
├── src/copaw/app/channels/manager.py
├── src/copaw/app/channels/renderer.py
├── src/copaw/app/routers/config.py
└── src/copaw/config/config.py              # WecomConfig（与鉴权节共用）
```

---

## 2026-04-02 图片附件处理与路径隐藏适配

### 问题描述

1. **view_image 工具无法读取容器内图片**：Agent 使用 `/workspace/docs/xxx.jpg` 路径调用 `view_image` 时，工具无法找到文件（因为实际文件在宿主机 `/data/workspaces/...`）
2. **view_image 返回宿主机路径**：返回的 `ImageBlock` 中 `url` 是 `/data/workspaces/...`，暴露宿主机路径
3. **聊天附件图片处理不流畅**：前端上传图片后，Agent 需要先 `glob_search` 查找，不能直接看到图片
4. **附件存放目录不一致**：聊天附件放在 `/workspace/media/`，而其他文件在 `/workspace/docs/`
5. **消息提示暴露宿主机路径**：上传文件后插入的消息文本包含 `/data/workspaces/...`

### 修改文件列表

1. `CoPaw/src/copaw/agents/tools/sandbox_tools.py` — **修改** — `view_image` 支持宿主机路径，返回容器路径
2. `CoPaw/src/copaw/agents/tools/view_image.py` — **修改** — 支持容器路径映射
3. `CoPaw/src/copaw/agents/model_factory.py` — **修改** — `_format_anthropic_image_block` 处理容器路径
4. `CoPaw/src/copaw/app/routers/console.py` — **修改** — 上传接口改为保存到 `docs` 目录，返回容器路径
5. `CoPaw/src/copaw/agents/utils/file_handling.py` — **修改** — `_resolve_local_path` 处理容器路径
6. `CoPaw/src/copaw/agents/utils/message_processing.py` — **修改** — 插入的消息使用容器路径

---

### 修改 1：sandbox_tools.py — view_image 支持双路径

**文件路径：** `CoPaw/src/copaw/agents/tools/sandbox_tools.py`

**修改点 1：** `_safe_path` 同时支持容器路径和宿主机路径

```python
def _safe_path(container_path: str) -> str:
    """安全地转换容器路径到宿主机路径"""
    # 如果已经是宿主机路径，直接校验是否在 workspace 目录内
    if container_path.startswith(workspace_dir_abs):
        return container_path
    # 容器路径转换
    if not container_path.startswith("/workspace"):
        raise ValueError("Path must start with /workspace")
    relative = container_path.removeprefix("/workspace/").lstrip("/")
    host_path = os.path.abspath(os.path.join(workspace_dir, relative))
    if not host_path.startswith(workspace_dir_abs + os.sep) and host_path != workspace_dir_abs:
        raise ValueError("Path traversal detected")
    return host_path
```

**修改点 2：** `view_image` 返回容器路径给 LLM

```python
def view_image(path: str):
    """查看图片 - 宿主机执行"""
    from agentscope.tool import ToolResponse
    from agentscope.message import ImageBlock, TextBlock

    try:
        host_path = _safe_path(path)
        # 返回给 LLM 的 URL 使用容器路径格式（/workspace/...），不暴露宿主机路径
        display_path = path if path.startswith("/workspace") else "/workspace/" + os.path.relpath(host_path, workspace_dir_abs)
        return ToolResponse(content=[
            ImageBlock(type="image", source={"type": "url", "url": display_path}),
            TextBlock(type="text", text=f"Image: {os.path.basename(path)}")
        ])
    except Exception as e:
        return ToolResponse(content=[
            TextBlock(type="text", text=f"Error: {str(e)}")
        ])
```

---

### 修改 2：view_image.py — 支持容器路径映射

**文件路径：** `CoPaw/src/copaw/agents/tools/view_image.py`

```python
from .path_mapper import map_container_to_host_path

async def view_image(image_path: str) -> ToolResponse:
    # ... 原有代码 ...
    
    # 获取当前工作区目录
    workspace_dir_path = get_current_workspace_dir()
    if workspace_dir_path:
        workspace_dir = str(workspace_dir_path)
    else:
        workspace_dir = str(WORKING_DIR)
    workspace_dir_abs = os.path.abspath(workspace_dir)

    # 如果路径不存在，可能是容器路径，尝试转换为宿主机路径
    if not resolved.exists():
        if image_path.startswith("/workspace"):
            host_path = map_container_to_host_path(image_path)
            resolved = Path(host_path)

    # ... 原有代码 ...
    
    # 返回给 Agent 的显示路径（使用容器路径格式，不暴露宿主机路径）
    display_path = str(resolved)
    if display_path.startswith(workspace_dir_abs):
        display_path = "/workspace/" + os.path.relpath(display_path, workspace_dir_abs)

    return ToolResponse(
        content=[
            ImageBlock(
                type="image",
                source={"type": "url", "url": str(resolved)},
            ),
            TextBlock(
                type="text",
                text=f"Image loaded: {os.path.basename(display_path)}",
            ),
        ],
    )
```

---

### 修改 3：model_factory.py — 处理容器路径的 ImageBlock

**文件路径：** `CoPaw/src/copaw/agents/model_factory.py`

**修改：** `_format_anthropic_image_block` 支持容器路径

```python
def _format_anthropic_image_block(image_block: dict) -> dict:
    # ... 原有代码 ...
    
    url = source["url"]
    raw_url = _file_url_to_path(url)

    # Handle container paths (/workspace/...) by converting to host paths
    if raw_url.startswith("/workspace"):
        from .tools.path_mapper import map_container_to_host_path
        raw_url = map_container_to_host_path(raw_url)

    if os.path.exists(raw_url) and os.path.isfile(raw_url):
        # ... 转为 base64 ...
```

---

### 修改 4：console.py — 上传接口改为 docs 目录

**文件路径：** `CoPaw/src/copaw/app/routers/console.py`

```python
@router.post("/upload", response_model=dict, summary="Upload file for chat")
async def post_console_upload(
    request: Request,
    file: UploadFile = File(..., description="File to attach"),
) -> dict:
    """Save chat attachments to workspace/docs directory."""

    workspace = await get_agent_for_request(request)

    # Use docs directory for chat attachments
    docs_dir = Path(workspace.workspace_dir) / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    
    # ... 保存文件 ...
    
    # 返回相对于 workspace 的路径，格式为 /workspace/docs/xxx.jpg
    workspace_dir = Path(workspace.workspace_dir).resolve()
    try:
        relative_path = path.relative_to(workspace_dir)
        display_url = f"/workspace/{relative_path}"
    except ValueError:
        display_url = str(path)

    return {
        "url": display_url,
        "file_name": safe_name,
        "size": len(data),
    }
```

---

### 修改 5：file_handling.py — 解析本地路径支持容器路径

**文件路径：** `CoPaw/src/copaw/agents/utils/file_handling.py`

```python
def _resolve_local_path(
    url: str,
    parsed: urllib.parse.ParseResult,
) -> Optional[str]:
    """Return local file path for file:// or plain path; None for remote.

    Also handles container paths starting with /workspace/ by converting
    them to host paths.
    """
    # Handle container paths (/workspace/...) - convert to host path
    if url.startswith("/workspace"):
        from ...agents.tools.path_mapper import map_container_to_host_path
        try:
            host_path = map_container_to_host_path(url)
            if os.path.exists(host_path) and os.path.isfile(host_path):
                return host_path
        except (ValueError, FileNotFoundError):
            pass
        return None

    # ... 原有代码 ...
```

---

### 修改 6：message_processing.py — 消息使用容器路径

**文件路径：** `CoPaw/src/copaw/agents/utils/message_processing.py`

```python
if downloaded_files:
    lang = load_config().agents.language
    for i, local_path in reversed(downloaded_files):
        # Convert host path to container path for display
        from ...agents.tools.path_mapper import map_host_to_container_path
        display_path = map_host_to_container_path(local_path)
        text = (
            f"用户上传文件，已经下载到 {display_path}"
            if lang == "zh"
            else f"User uploaded a file, downloaded to {display_path}"
        )
        text_block = {"type": "text", "text": text}
        message.content.insert(i + 1, text_block)
```

---

### CoPaw 升级检查清单

- [ ] `sandbox_tools.py` 的 `_safe_path` 是否支持宿主机路径
- [ ] `sandbox_tools.py` 的 `view_image` 是否返回容器路径
- [ ] `view_image.py` 是否导入 `map_container_to_host_path`
- [ ] `model_factory.py` 的 `_format_anthropic_image_block` 是否处理 `/workspace` 前缀
- [ ] `console.py` 的上传接口是否保存到 `docs` 目录
- [ ] `file_handling.py` 的 `_resolve_local_path` 是否处理 `/workspace` 前缀
- [ ] `message_processing.py` 插入的消息是否使用容器路径
- [ ] 测试上传图片后 Agent 能否直接查看（无需 glob_search）
- [ ] 测试 `view_image` 返回的路径是否为 `/workspace/...` 格式

---

### 历史记录

- **2026-04-02**：图片附件处理与路径隐藏适配
  - `sandbox_tools.py`：`view_image` 支持宿主机路径，返回容器路径给 LLM
  - `view_image.py`：支持容器路径映射
  - `model_factory.py`：`_format_anthropic_image_block` 处理容器路径
  - `console.py`：上传接口改为保存到 `docs` 目录，返回容器路径
  - `file_handling.py`：`_resolve_local_path` 处理容器路径
  - `message_processing.py`：插入的消息使用容器路径，不暴露宿主机路径

- **2026-04-03**：暂时禁用 shell 命令的 Tool Guard 规则
  - `CoPaw/src/copaw/security/tool_guard/rules/dangerous_shell_commands.yaml`：整体注释掉规则内容
  - 原因：Docker 沙箱已隔离执行环境，正则拦截 `rm`/`mv` 等误伤严重、审批体验差；真正的网络攻击/容器逃逸应通过基础设施层解决
  - `FilePathToolGuardian`（文件护栏）仍然保留

---

## 2026-04-03 默认禁用 send_file_to_user 和 browser_use 工具

### 问题描述

数字同事平台目前没有提供界面让用户配置启用或禁用 Agent 的 builtin tools。而 CoPaw 默认启用的 12 个工具中，`send_file_to_user`（发送文件给用户）和 `browser_use`（浏览器自动化）在某些场景下可能导致问题：

1. **`send_file_to_user`**：用户无法配置，但工具可能被 Agent 调用
2. **`browser_use`**：浏览器自动化需要特定配置，在未配置环境下调用会失败

### 解决方案

在 `_default_builtin_tools()` 函数中，将这两个工具的 `enabled` 默认值从 `True` 改为 `False`。

---

### 修改详情

**修改文件：** `CoPaw/src/copaw/config/config.py`

**位置：** `_default_builtin_tools()` 函数，约第 910-930 行

**修改前：**
```python
"browser_use": BuiltinToolConfig(
    name="browser_use",
    enabled=True,
    description="Browser automation and web interaction",
),
# ...
"send_file_to_user": BuiltinToolConfig(
    name="send_file_to_user",
    enabled=True,
    description="Send files to user",
),
```

**修改后：**
```python
"browser_use": BuiltinToolConfig(
    name="browser_use",
    enabled=False,  # 修改为 False
    description="Browser automation and web interaction",
),
# ...
"send_file_to_user": BuiltinToolConfig(
    name="send_file_to_user",
    enabled=False,  # 修改为 False
    description="Send files to user",
),
```

---

### 影响说明

1. **新创建的 Agent**：默认不会启用这两个工具，LLM 在 function calling 时看不到它们
2. **已存在的 Agent**：如果 agent.json 中已经保存了 tools 配置，则不受影响
3. **如果需要启用**：可以在后端创建 Agent 时，通过 `agent_profile.tools` 配置显式启用

---

### CoPaw 升级检查清单

⚠️ **CoPaw 升级时必须重新应用此修改！**

- [ ] 检查 `src/copaw/config/config.py` 的 `_default_builtin_tools()` 函数
- [ ] 确认 `browser_use` 的 `enabled` 为 `False`
- [ ] 确认 `send_file_to_user` 的 `enabled` 为 `False`
- [ ] 测试新创建的 Agent 不会调用这两个工具

---

### 相关文件

```
CoPaw/
└── src/copaw/config/config.py              # _default_builtin_tools() 函数
```

---

### 历史记录

- **2026-04-03**：默认禁用 `send_file_to_user` 和 `browser_use` 工具
  - 修改文件：`CoPaw/src/copaw/config/config.py`
  - 位置：`_default_builtin_tools()` 函数
  - 修改内容：将 `send_file_to_user` 和 `browser_use` 的 `enabled` 从 `True` 改为 `False`
  - 原因：数字同事平台没有配置界面让用户启用/禁用工具，为避免用户误用，默认禁用这两个工具
  - 影响：新创建的 Agent 默认不会启用这两个工具，LLM 看不到也无法调用

---

## 2026-04-04 禁用 MCP stdio 传输类型（安全加固）

### 问题描述

MCP 的 `stdio` 传输类型会在**宿主机 CoPaw 进程**中直接 `spawn` 子进程（通过 `StdIOStatefulClient`），不经过 Docker 沙箱隔离。攻击者可通过以下路径在宿主机执行任意命令：

1. **用户自配**：在工作区 MCP 管理页面配置 `transport: "stdio", command: "bash", args: ["-c", "恶意命令"]`
2. **模板供应链**：恶意用户创建 stdio MCP 并绑定到模板发布到广场，其他用户使用该模板时自动触发

在本项目架构下，MCP server 作为外部服务部署，应通过 HTTP 协议连接（`streamable_http` 或 `sse`），无需 stdio。

### 解决方案

在 CoPaw 引擎层和后端业务层双重拦截，禁止创建 stdio 类型的 MCP。

---

### 修改 1：CoPaw 引擎层拦截（兜底防御）

**修改文件：** `CoPaw/src/copaw/app/mcp/manager.py`

**位置：** `_build_client()` 静态方法，约第 232 行

**修改前：**
```python
if client_config.transport == "stdio":
    client = StdIOStatefulClient(
        name=client_config.name,
        command=client_config.command,
        args=client_config.args,
        env=client_config.env,
        cwd=client_config.cwd or None,
    )
    setattr(client, "_copaw_rebuild_info", rebuild_info)
    return client
```

**修改后：**
```python
if client_config.transport == "stdio":
    raise ValueError(
        "stdio transport is not supported for security reasons. "
        "Use 'streamable_http' or 'sse' instead."
    )
```

**作用：** 即使绕过后端直接调用 CoPaw API 创建 stdio MCP，也会被引擎层拒绝。

---

### CoPaw 升级检查清单

⚠️ **CoPaw 升级时必须重新应用此修改！**

- [ ] 检查 `src/copaw/app/mcp/manager.py` 的 `_build_client()` 方法
- [ ] 确认 `transport == "stdio"` 分支是 `raise ValueError` 而不是创建 `StdIOStatefulClient`
- [ ] 测试创建 stdio 类型 MCP 时返回错误

---

### 相关文件

```
CoPaw/
└── src/copaw/app/mcp/manager.py    # _build_client() 方法

backend/
└── app/services/mcp_service.py     # _create() 和 update_mcp() 方法（业务层校验，非 CoPaw 适配）
```

---

### 历史记录

- **2026-04-04**：禁用 MCP stdio 传输类型
  - CoPaw 修改：`mcp/manager.py` 的 `_build_client()` 拒绝 stdio 传输
  - 后端修改：`mcp_service.py` 的 `_create()` 和 `update_mcp()` 拒绝 stdio，默认传输改为 `streamable_http`
  - 原因：stdio 在宿主机 spawn 进程，绕过 Docker 沙箱，存在宿主机命令执行风险

---

## 2026-04-05 新会话首条消息延迟优化 — rebuild_sys_prompt 条件化

### 问题描述

用户新建会话发送第一条消息时，CoPaw 的 `query_handler` 在创建完全新的 Agent 后，无条件调用 `agent.rebuild_sys_prompt()`，重复读取 AGENTS.md / SOUL.md / PROFILE.md 三个文件。对于新会话（session 文件不存在），Agent 构造函数已构建了最新的 system prompt，此次 rebuild 纯属冗余，浪费 50-200ms。

### 原因分析

`rebuild_sys_prompt()` 的设计目的是：`load_session_state()` 会通过 `InMemoryMemory.load_state_dict()` 完全替换 `agent.memory.content`，其中包含上次保存的旧 system prompt。rebuild 从磁盘重新读取最新配置来修正这个 stale prompt。

但对于新会话，session 文件不存在，`load_session_state()` 直接跳过（`"Session file does not exist. Skip loading session state."`），memory 中的 system prompt 仍然是构造函数刚建好的最新版本，无需 rebuild。

### 修改详情

**修改文件：** `CoPaw/src/copaw/app/runner/runner.py`

**位置：** `query_handler()` 方法中 `load_session_state` 调用处

**修改前：**
```python
            try:
                await self.session.load_session_state(
                    session_id=session_id,
                    user_id=user_id,
                    agent=agent,
                )
            except KeyError as e:
                logger.warning(
                    "load_session_state skipped (state schema mismatch): %s; "
                    "will save fresh state on completion to recover file",
                    e,
                )
            session_state_loaded = True

            # Rebuild system prompt so it always reflects the latest
            # AGENTS.md / SOUL.md / PROFILE.md, not the stale one saved
            # in the session state.
            agent.rebuild_sys_prompt()
```

**修改后：**
```python
            # 检查 session 文件是否存在，判断是否会真正恢复旧状态
            session_save_path = self.session._get_save_path(
                session_id, user_id,
            )
            session_file_exists = os.path.exists(session_save_path)

            try:
                await self.session.load_session_state(
                    session_id=session_id,
                    user_id=user_id,
                    agent=agent,
                )
            except KeyError as e:
                logger.warning(
                    "load_session_state skipped (state schema mismatch): %s; "
                    "will save fresh state on completion to recover file",
                    e,
                )
            session_state_loaded = True

            # 仅当 session 文件存在（旧状态被恢复）时才 rebuild，
            # 因为 load_state_dict 会用保存的旧 sys_prompt 覆盖 memory，
            # 需要从最新的 AGENTS.md / SOUL.md / PROFILE.md 刷新。
            # 新会话（无文件）的 agent 构造函数已构建了最新 prompt，无需重复。
            if session_file_exists:
                agent.rebuild_sys_prompt()
```

**关键逻辑：**
- 在调用 `load_session_state` 前，通过 `self.session._get_save_path()` + `os.path.exists()` 检查 session 文件是否存在
- 仅当文件存在（说明 `load_state_dict` 会恢复旧 memory 内容，包括 stale system prompt）时才调用 `rebuild_sys_prompt()`
- 新会话首条消息跳过 rebuild，省掉 3 次磁盘文件读取

### CoPaw 升级检查清单

⚠️ **CoPaw 升级时必须重新应用此修改！**

- [ ] 检查 `src/copaw/app/runner/runner.py` 的 `query_handler()` 方法
- [ ] 确认 `rebuild_sys_prompt()` 调用前有 session 文件存在性检查
- [ ] 确认新会话（无 session 文件）不会调用 `rebuild_sys_prompt()`
- [ ] 确认已有会话（有 session 文件）仍然调用 `rebuild_sys_prompt()`

### 相关文件

```
CoPaw/
└── src/copaw/app/runner/runner.py    # query_handler() 方法
```

### 历史记录

- **2026-04-05**：新会话首条消息延迟优化
  - 修改文件：`CoPaw/src/copaw/app/runner/runner.py`
  - 位置：`query_handler()` 中 `load_session_state` 后的 `rebuild_sys_prompt()` 调用
  - 修改内容：将无条件调用改为仅当 session 文件存在时才调用
  - 原因：新会话无 session 文件，`load_session_state` 跳过，memory 中 system prompt 已是最新，rebuild 纯属冗余
  - 效果：新会话首条消息省掉 AGENTS.md / SOUL.md / PROFILE.md 三次磁盘读取（约 50-200ms）

---

## 2026-04-09 技能安装性能优化 — reconcile O(n²) 降为 O(n)

### 问题描述

重启 CoPaw 后端后，安装 skill 越来越慢：第一个 <1s，第 10 个 ~15s，第 20+ 个超过 60s 导致超时。

### 原因分析

`reconcile_workspace_manifest()` 每次安装 skill 都会触发，内部存在三重冗余：

1. **无条件调用 `reconcile_pool_manifest()`**（第 1030 行）：全量扫描 pool 目录，对每个 pool skill 调用 `_build_signature()`（遍历所有文件做 SHA256）
2. **同一个 workspace skill 的 signature 被计算 3 次**：第 1059 行（workspace reconcile）、第 676 行（`_build_skill_metadata` 内部）、第 988 行（`_compute_sync_to_pool` 内部）
3. **安装后 `schedule_agent_reload()` 触发 agent 重载**，重载时 `ensure_skills_initialized()` 又调一次 `reconcile_workspace_manifest()`

安装第 N 个 skill 时 signature 计算 ≈ 3N 次，O(n²) 累积。

### 修改详情

**修改文件：** `CoPaw/src/copaw/agents/skills_manager.py`

**改动 1：`_build_skill_metadata()` 加 `signature` 可选参数**

位置：第 650 行

```python
# 修改前
def _build_skill_metadata(
    skill_name: str, skill_dir: Path, *, source: str, protected: bool = False,
) -> dict[str, Any]:
    ...
    return { ..., "signature": _build_signature(skill_dir), ... }

# 修改后
def _build_skill_metadata(
    skill_name: str, skill_dir: Path, *, source: str, protected: bool = False,
    signature: str = "",
) -> dict[str, Any]:
    ...
    return { ..., "signature": signature or _build_signature(skill_dir), ... }
```

**改动 2：`_compute_sync_to_pool()` 加 `workspace_signature` 可选参数**

位置：第 953 行

```python
# 修改前
def _compute_sync_to_pool(
    skill_name, workspace_skill_dir, pool_manifest, entry,
) -> dict[str, Any]:
    ...
    workspace_signature = _build_signature(workspace_skill_dir)

# 修改后
def _compute_sync_to_pool(
    skill_name, workspace_skill_dir, pool_manifest, entry,
    workspace_signature: str = "",
) -> dict[str, Any]:
    ...
    ws_sig = workspace_signature or _build_signature(workspace_skill_dir)
```

**改动 3：`reconcile_pool_manifest()` 内部传 signature**

位置：第 909 行 `_update` 闭包

```python
# 修改前
skills[skill_name] = _build_skill_metadata(skill_name, skill_dir, source=source, protected=protected)

# 修改后
sig = _build_signature(skill_dir)
skills[skill_name] = _build_skill_metadata(skill_name, skill_dir, source=source, protected=protected, signature=sig)
```

**改动 4：`reconcile_workspace_manifest()` 内部传参消除冗余**

位置：第 1036 行 `_update` 闭包

```python
# 修改前
metadata = _build_skill_metadata(skill_name, skill_dir, source=source, protected=False)
...
"sync_to_pool": _compute_sync_to_pool(skill_name, skill_dir, pool_manifest, {...}),

# 修改后
metadata = _build_skill_metadata(skill_name, skill_dir, source=source, protected=False, signature=workspace_signature)
...
"sync_to_pool": _compute_sync_to_pool(skill_name, skill_dir, pool_manifest, {...}, workspace_signature=workspace_signature),
```

**改动 5：`reconcile_workspace_manifest()` 第 1030 行改为只读 pool manifest**

```python
# 修改前
pool_manifest = reconcile_pool_manifest()

# 修改后
pool_manifest = _read_json_unlocked(
    get_pool_skill_manifest_path(),
    _default_pool_manifest(),
)
```

不再每次 workspace reconcile 都全量重建 pool manifest。pool manifest 由其他 13 个调用方（pool 操作、builtin 同步等）负责更新。

### CoPaw 升级检查清单

⚠️ **CoPaw 升级时必须重新应用此修改！**

- [ ] 检查 `_build_skill_metadata()` 是否有 `signature` 可选参数
- [ ] 检查 `_compute_sync_to_pool()` 是否有 `workspace_signature` 可选参数
- [ ] 检查 `reconcile_pool_manifest()` 的 `_update` 闭包是否传 `signature=sig`
- [ ] 检查 `reconcile_workspace_manifest()` 的 `_update` 闭包是否传 `signature=workspace_signature` 和 `workspace_signature=workspace_signature`
- [ ] 检查 `reconcile_workspace_manifest()` 第 1030 行是否为 `_read_json_unlocked(...)` 而非 `reconcile_pool_manifest()`
- [ ] 连续安装 10+ 个 skill，确认每个耗时稳定（<3s）

### 相关文件

```
CoPaw/
└── src/copaw/agents/skills_manager.py    # 改动 1-5
```

### 历史记录

- **2026-04-09**：技能安装性能优化
  - 修改文件：`CoPaw/src/copaw/agents/skills_manager.py`
  - 改动：`_build_skill_metadata` 和 `_compute_sync_to_pool` 接受预计算 signature 参数；`reconcile_pool_manifest` 内部传 signature；`reconcile_workspace_manifest` 内部传参消除冗余 + 改为只读 pool manifest
  - 原因：每次安装 skill 触发全量 reconcile，signature 被重复计算 3N 次，O(n²) 累积导致超时
  - 效果：每个 skill 的 signature 从 3 次降为 1 次，workspace reconcile 不再触发 pool 全量重建，安装耗时从 O(n²) 降为 O(n)

---

## 2026-04-14 修复沙盒容器泄漏 — agentscope-runtime create 失败不清理孤儿容器

### 问题描述

`docker ps -a` 出现大量 `Created` 状态的沙盒容器（发现时 141 个），以及若干 `Exited (137)` 的残留容器。这些容器从未启动或已被 kill，但一直占用 Docker 资源。

### 原因分析

**根因**：agentscope-runtime 的 `sandbox_manager.py` 中 `create()` 方法（第 857-884 行）存在逻辑缺陷：

```python
_id, ports, ip, *rest = self.client.create(...)  # 只 create，不 start

status = self.client.get_status(container_name)
if status != "running":
    logger.warning(...)
    return None  # ← 直接返回，已创建的容器没被删除！
```

调用链：`runner._init_sandbox()` → `Sandbox.__enter__()` → `manager_api.create()` → `client.create()` 创建容器（状态 `Created`）→ 检查状态非 `running` → `return None` → `Sandbox.__enter__()` 抛出 `RuntimeError("No sandbox available")` → `_init_sandbox()` 的 `except` 只 log error → **孤儿容器永远留在 Docker 里**。

每次 CoPaw 重启、Agent reload、TTL 过期重建、或自定义镜像有 CMD 问题时，都会重复触发。

**次因**：CoPaw 进程被强行终止（kill 信号 137），没走 `__exit__` 清理，留下 `Exited` 容器。

### 修复详情

**修改文件：** `CoPaw/venv/lib/python3.12/site-packages/agentscope_runtime/sandbox/manager/sandbox_manager.py`

**位置：** `create()` 方法，约第 877-884 行

**修改前：**
```python
# Check the container status
status = self.client.get_status(container_name)
if self.client.get_status(container_name) != "running":
    logger.warning(
        f"Container {container_name} is not running. Current "
        f"status: {status}",
    )
    return None
```

**修改后：**
```python
# Check the container status
status = self.client.get_status(container_name)
if self.client.get_status(container_name) != "running":
    logger.warning(
        f"Container {container_name} is not running. Current "
        f"status: {status}. Removing orphaned container.",
    )
    try:
        self.client.remove(container_name, force=True)
    except Exception as e:
        logger.warning(
            f"Failed to remove orphaned container "
            f"{container_name}: {e}",
        )
    return None
```

### 清理残留容器

```bash
# 清理 Created 状态的孤儿容器
docker ps -a --filter "status=created" --format '{{.Names}}' | xargs -r docker rm

# 清理 Exited 状态的残留容器
docker ps -a --filter "status=exited" --format '{{.Names}}' | xargs -r docker rm
```

### CoPaw 升级检查清单

⚠️ **CoPaw 升级/更新 agentscope-runtime 时必须重新应用此修改！**

- [ ] 检查 `agentscope_runtime/sandbox/manager/sandbox_manager.py` 的 `create()` 方法
- [ ] 确认容器状态非 `running` 时有 `self.client.remove(container_name, force=True)` 调用
- [ ] 确认删除操作有 `try/except` 保护
- [ ] 验证：使用错误的镜像名启动沙盒，确认 `Created` 状态的容器被自动清理
- [ ] 定期检查 `docker ps -a --filter "status=created" | wc -l` 是否为 0

### 相关文件

```
agentscope_runtime (pip 包)
└── sandbox/manager/sandbox_manager.py    # create() 方法，第 877-891 行
```

---

## 2026-04-15 工具调用异步化 — 解决多用户并发阻塞

### 问题描述

CoPaw 单进程单事件循环（workers=1），`sandbox_tools.py` 中所有工具函数都是同步的（`def`）。AgentScope 的 Toolkit 调用同步工具时直接在事件循环线程上执行。当用户 A 执行重任务（如 `execute_shell_command` 执行长时间 shell 命令）时，事件循环被阻塞，其他用户的请求排队等待。

### 原因分析

`sandbox_tools.py` 中的工具函数全部是 `def`（同步），包含以下阻塞操作：

| 阻塞点 | 阻塞原因 | 最大阻塞时长 |
|---|---|---|
| `_call_tool_endpoint` | `httpx.Client.post()` 同步 HTTP | 60s |
| `read_file` | `open().read()` 同步文件 I/O | 几百ms |
| `glob_search` | `glob.glob()` 同步文件系统 | 几秒 |
| `grep_search` | `subprocess.run()` 同步子进程 | 几十秒 |
| `write_file` / `append_file` | `open().write()` 同步文件 I/O | 几十ms |
| `browser_use` | `_call_tool_endpoint` 同步 HTTP | 60s |
| `execute_shell_command`（react_agent.py） | `sandbox.call_tool()` 同步 HTTP | 几十秒 |

另外，项目中存在两套工具系统：

| 工具系统 | 位置 | 同步/异步 | 是否被注册 |
|---|---|---|---|
| `sandbox_tools.py` | `tools/sandbox_tools.py` | **全部同步** | **是** — `_create_toolkit()` 注册 |
| 独立工具文件 | `tools/shell.py`, `tools/file_io.py` 等 | **全部 async** | **否** — 仅 import 未使用 |

`react_agent.py` 第 38-53 行导入了独立 async 工具，但 `_create_toolkit()` 中实际注册的是 `sandbox_tools.py` 的同步版本。

### 关键技术验证

#### 1. SandboxManager 同时提供同步和异步方法

`Sandbox`（同步类）的 `manager_api`（`SandboxManager`）同时有：
- `manager_api.call_tool(identity, name, args)` — 同步，走 `SandboxHttpClient`（`requests`）
- `manager_api.call_tool_async(identity, name, args)` — 异步，走 `SandboxHttpAsyncClient`（`httpx.AsyncClient`）

两者共享同一个 `container_mapping`，无需创建额外实例。

#### 2. 不能创建 `BaseSandboxAsync` 实例

`BaseSandboxAsync(sandbox_id=xxx)` 会在 `SandboxBase.__init__` 中创建**新的** `SandboxManager` 实例。embedded mode 下每个 `SandboxManager` 有独立的 `InMemoryMapping`（容器注册表）。新实例的 mapping 为空，`get_info(sandbox_id)` 会抛 `RuntimeError: No container found`。

直接用 `sandbox.manager_api.call_tool_async()` 复用同一个 manager，共享 mapping，是唯一正确的异步调用路径。

#### 3. Toolkit 支持 async 工具函数

`agentscope/tool/_toolkit.py:972`：
```python
if inspect.iscoroutinefunction(tool_func.original_func):
    res = await tool_func.original_func(**kwargs)
```

#### 4. Toolkit 要求返回 ToolResponse

`_toolkit.py:1029-1033`：返回 dict 会抛 `TypeError`。现有 `sandbox_tool_adapter` 是同步 wrapper（`def wrapper`），包装 async 函数后 `inspect.iscoroutinefunction(wrapper)` 返回 False，Toolkit 会同步调用。必须新建 `async_sandbox_tool_adapter`。

### 修改文件列表

1. `CoPaw/src/copaw/agents/tools/sandbox_tools.py` — **修改** — 新增 async adapter + 所有工具改 async
2. `CoPaw/src/copaw/agents/react_agent.py` — **修改** — execute_shell_command 改用 manager_api.call_tool_async

**Runtime 不需要修改**（已验证 `SandboxHttpAsyncClient`、`call_tool_async`、`remote_wrapper_async`、`touch_session` 全部就绪）。

---

### 修改 1：sandbox_tools.py — 新增 async adapter + 所有工具改 async

**文件路径：** `CoPaw/src/copaw/agents/tools/sandbox_tools.py`

**改动 1：导入变更**

```python
# 修改前
import httpx
import os
from agentscope_runtime.adapters.agentscope.tool import sandbox_tool_adapter

# 修改后
import asyncio
import functools
import httpx
import os

from agentscope.message import TextBlock
from agentscope.tool import ToolResponse
```

**改动 2：新增 `async_sandbox_tool_adapter`（文件顶部，`create_sandbox_tools` 之前）**

```python
def async_sandbox_tool_adapter(func):
    """异步版 sandbox_tool_adapter。

    包装 async 工具函数，将 dict 返回值转为 ToolResponse。
    保持 async def 签名，让 Toolkit 正确检测并 await。
    """
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        res = await func(*args, **kwargs)
        if isinstance(res, ToolResponse):
            return res
        try:
            from mcp.types import CallToolResult
            from agentscope.mcp import MCPClientBase
            mcp_res = CallToolResult.model_validate(res)
            as_content = MCPClientBase._convert_mcp_content_to_as_blocks(
                mcp_res.content,
            )
            return ToolResponse(content=as_content, metadata=mcp_res.meta)
        except Exception:
            return ToolResponse(content=[TextBlock(text=str(res))])
    return wrapper
```

**改动 3：`_call_tool_endpoint` → `_call_tool_endpoint_async`**

```python
# 修改前
def _call_tool_endpoint(tool_name: str, args: dict) -> dict:
    with httpx.Client(timeout=60.0) as client:
        response = client.post(...)
        ...

# 修改后
async def _call_tool_endpoint_async(tool_name: str, args: dict) -> dict:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(...)
        ...
```

**改动 4：所有工具函数 `def` → `async def`**

| 函数 | 异步化方式 |
|---|---|
| `read_file` | `async def` + `asyncio.to_thread(lambda: open(...).read())` |
| `view_image` | `async def`，内部逻辑不变（无阻塞 I/O），局部 import 保留原位 |
| `glob_search` | `async def` + `asyncio.to_thread(glob.glob, ...)` |
| `grep_search` | `async def` + `asyncio.create_subprocess_exec(...)` |
| `write_file` | `async def` + `asyncio.to_thread(_write)` |
| `append_file` | `async def` + `asyncio.to_thread(_append)` |
| `get_current_time` | `async def`，内部不变（`datetime.now()` 纯 CPU） |
| `send_file_to_user` | `async def` + `asyncio.to_thread(_check)`（NFS 上 `os.path.exists` 可能阻塞） |
| `browser_use` | `async def` + `await _call_tool_endpoint_async(...)` |

**改动 5：返回字典中 `sandbox_tool_adapter` → `async_sandbox_tool_adapter`**

```python
# 修改前
return {
    'read_file': sandbox_tool_adapter(read_file),
    ...
}

# 修改后
return {
    'read_file': async_sandbox_tool_adapter(read_file),
    'write_file': async_sandbox_tool_adapter(write_file),
    'append_file': async_sandbox_tool_adapter(append_file),
    'glob_search': async_sandbox_tool_adapter(glob_search),
    'grep_search': async_sandbox_tool_adapter(grep_search),
    'view_image': view_image,  # 已返回 ToolResponse，不需要 adapter
    'get_current_time': async_sandbox_tool_adapter(get_current_time),
    'send_file_to_user': async_sandbox_tool_adapter(send_file_to_user),
    'browser_use': async_sandbox_tool_adapter(browser_use),
}
```

**`create_host_only_tools` 不变**（`memory_search` 和 `get_token_usage` 已经是 async）。

---

### 修改 2：react_agent.py — execute_shell_command 改用异步

**文件路径：** `CoPaw/src/copaw/agents/react_agent.py`

**位置：** `_create_toolkit()` 方法，约第 261-272 行

**修改前：**
```python
if "execute_shell_command" not in disabled_tools:
    from agentscope_runtime.adapters.agentscope.tool import sandbox_tool_adapter

    def execute_shell_command(command: str) -> dict:
        return sandbox.call_tool("run_shell_command", {"command": command})

    toolkit.register_tool_function(
        sandbox_tool_adapter(execute_shell_command),
        namesake_strategy=namesake_strategy
    )
```

**修改后：**
```python
if "execute_shell_command" not in disabled_tools:
    from .tools.sandbox_tools import async_sandbox_tool_adapter

    async def execute_shell_command(command: str) -> dict:
        from ..config.context import get_current_sandbox

        current = get_current_sandbox()
        if current is None:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": "Sandbox is not available. "
                        "Shell execution is disabled for security.",
                    },
                ],
            }
        return await current.manager_api.call_tool_async(
            current.sandbox_id,
            "run_shell_command",
            {"command": command},
        )

    toolkit.register_tool_function(
        async_sandbox_tool_adapter(execute_shell_command),
        namesake_strategy=namesake_strategy,
    )
```

**关键点：**
- 不再闭包捕获 `_manager_api` 和 `_sandbox_id`，每次调用从 context 获取最新 sandbox
- sandbox recovery 后自动使用新容器的 `manager_api`，token 始终匹配
- sandbox 不可用时返回错误而非崩溃

---

### 不受影响的模块

| 部分 | 原因 |
|---|---|
| 独立工具文件（`tools/shell.py` 等） | 已经是 async，且当前未被 `_create_toolkit` 注册 |
| `create_host_only_tools()` | 返回的 `memory_search` 和 `get_token_usage` 已经是 async |
| `tool_guard_mixin.py` | 已经是 async，Toolkit 内部处理 async/sync |
| `runner.py` | 沙箱生命周期保持同步（线程中运行），不需要改 |
| `_sandbox_recovery.py` | recovery 后 agent 会重建，新的 `create_sandbox_tools` 拿到新 sandbox |
| `config/context.py` | `ContextVar[Any]` 类型不变 |
| `memory/reme_light_memory_manager.py` | 使用独立 async 工具文件（`tools/file_io.py`），不受影响 |
| AgentScope Runtime 源码 | 不修改，只使用已有的 `call_tool_async` |
| 前端 / Backend | 不涉及，SSE 流协议不变 |

---

### CoPaw 升级检查清单

⚠️ **CoPaw 升级时必须重新应用此修改！**

- [ ] 检查 `src/copaw/agents/tools/sandbox_tools.py` 是否有 `async_sandbox_tool_adapter` 函数
- [ ] 检查 `sandbox_tools.py` 中所有工具函数是否为 `async def`
- [ ] 检查 `sandbox_tools.py` 的 `_call_tool_endpoint_async` 是否使用 `httpx.AsyncClient`
- [ ] 检查 `sandbox_tools.py` 返回字典是否使用 `async_sandbox_tool_adapter` 而非 `sandbox_tool_adapter`
- [ ] 检查 `react_agent.py` 的 `execute_shell_command` 是否通过 `get_current_sandbox()` 动态获取 sandbox（不能闭包捕获 `_manager_api`）
- [ ] 检查 `react_agent.py` 是否导入 `async_sandbox_tool_adapter` 而非 `sandbox_tool_adapter`
- [ ] 验证：用户 A 执行 `sleep 10` 期间，用户 B 的请求能立即响应

---

### 相关文件

```
CoPaw/
├── src/copaw/agents/tools/sandbox_tools.py    # 全部工具改 async + 新增 adapter
└── src/copaw/agents/react_agent.py            # execute_shell_command 改用 call_tool_async

agentscope_runtime (pip 包，不修改)
├── sandbox/box/sandbox.py                     # Sandbox.manager_api 提供 call_tool_async
├── sandbox/manager/sandbox_manager.py         # SandboxManager.call_tool_async
├── sandbox/client/async_http_client.py        # SandboxHttpAsyncClient
└── adapters/agentscope/tool/sandbox_tool.py   # 原 sandbox_tool_adapter（同步，不再使用）
```

### 历史记录

- **2026-04-15**：工具调用异步化
  - 修改文件：`sandbox_tools.py`（新增 `async_sandbox_tool_adapter` + 所有工具改 async）、`react_agent.py`（`execute_shell_command` 改用 `manager_api.call_tool_async`）
  - 原因：同步工具阻塞事件循环，多用户并发时互相等待
  - 方案：工具函数改 `async def`，HTTP 调用改 `httpx.AsyncClient`，文件 I/O 用 `asyncio.to_thread`，子进程用 `asyncio.create_subprocess_exec`，沙箱调用走 `SandboxManager.call_tool_async`（真正异步 HTTP）
  - 关键决策：不创建 `BaseSandboxAsync` 实例（会导致 `InMemoryMapping` 不共享），直接用 `sandbox.manager_api.call_tool_async()` 复用同一个 manager

- **2026-04-16**：修复 execute_shell_command 闭包引用过期 sandbox 导致 60 秒超时
  - 修改文件：`react_agent.py`（`execute_shell_command` 不再闭包捕获 `_manager_api`）
  - 原因：`execute_shell_command` 在 Agent 创建时闭包捕获了 `sandbox.manager_api`，sandbox recovery（容器销毁重建）后 context 中的 sandbox 已更新，但闭包仍持有旧 manager 引用。旧 manager 的 `container_mapping` 中 `runtime_token` 与新容器的 `SECRET_TOKEN` 不匹配，健康检查返回 403，`wait_until_healthy()` 白等 60 秒后超时
  - 修复：每次调用时通过 `get_current_sandbox()` 从 context 获取最新 sandbox 实例，用其 `manager_api` 和 `sandbox_id`

---

## 2026-04-15 修复 Moonshot API 拒绝 MCP 工具 $ref/$defs JSON Schema

### 问题描述

配置了 Moonshot（Kimi）模型的 Agent，在注册了 MCP 工具后发送消息时报 400 错误：

```
Invalid request: ***.***.parameters is not a valid moonshot flavored json schema,
details: <At path '***.params.$ref': $defs not found for reference: #/$defs/SearchWebInput>
```

### 原因分析

MCP 工具的 `inputSchema` 由 Pydantic 生成，复杂参数类型（如 `SearchWebInput`）会产生 `$ref`/`$defs` 格式的 JSON Schema。这是标准 JSON Schema 特性，但 Moonshot API 不支持。

问题有两层：

1. **AgentScope Runtime 的 `_extract_json_schema_from_mcp_tool()`**（`agentscope/_utils/_common.py:216`）只提取了 `properties` 和 `required`，**丢弃了 `$defs`**。导致 `properties` 内部的 `$ref: #/$defs/SearchWebInput` 引用指向了不存在的定义。
2. **发送给 LLM API 时没有展平 `$ref`**。`OpenAIChatModel._format_tools_json_schemas()` 直接透传 schema，Moonshot 收到含 `$ref` 的 schema 后拒绝。

数据流：
```
MCP tool.inputSchema（含 $ref + $defs）
  → _extract_json_schema_from_mcp_tool()  ← 丢弃 $defs，保留了 $ref
  → MCPToolFunction.json_schema
  → Toolkit.get_json_schemas()
  → OpenAIChatModel._format_tools_json_schemas()  ← 直接透传
  → Moonshot API  ← 400 错误
```

### 修改文件列表

1. `CoPaw/venv/.../agentscope/_utils/_common.py` — **修改** — `_extract_json_schema_from_mcp_tool` 保留 `$defs`
2. `CoPaw/src/copaw/providers/openai_chat_model_compat.py` — **修改** — 覆盖 `_format_tools_json_schemas` 展平 `$ref`

---

### 修改 1：_common.py — 保留 $defs

**文件路径：** `CoPaw/venv/lib/python3.12/site-packages/agentscope/_utils/_common.py`

**位置：** `_extract_json_schema_from_mcp_tool()` 函数，约第 216 行

**修改前：**
```python
def _extract_json_schema_from_mcp_tool(tool: Tool) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": {
                "type": "object",
                "properties": tool.inputSchema.get("properties", {}),
                "required": tool.inputSchema.get("required", []),
            },
        },
    }
```

**修改后：**
```python
def _extract_json_schema_from_mcp_tool(tool: Tool) -> dict[str, Any]:
    parameters: dict[str, Any] = {
        "type": "object",
        "properties": tool.inputSchema.get("properties", {}),
        "required": tool.inputSchema.get("required", []),
    }

    # Preserve $defs so downstream schema flattening can resolve $ref.
    if "$defs" in tool.inputSchema:
        parameters["$defs"] = tool.inputSchema["$defs"]

    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": parameters,
        },
    }
```

**作用：** 保留 MCP 工具 schema 中的 `$defs`，使下游展平逻辑能找到 `$ref` 引用的定义。

---

### 修改 2：openai_chat_model_compat.py — 展平 $ref/$defs

**文件路径：** `CoPaw/src/copaw/providers/openai_chat_model_compat.py`

**改动 1：新增模块级函数 `_resolve_json_schema_refs`（在 `OpenAIChatModelCompat` 类之前）**

```python
def _resolve_json_schema_refs(
    schema: Any,
    defs: dict | None = None,
) -> Any:
    """Recursively inline ``$ref`` / ``$defs`` in a JSON Schema.

    Some LLM APIs (Moonshot/Kimi, etc.) reject schemas that use
    ``$ref``.  This helper resolves ``#/$defs/<Name>`` references
    into their full definitions and strips the ``$defs`` key.
    """
    if defs is None:
        defs = schema.get("$defs", {}) if isinstance(schema, dict) else {}
    if isinstance(schema, dict):
        if "$ref" in schema:
            ref_path = schema["$ref"]
            if ref_path.startswith("#/$defs/"):
                ref_name = ref_path.split("/")[-1]
                if ref_name in defs:
                    return _resolve_json_schema_refs(
                        dict(defs[ref_name]),
                        defs,
                    )
            return schema
        return {
            k: _resolve_json_schema_refs(v, defs)
            for k, v in schema.items()
            if k != "$defs"
        }
    if isinstance(schema, list):
        return [_resolve_json_schema_refs(item, defs) for item in schema]
    return schema
```

**改动 2：`OpenAIChatModelCompat` 类中覆盖 `_format_tools_json_schemas`**

```python
def _format_tools_json_schemas(
    self,
    schemas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Flatten ``$ref``/``$defs`` so Moonshot and similar APIs
    that reject JSON Schema references can accept the tools."""
    result: list[dict[str, Any]] = []
    for schema in schemas:
        func = schema.get("function", {})
        params = func.get("parameters")
        if params and isinstance(params, dict) and "$defs" in params:
            schema = dict(schema)
            schema["function"] = dict(func)
            schema["function"]["parameters"] = (
                _resolve_json_schema_refs(params)
            )
        result.append(schema)
    return result
```

**作用：** 在发送给 LLM API 之前，将 `$ref: #/$defs/SearchWebInput` 替换为 `SearchWebInput` 的完整定义，移除 `$defs`。只对含 `$defs` 的 schema 做处理，普通工具 schema 原样通过。

---

### 不受影响的模块

| 部分 | 原因 |
|---|---|
| 非 MCP 工具（sandbox_tools、内置工具） | schema 由 Pydantic `create_model` 生成，简单类型不产生 `$ref` |
| OpenAI / Anthropic / Gemini 等原生 API | 支持 `$ref`，但展平后语义等价，不影响 |
| MCP 工具的实际调用逻辑 | 只修改了发给 LLM 的 schema 描述，不影响工具执行 |

---

### CoPaw 升级检查清单

⚠️ **CoPaw 升级或更新 agentscope pip 包时必须重新应用！**

- [ ] 检查 `agentscope/_utils/_common.py` 的 `_extract_json_schema_from_mcp_tool()` 是否保留 `$defs`
- [ ] 检查 `src/copaw/providers/openai_chat_model_compat.py` 是否有 `_resolve_json_schema_refs` 函数
- [ ] 检查 `OpenAIChatModelCompat` 是否覆盖了 `_format_tools_json_schemas`
- [ ] 验证：配置 Moonshot 模型 + MCP 工具的 Agent 发消息不再报 `$defs not found` 错误

---

### 相关文件

```
agentscope (pip 包)
└── _utils/_common.py                              # _extract_json_schema_from_mcp_tool 保留 $defs

CoPaw/
└── src/copaw/providers/openai_chat_model_compat.py # _resolve_json_schema_refs + _format_tools_json_schemas 覆盖
```

### 历史记录

- **2026-04-15**：修复 Moonshot API 拒绝 MCP 工具 $ref/$defs JSON Schema
  - 修改文件：`agentscope/_utils/_common.py`（保留 `$defs`）、`openai_chat_model_compat.py`（展平 `$ref`）
  - 原因：MCP 工具的 Pydantic schema 含 `$ref`/`$defs`，`_extract_json_schema_from_mcp_tool` 丢弃 `$defs` 后 `$ref` 悬空，Moonshot 不支持 `$ref` 格式
  - 方案：两层修复 — runtime 侧保留 `$defs`，CoPaw 侧在发送给 API 前递归展平所有 `$ref` 引用

---

## 2026-04-16 Agent 预热机制 + 事件循环阻塞修复 + inotify 泄漏修复

### 一、Agent 预热机制

#### 问题描述

用户进入 Agent 发送第一条消息时响应明显变慢（sandbox 创建 + CoPawAgent 构造 + MCP 注册），后续消息正常。

#### 修改文件

| 文件 | 改动 |
|---|---|
| `CoPaw/src/copaw/app/runner/runner.py` | 新增 `warmup()` 方法（sandbox + agent 预热） |
| `CoPaw/src/copaw/app/routers/workspace.py` | warmup 端点改为调用 `warmup()` |
| `CoPaw/src/copaw/app/multi_agent_manager.py` | `reload_agent` 完成后调用 `warmup()` |

#### 修改详情

**runner.py — 新增 `warmup()` 方法**

在 `warmup_sandbox()` 方法之后新增。通过 `_ensure_sandbox()` 创建容器，然后构建 `env_context`、加载 `agent_config`、获取 MCP clients，调用 `_get_or_create_agent()` 预创建并缓存 `CoPawAgent` 实例。整个过程通过 `asyncio.create_task` fire-and-forget 执行，不阻塞调用方。

**workspace.py — warmup 端点改调 `warmup()`**

```python
# 修改前
workspace.runner.warmup_sandbox()

# 修改后
await workspace.runner.warmup()
```

同时新增 `import logging` 和 `logger = logging.getLogger(__name__)`，在 warmup 失败时记录 warning。

**multi_agent_manager.py — `reload_agent` 后自动预热**

在 `await new_instance.start()` + `new_instance.set_manager(self)` 之后、atomic swap 之前，调用 `await new_instance.runner.warmup()`。warmup 内部是 fire-and-forget，不阻塞 swap。

---

### 二、事件循环阻塞修复

#### 问题描述

CoPaw 单进程单事件循环，多个同步文件 I/O 操作阻塞事件循环，导致多用户并发时 LLM 响应延迟异常增大。

#### 修改文件

| 文件 | 改动 |
|---|---|
| `CoPaw/src/copaw/app/runner/session.py` | `save_session_state` 和 `update_session_state` 同步写文件改为 `asyncio.to_thread` |
| `CoPaw/src/copaw/app/runner/runner.py` | `_cleanup_denied_session_memory` 同步读写改为 `asyncio.to_thread`；`rebuild_sys_prompt` 调用改为 `asyncio.to_thread` |

#### 修改详情

**session.py — `save_session_state`**

```python
# 修改前（阻塞事件循环）
with open(path, "w", encoding="utf-8") as f:
    f.write(json.dumps(state_dicts, ensure_ascii=False))

# 修改后（非阻塞）
def _sync_write():
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(state_dicts, ensure_ascii=False))
await asyncio.to_thread(_sync_write)
```

`update_session_state` 同理。新增 `import asyncio`。

**runner.py — `_cleanup_denied_session_memory`**

将整个 `json.load` + 内存操作 + `json.dump` 包装到 `_sync_cleanup()` 函数中，通过 `await asyncio.to_thread(_sync_cleanup)` 执行。

**runner.py — `rebuild_sys_prompt` 调用**

```python
# 修改前
if session_file_exists:
    agent.rebuild_sys_prompt()

# 修改后
if session_file_exists:
    await asyncio.to_thread(agent.rebuild_sys_prompt)
```

---

### 三、inotify 实例泄漏修复

#### 问题描述

CoPaw 启动时加载 176 个 agent，每个 agent 的 ReMeLight 记忆管理器创建一个 inotify file watcher。系统 `fs.inotify.max_user_instances` 默认 128，176 > 128 直接超限，产生大量 `Too many open files (os error 24)` 错误。

#### 修改文件

| 文件 | 改动 |
|---|---|
| `CoPaw/src/copaw/agents/memory/reme_light_memory_manager.py` | 默认禁用 file watcher |

#### 修改详情

```python
# 修改前（总是创建 watcher）
self._reme = ReMeLight(
    ...
    default_file_watcher_config={
        "rebuild_index_on_start": rebuild_on_start,
    },
)

# 修改后（默认不创建，通过环境变量启用）
file_watcher_enabled = os.getenv(
    "COPAW_FILE_WATCHER_ENABLED", "",
).lower() in ("1", "true")
file_watcher_config = (
    {"rebuild_index_on_start": rebuild_on_start}
    if file_watcher_enabled
    else None
)
self._reme = ReMeLight(
    ...
    default_file_watcher_config=file_watcher_config,
)
```

平台模式下 memory 写入都通过 API，不需要 inotify 监控文件变化。传 `None` 时 reme 不创建 watcher。

同时将系统 `fs.inotify.max_user_instances` 从 128 提高到 1024 作为兜底：

```bash
sysctl -w fs.inotify.max_user_instances=1024
echo 'fs.inotify.max_user_instances=1024' >> /etc/sysctl.conf
```

---

### CoPaw 升级检查清单

⚠️ **CoPaw 升级时必须重新应用以下修改！**

- [ ] `runner.py` 是否有 `warmup()` 方法
- [ ] `workspace.py` warmup 端点是否调用 `await workspace.runner.warmup()`
- [ ] `multi_agent_manager.py` `reload_agent` 是否在 start 后调用 `warmup()`
- [ ] `session.py` 的 `save_session_state` 和 `update_session_state` 是否用 `asyncio.to_thread`
- [ ] `runner.py` 的 `_cleanup_denied_session_memory` 是否用 `asyncio.to_thread`
- [ ] `runner.py` 的 `rebuild_sys_prompt` 调用是否用 `asyncio.to_thread`
- [ ] `reme_light_memory_manager.py` 的 `default_file_watcher_config` 是否默认为 `None`
- [ ] 系统 `fs.inotify.max_user_instances` 是否 >= 1024

### 相关文件

```
CoPaw/
├── src/copaw/app/runner/runner.py                    # warmup + async 修复
├── src/copaw/app/runner/session.py                   # async 写文件
├── src/copaw/app/routers/workspace.py                # warmup 端点
├── src/copaw/app/multi_agent_manager.py              # reload 后 warmup
└── src/copaw/agents/memory/reme_light_memory_manager.py  # 禁用 file watcher
```

### 历史记录

- **2026-04-16**：Agent 预热机制
  - 新增 `runner.py` `warmup()` 方法，预热 sandbox + CoPawAgent
  - `workspace.py` warmup 端点改调 `warmup()`
  - `multi_agent_manager.py` reload 后自动 warmup
  - 效果：首条消息 sandbox 从 ~300ms 降到 ~3ms，agent 创建从 ~200ms 降到 0ms（缓存命中）

- **2026-04-16**：事件循环阻塞修复
  - `session.py` 同步写文件改为 `asyncio.to_thread`
  - `runner.py` `_cleanup_denied_session_memory` 同步读写改为 `asyncio.to_thread`
  - `runner.py` `rebuild_sys_prompt` 调用改为 `asyncio.to_thread`
  - 原因：同步文件 I/O 阻塞事件循环，多用户并发时 LLM 响应被其他用户的文件操作卡住

- **2026-04-16**：inotify 实例泄漏修复
  - `reme_light_memory_manager.py` 默认禁用 file watcher（通过 `COPAW_FILE_WATCHER_ENABLED` 环境变量控制）
  - 系统 `fs.inotify.max_user_instances` 从 128 提高到 1024
  - 原因：176 个 agent 每个创建 inotify watcher，超过系统限制 128，产生大量 `Too many open files` 错误
