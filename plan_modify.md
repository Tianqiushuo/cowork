# 计划：CoPaw 同步工具改为异步

## 问题

CoPaw 单进程单事件循环（workers=1），`sandbox_tools.py` 中所有工具函数都是同步的（`def`）。
AgentScope 的 Toolkit 调用同步工具时**直接在事件循环线程上执行**。

当用户 A 执行重任务（如 `execute_shell_command` 执行长时间 shell 命令）时，CoPaw 事件循环被阻塞，
期间其他用户的请求排队等待。

## 验证结论

### 1. AgentScope Runtime 的同步/异步体系

Runtime 提供两套沙箱类（`BaseSandbox`/`BaseSandboxAsync` 等），底层分别继承
`Sandbox`/`SandboxAsync`。项目当前使用 `Sandbox`（同步），在 `runner.py:141`。

**关键发现**：`SandboxManager`（`sandbox.manager_api`）同时提供同步和异步方法：
- `manager_api.call_tool(identity, name, args)` — 同步，走 `SandboxHttpClient`
- `manager_api.call_tool_async(identity, name, args)` — 异步，走 `SandboxHttpAsyncClient`

两者共享同一个 `container_mapping`，无需创建额外实例。

已验证：
```python
s = Sandbox(sandbox_id='test-123')
hasattr(s.manager_api, 'call_tool_async')  # True
inspect.iscoroutinefunction(s.manager_api.call_tool_async)  # True
```

### 2. 为什么不创建 `BaseSandboxAsync` 实例

`BaseSandboxAsync(sandbox_id=xxx)` 会在 `SandboxBase.__init__` 中创建**新的**
`SandboxManager` 实例。embedded mode 下每个 `SandboxManager` 有独立的
`InMemoryMapping`（容器注册表）。新实例的 mapping 为空，`get_info(sandbox_id)` 会抛
`RuntimeError: No container found`。

直接用 `sandbox.manager_api.call_tool_async()` 复用同一个 manager，共享 mapping，
是唯一正确的异步调用路径。

### 3. Toolkit 支持 async 工具函数

`agentscope/tool/_toolkit.py:972`：
```python
if inspect.iscoroutinefunction(tool_func.original_func):
    res = await tool_func.original_func(**kwargs)
```

只要注册的函数是 `async def`，Toolkit 会自动 await。

### 4. Toolkit 要求返回 ToolResponse

`_toolkit.py:1029-1033`：返回 dict 会抛 `TypeError`。
不能去掉 `sandbox_tool_adapter`，需要新建 async 版本。

### 5. 现有 `sandbox_tool_adapter` 是同步 wrapper

`def wrapper` 包装 async 函数后，`inspect.iscoroutinefunction(wrapper)` 返回 False，
Toolkit 会同步调用，得到未 await 的 coroutine。必须新建 `async_sandbox_tool_adapter`。

### 6. 两套工具系统并存

| 工具系统 | 位置 | 同步/异步 | 是否被注册 |
|---|---|---|---|
| `sandbox_tools.py` | `tools/sandbox_tools.py` | **全部同步** | **是** — `_create_toolkit()` 注册 |
| 独立工具文件 | `tools/shell.py`, `tools/file_io.py` 等 | **全部 async** | **否** — 仅 import 未使用（死代码） |

注意：`ReMeLightMemoryManager` 中导入并使用了独立工具文件的 `read_file`/`write_file`/`edit_file`，
这些已经是 async，不受本次修改影响。

### 7. 宿主机工具已经是 async

`create_host_only_tools()` 返回的 `memory_search` 和 `get_token_usage` 已经是 `async def`。

## 阻塞源分析

