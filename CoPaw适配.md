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