| 阻塞点 | 文件:行 | 阻塞原因 | 最大阻塞时长 |
|---|---|---|---|
| `_call_tool_endpoint` | `sandbox_tools.py:24-33` | `httpx.Client.post()` 同步 HTTP | 60s |
| `read_file` | `sandbox_tools.py:49-56` | `open().read()` 同步文件 I/O | 几百ms |
| `view_image` | `sandbox_tools.py:58-75` | 同步文件路径操作 | 几十ms |
| `glob_search` | `sandbox_tools.py:77-90` | `glob.glob()` 同步文件系统 | 几秒 |
| `grep_search` | `sandbox_tools.py:92-107` | `subprocess.run()` 同步子进程 | 几十秒 |
| `write_file` | `sandbox_tools.py:110-119` | `open().write()` 同步文件 I/O | 几十ms |
| `append_file` | `sandbox_tools.py:121-130` | `open().write('a')` 同步文件 I/O | 几十ms |
| `get_current_time` | `sandbox_tools.py:132-136` | 极小 | <1ms |
| `send_file_to_user` | `sandbox_tools.py:138-146` | `os.path.exists()` 同步 | 几ms |
| `browser_use` | `sandbox_tools.py:148-150` | `_call_tool_endpoint` 同步 HTTP | 60s |
| `execute_shell_command` | `react_agent.py:265-266` | `sandbox.call_tool()` 同步 HTTP | 几十秒 |

---

## 异步化策略

### 核心方案

- **沙箱生命周期**（创建/销毁/TTL）：保持 `Sandbox`（同步），在线程中运行 — 不改
- **工具调用**：通过 `sandbox.manager_api.call_tool_async(sandbox.sandbox_id, ...)` 走真正异步 HTTP
- **直接 HTTP 调用**（`_call_tool_endpoint`）：改用 `httpx.AsyncClient`
- **文件 I/O / 子进程**：用 `asyncio.to_thread` 或 `asyncio.create_subprocess_exec`

### 为什么用 `sandbox.manager_api.call_tool_async` 而不是 `asyncio.to_thread`

| 方案 | 底层 | 优势 | 劣势 |
|---|---|---|---|
| `asyncio.to_thread(sandbox.call_tool, ...)` | `SandboxHttpClient`（`requests`，同步） | 简单 | 占用线程池，仍是同步 HTTP |
| `sandbox.manager_api.call_tool_async(...)` | `SandboxHttpAsyncClient`（`httpx.AsyncClient`） | 真正异步 I/O，零线程开销 | 需要传 sandbox_id |

---

## 修改清单

### 修改 1：新增 `async_sandbox_tool_adapter`

**文件**：`CoPaw/src/copaw/agents/tools/sandbox_tools.py`（文件顶部）

**原因**：现有 `sandbox_tool_adapter` 是 `def wrapper`（同步），无法包装 async 函数。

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
            return ToolResponse(
                content=[TextBlock(text=str(res))],
            )
    return wrapper
```

**改动量**：新增 ~25 行

---

### 修改 2：`sandbox_tools.py` — 所有工具改 async

**文件**：`CoPaw/src/copaw/agents/tools/sandbox_tools.py`

#### 2.1 导入变更（第 1-4 行）

当前：
```python
"""沙盒工具包装器 - 部分工具在宿主机执行"""
import httpx
import os
from agentscope_runtime.adapters.agentscope.tool import sandbox_tool_adapter
```

改为：
```python
"""沙盒工具包装器 - 部分工具在宿主机执行"""
import asyncio
import functools
import httpx
import os

from agentscope.message import TextBlock
from agentscope.tool import ToolResponse
```

去掉 `sandbox_tool_adapter` 导入，新增 `asyncio`、`functools`、`ToolResponse`、`TextBlock`。

#### 2.2 `_call_tool_endpoint` → `_call_tool_endpoint_async`（第 24-33 行）

当前：
```python
def _call_tool_endpoint(tool_name: str, args: dict) -> dict:
    with httpx.Client(timeout=60.0) as client:
        response = client.post(
            f"{base_url}/fastapi/tools/{tool_name}",
            json=args,
            headers={"Authorization": f"Bearer {token}"}
        )
        response.raise_for_status()
        return response.json()
```

改为：
```python
async def _call_tool_endpoint_async(tool_name: str, args: dict) -> dict:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{base_url}/fastapi/tools/{tool_name}",
            json=args,
            headers={"Authorization": f"Bearer {token}"}
        )
        response.raise_for_status()
        return response.json()
```

**说明**：这是阻塞最严重的函数（60s 超时），改用 `httpx.AsyncClient`。

#### 2.3 `read_file`（第 49-56 行）

改为 `async def`，文件读取用 `asyncio.to_thread`：
```python
async def read_file(path: str) -> dict:
    try:
        host_path = _safe_path(path)
        content = await asyncio.to_thread(
            lambda: open(host_path, 'r', encoding='utf-8').read()
        )
        return {"content": [{"type": "text", "text": content}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

#### 2.4 `view_image`（第 58-75 行）

改为 `async def view_image(...)`，内部逻辑不变，局部 import 保留原位不动：
```python
async def view_image(path: str):
    """查看图片 - 宿主机执行"""
    from agentscope.tool import ToolResponse
    from agentscope.message import ImageBlock, TextBlock
    # ... 其余逻辑完全不变
```

#### 2.5 `glob_search`（第 77-90 行）

改为 `async def`，`glob.glob` 用 `asyncio.to_thread`：
```python
async def glob_search(pattern: str, path: str = "/workspace") -> dict:
    import glob
    try:
        host_path = _safe_path(path)
        search_pattern = os.path.join(host_path, pattern)
        matches = await asyncio.to_thread(
            glob.glob, search_pattern, recursive=True
        )
        container_matches = [
            m.replace(workspace_dir, "/workspace") for m in matches
        ]
        return {"content": [{"type": "text", "text": "\n".join(container_matches)}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

#### 2.6 `grep_search`（第 92-107 行）

改为 `async def`，`subprocess.run` 改为 `asyncio.create_subprocess_exec`：
```python
async def grep_search(pattern: str, path: str = "/workspace", context_lines: int = 0) -> dict:
    try:
        host_path = _safe_path(path)
        cmd = ["grep", "-r", "-n"]
        if context_lines > 0:
            cmd.extend(["-C", str(context_lines)])
        cmd.extend([pattern, host_path])
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        output = stdout.decode() if stdout else "No matches found"
        output = output.replace(workspace_dir, "/workspace")
        return {"content": [{"type": "text", "text": output}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

#### 2.7 `write_file`（第 110-119 行）

改为 `async def`，文件写入用 `asyncio.to_thread`：
```python
async def write_file(path: str, content: str) -> dict:
    try:
        host_path = _safe_path(path)
        def _write():
            os.makedirs(os.path.dirname(host_path), exist_ok=True)
            with open(host_path, 'w', encoding='utf-8') as f:
                f.write(content)
        await asyncio.to_thread(_write)
        return {"content": [{"type": "text", "text": f"File written: {path}"}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

#### 2.8 `append_file`（第 121-130 行）

同 `write_file` 模式，改为 `async def` + `asyncio.to_thread`：
```python
async def append_file(path: str, content: str) -> dict:
    """追加文件 - 宿主机执行"""
    try:
        host_path = _safe_path(path)
        def _append():
            os.makedirs(os.path.dirname(host_path), exist_ok=True)
            with open(host_path, 'a', encoding='utf-8') as f:
                f.write(content)
        await asyncio.to_thread(_append)
        return {"content": [{"type": "text", "text": f"Content appended: {path}"}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

#### 2.9 `get_current_time`（第 132-136 行）

改为 `async def`，内部逻辑不变（`datetime.now()` 是纯 CPU 操作，不阻塞）：
```python
async def get_current_time() -> dict:
    """获取当前时间 - 宿主机执行"""
    from datetime import datetime
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {"content": [{"type": "text", "text": now}]}
```

#### 2.10 `send_file_to_user`（第 138-146 行）

改为 `async def`，`_safe_path` + `os.path.exists` 用 `asyncio.to_thread` 包装
（NFS 等网络文件系统上 `os.path.exists` 可能阻塞几秒）：
```python
async def send_file_to_user(file_path: str) -> dict:
    """发送文件给用户 - 宿主机执行"""
    try:
        def _check():
            host_path = _safe_path(file_path)
            if not os.path.exists(host_path):
                return {"content": [{"type": "text", "text": f"Error: File not found: {file_path}"}]}
            return {"content": [{"type": "text", "text": f"File ready to send: {file_path}"}]}
        return await asyncio.to_thread(_check)
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}
```

#### 2.11 `browser_use`（第 148-150 行）

改为 `async def`，用 `_call_tool_endpoint_async`：
```python
async def browser_use(action: str, **kwargs) -> dict:
    return await _call_tool_endpoint_async("browser_use", {"action": action, **kwargs})
```

#### 2.12 返回字典（第 152-162 行）

用 `async_sandbox_tool_adapter` 替换 `sandbox_tool_adapter`：
```python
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

**改动量**：~70 行

---

### 修改 3：`react_agent.py` — execute_shell_command 改用异步

**文件**：`CoPaw/src/copaw/agents/react_agent.py`（第 261-272 行）

当前：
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

改为：
```python
if "execute_shell_command" not in disabled_tools:
    from .tools.sandbox_tools import async_sandbox_tool_adapter

    _manager_api = sandbox.manager_api
    _sandbox_id = sandbox.sandbox_id

    async def execute_shell_command(command: str) -> dict:
        return await _manager_api.call_tool_async(
            _sandbox_id, "run_shell_command", {"command": command}
        )

    toolkit.register_tool_function(
        async_sandbox_tool_adapter(execute_shell_command),
        namesake_strategy=namesake_strategy
    )
```

**说明**：
- `sandbox.manager_api.call_tool_async` 走 `SandboxHttpAsyncClient`（真正异步 HTTP）
- 复用同一个 `SandboxManager` 实例，共享 `container_mapping`
- 不需要创建 `BaseSandboxAsync`/`SandboxAsync` 实例（它们会创建新的 manager，mapping 不共享）
- 闭包捕获 `_manager_api` 和 `_sandbox_id`，避免每次调用时访问 sandbox 属性

**改动量**：~8 行

---

## 不需要修改的

| 部分 | 原因 |
|---|---|
| `tools/shell.py` | 已经是 `async def`（死代码，未被 `_create_toolkit` 注册） |
| `tools/file_io.py` | 已经是 `async def`（死代码 + `ReMeLightMemoryManager` 使用，不受影响） |
| `tools/file_search.py` | 已经是 `async def`（死代码） |
| `tools/get_current_time.py` | 已经是 `async def`（死代码） |
| `tools/get_token_usage.py` | 已经是 `async def` |
| `tools/memory_search.py` | 已经是 `async def` |
| `tools/view_image.py` | 已经是 `async def`（死代码） |
| `tools/send_file.py` | 已经是 `async def`（死代码） |
| `tools/desktop_screenshot.py` | 已经是 `async def`（死代码） |
| `tools/browser_control.py` | 已经是 `async def`（死代码） |
| `tools/sandbox_proxy.py` | 已废弃（DEPRECATED） |
| `create_host_only_tools()` | 返回的工具已经是 async |
| `tool_guard_mixin.py` | 已经是 async |
| `runner.py` | 沙箱生命周期保持同步，不需要改 |
| `_sandbox_recovery.py` | 不受影响（recovery 后 agent 会重建） |
| `config/context.py` | `ContextVar` 类型是 `Any`，兼容同步/异步 sandbox |
| `memory/reme_light_memory_manager.py` | 使用独立 async 工具文件，不受影响 |
| AgentScope Runtime 源码 | 不需要修改 |

---

## 改动量汇总

| 文件 | 改动行数 | 改动内容 |
|---|---|---|
| `CoPaw/src/copaw/agents/tools/sandbox_tools.py` | ~95 行 | adapter + 所有函数改 async |
| `CoPaw/src/copaw/agents/react_agent.py` | ~8 行 | execute_shell_command 改用 manager_api.call_tool_async |
| **总计** | **约 103 行** | |

---

## 影响范围确认

### 直接修改的文件（2 个）

1. `CoPaw/src/copaw/agents/tools/sandbox_tools.py` — 全部工具函数改 async
2. `CoPaw/src/copaw/agents/react_agent.py` — execute_shell_command 改 async

### 间接影响的模块（0 个）

- `runner.py`：调用 `create_sandbox_tools(sandbox)` 和 `_create_toolkit()`，
  但这些函数的签名和返回值类型不变（仍返回 dict of tool functions），无影响
- `tool_guard_mixin.py`：拦截 `_acting(tool_call)`，Toolkit 内部处理 async/sync，
  guard 层不关心工具是否 async，无影响
- `config/context.py`：`ContextVar[Any]` 存储 sandbox 实例，类型不变，无影响
- `_sandbox_recovery.py`：recovery 后重建 sandbox 实例，agent 会被重建，
  新的 `create_sandbox_tools` 会拿到新 sandbox，无影响

### 不受影响的外部依赖

- AgentScope Runtime（`agentscope_runtime`）：不修改，只使用已有的 `call_tool_async`
- AgentScope（`agentscope`）：不修改，Toolkit 已支持 async 工具函数
- 前端 / Backend：不涉及，SSE 流协议不变

---

## 风险点与应对

### 1. `functools.wraps` 对 async 函数的签名保留

`async_sandbox_tool_adapter` 用 `@functools.wraps(func)` 包装。
`inspect.iscoroutinefunction` 检查的是实际函数对象（wrapper 是 `async def`），返回 True。
`inspect.signature` 穿透 wraps 获取原始签名。**风险低**。

### 2. `manager_api.call_tool_async` 的连接管理

`_establish_connection_async` 每次调用创建新的 `SandboxHttpAsyncClient`（`httpx.AsyncClient`），
无状态，无连接池复用问题。**风险低**。

### 3. sandbox TTL 过期后的行为

sandbox 被 TTL 销毁后，`manager_api.call_tool_async` 会因容器不存在而报错。
这与当前 `sandbox.call_tool` 的行为一致。`runner.py` 的 `_ensure_sandbox` 会在下次
query 时重建容器，agent 也会被重建。**无额外风险**。

### 4. `view_image` 不需要 adapter

`view_image` 直接返回 `ToolResponse`，不经过 adapter。改为 `async def` 后，
Toolkit 直接 await 得到 `ToolResponse`。**无风险**。

---

## 验证方案

1. 启动 CoPaw，触发一个慢速 `execute_shell_command`（如 `sleep 10`）
2. 在命令执行期间，用另一个用户/会话发送消息
3. 观察 CoPaw 日志：第二个请求应**立即进入** `query_handler`，而不是等 10 秒
4. 观察 `execute_shell_command` 是否正常返回结果
5. 逐个测试所有修改过的工具：
   - `execute_shell_command`: `ls -la`、`sleep 5`
   - `read_file`: 读取一个已知文件
   - `write_file`: 写入一个测试文件
   - `append_file`: 追加内容
   - `glob_search`: `*.py`
   - `grep_search`: 搜索一个已知字符串
   - `browser_use`: 打开一个页面（如果环境支持）
   - `view_image`: 查看一张图片
   - `get_current_time`: 获取时间
   - `send_file_to_user`: 发送一个文件
6. 确认 `memory_search` 和 `get_token_usage`（宿主机工具）不受影响
7. 测试沙箱 TTL 过期后重建是否正常
