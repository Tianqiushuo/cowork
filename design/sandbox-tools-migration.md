# CoPaw 工具沙盒化实施方案

## 目标

**将所有 CoPaw 工具迁移到沙盒容器内执行，禁止回退到宿主机。**

- 所有工具（read_file、write_file、glob_search、grep_search、view_image、get_current_time 等）都在容器内执行
- 容器失败时重启容器，不回退到宿主机
- Agent 只能看到沙盒工具，无法访问宿主机

---

## 架构设计

```
Agent 调用工具
  ↓
sandbox.call_tool("read_file", {"path": "test.txt"})
  ↓
HTTP POST → 沙盒容器 /fastapi/tools/read_file
  ↓
容器内执行：open("/workspace/test.txt", "r")
  ↓
失败？→ 重启容器 → 重试
  ↓
返回结果 → sandbox_tool_adapter 转换格式 → Agent
```

**关键原则：容器失败 = 重启容器，绝不回退宿主机**

---

## 实施步骤

### 步骤 1：创建完整的沙盒工具路由

创建 `copaw-sandbox-extension/copaw_tools.py`：

```python
"""CoPaw 所有工具 - 在沙盒容器内执行"""
from fastapi import APIRouter, Body
from mcp.types import CallToolResult, TextContent
import os
import subprocess
import glob as glob_module
from datetime import datetime

router = APIRouter()

# ========== 文件操作 ==========
@router.post("/tools/read_file")
async def read_file(path: str = Body(..., embed=True)):
    try:
        with open(f"/workspace/{path}", 'r', encoding='utf-8') as f:
            return CallToolResult(
                content=[TextContent(type="text", text=f.read())]
            ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

@router.post("/tools/write_file")
async def write_file(path: str = Body(..., embed=True), content: str = Body(..., embed=True)):
    try:
        full_path = f"/workspace/{path}"
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return CallToolResult(
            content=[TextContent(type="text", text=f"Success: wrote to {path}")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

@router.post("/tools/append_file")
async def append_file(path: str = Body(..., embed=True), content: str = Body(..., embed=True)):
    try:
        with open(f"/workspace/{path}", 'a', encoding='utf-8') as f:
            f.write(content)
        return CallToolResult(
            content=[TextContent(type="text", text=f"Success: appended to {path}")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 文件搜索 ==========
@router.post("/tools/glob_search")
async def glob_search(pattern: str = Body(..., embed=True), path: str = Body("/workspace", embed=True)):
    try:
        search_path = f"{path}/{pattern}" if not pattern.startswith('/') else pattern
        matches = glob_module.glob(search_path, recursive=True)
        result = "\n".join(matches[:200])  # 限制 200 条
        return CallToolResult(
            content=[TextContent(type="text", text=result or "No matches found")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

@router.post("/tools/grep_search")
async def grep_search(
    pattern: str = Body(..., embed=True),
    path: str = Body("/workspace", embed=True),
    context_lines: int = Body(0, embed=True)
):
    try:
        cmd = ["grep", "-r", pattern, path]
        if context_lines > 0:
            cmd.extend(["-C", str(context_lines)])
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        output = result.stdout[:10000]  # 限制 10KB
        return CallToolResult(
            content=[TextContent(type="text", text=output or "No matches found")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 图片处理 ==========
@router.post("/tools/view_image")
async def view_image(path: str = Body(..., embed=True)):
    try:
        import base64
        with open(f"/workspace/{path}", 'rb') as f:
            img_data = base64.b64encode(f.read()).decode()
        return CallToolResult(
            content=[TextContent(type="text", text=f"data:image/png;base64,{img_data}")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 时间工具 ==========
@router.post("/tools/get_current_time")
async def get_current_time():
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return CallToolResult(
            content=[TextContent(type="text", text=now)]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 文件发送 ==========
@router.post("/tools/send_file_to_user")
async def send_file_to_user(file_path: str = Body(..., embed=True)):
    try:
        import base64
        with open(f"/workspace/{file_path}", 'rb') as f:
            file_data = base64.b64encode(f.read()).decode()
        return CallToolResult(
            content=[TextContent(type="text", text=f"File: {file_path}\nData: {file_data}")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 浏览器控制 ==========
@router.post("/tools/browser_use")
async def browser_use(action: str = Body(..., embed=True), **kwargs):
    """
    浏览器自动化工具
    支持的 action: navigate, click, type, screenshot, snapshot 等
    """
    try:
        # 这里调用 Playwright 实现
        # 需要在容器内安装 playwright 和 chromium
        from playwright.async_api import async_playwright
        
        # 简化示例，实际需要完整实现
        result = f"Browser action '{action}' executed"
        return CallToolResult(
            content=[TextContent(type="text", text=result)]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()
```

**注意：以下工具需要特殊处理**

```python
# ========== 不在容器内实现的工具 ==========

# 1. memory_search - 依赖宿主机记忆管理器，保持在宿主机
# 2. get_token_usage - 依赖宿主机数据库，保持在宿主机
```




### 步骤 2：启动容器并安装依赖

```bash
# 1. 启动容器
docker run -d --name copaw-sandbox \
  agentscope-registry.ap-southeast-1.cr.aliyuncs.com/agentscope:latest \
  tail -f /dev/null

# 2. 安装 Playwright 和浏览器
docker exec copaw-sandbox pip install playwright
docker exec copaw-sandbox playwright install chromium
docker exec copaw-sandbox playwright install-deps

# 3. 复制工具文件到容器
docker cp copaw-sandbox-extension/copaw_tools.py copaw-sandbox:/app/

# 4. 进入容器修改配置
docker exec -it copaw-sandbox bash

# 在容器内执行：
cat >> /app/agentscope_runtime/sandbox/box/shared/main.py << 'EOF'

# Register CoPaw tools
from copaw_tools import router as copaw_router
app.include_router(copaw_router, prefix='/fastapi')
EOF

exit
```


### 步骤 3：保存为本地镜像

```bash
# 提交容器为本地镜像（覆盖原镜像名，CoPaw 直接使用）
docker commit copaw-sandbox \
  agentscope-registry.ap-southeast-1.cr.aliyuncs.com/agentscope/runtime-sandbox-base:latest

# 清理临时容器
docker rm -f copaw-sandbox
```

### 步骤 4：创建 CoPaw 工具包装器

创建 `CoPaw/src/copaw/agents/tools/sandbox_tools.py`：

```python
"""沙盒工具包装器 - 所有工具都在容器内执行"""
from agentscope_runtime.adapters.agentscope.tool import sandbox_tool_adapter

def create_sandbox_tools(sandbox):
    """创建所有沙盒工具"""
    
    def read_file(path: str) -> dict:
        """读取文件"""
        return sandbox.call_tool("read_file", {"path": path})
    
    def write_file(path: str, content: str) -> dict:
        """写入文件"""
        return sandbox.call_tool("write_file", {"path": path, "content": content})
    
    def append_file(path: str, content: str) -> dict:
        """追加文件"""
        return sandbox.call_tool("append_file", {"path": path, "content": content})
    
    def glob_search(pattern: str, path: str = "/workspace") -> dict:
        """文件名搜索"""
        return sandbox.call_tool("glob_search", {"pattern": pattern, "path": path})
    
    def grep_search(pattern: str, path: str = "/workspace", context_lines: int = 0) -> dict:
        """文件内容搜索"""
        return sandbox.call_tool("grep_search", {"pattern": pattern, "path": path, "context_lines": context_lines})
    
    def view_image(path: str) -> dict:
        """查看图片"""
        return sandbox.call_tool("view_image", {"path": path})
    
    def get_current_time() -> dict:
        """获取当前时间"""
        return sandbox.call_tool("get_current_time", {})
    
    def send_file_to_user(file_path: str) -> dict:
        """发送文件给用户"""
        return sandbox.call_tool("send_file_to_user", {"file_path": file_path})
    
    def browser_use(action: str, **kwargs) -> dict:
        """浏览器自动化"""
        return sandbox.call_tool("browser_use", {"action": action, **kwargs})
    
    # 用 sandbox_tool_adapter 包装所有工具
    return {
        'read_file': sandbox_tool_adapter(read_file),
        'write_file': sandbox_tool_adapter(write_file),
        'append_file': sandbox_tool_adapter(append_file),
        'glob_search': sandbox_tool_adapter(glob_search),
        'grep_search': sandbox_tool_adapter(grep_search),
        'view_image': sandbox_tool_adapter(view_image),
        'get_current_time': sandbox_tool_adapter(get_current_time),
        'send_file_to_user': sandbox_tool_adapter(send_file_to_user),
        'browser_use': sandbox_tool_adapter(browser_use),
    }

def create_host_only_tools(memory_manager, token_manager):
    """创建必须在宿主机执行的工具（不经过沙盒）"""
    from .memory_search import create_memory_search_tool
    from .get_token_usage import get_token_usage
    
    return {
        'memory_search': create_memory_search_tool(memory_manager),
        'get_token_usage': get_token_usage,
    }
```


### 步骤 5：修改 react_agent.py（强制沙盒模式）

在 `CoPaw/src/copaw/agents/react_agent.py` 的 `_create_toolkit` 方法中：

```python
def _create_toolkit(self, namesake_strategy="skip") -> Toolkit:
    toolkit = Toolkit()
    
    # 获取沙盒实例（必须存在）
    from ...config.context import get_current_sandbox
    sandbox = get_current_sandbox()
    
    if not sandbox:
        raise RuntimeError("Sandbox is required but not available. All tools must run in sandbox.")
    
    # 注册所有沙盒工具
    from .tools.sandbox_tools import create_sandbox_tools, create_host_only_tools
    sandbox_tools = create_sandbox_tools(sandbox)
    
    for name, tool_func in sandbox_tools.items():
        toolkit.register_tool_function(tool_func, name=name)
    
    # 注册宿主机专用工具（memory_search, get_token_usage）
    if self.memory_manager:
        host_tools = create_host_only_tools(self.memory_manager, None)
        for name, tool_func in host_tools.items():
            toolkit.register_tool_function(tool_func, name=name)
    
    # execute_shell_command 使用 run_shell_command
    def execute_shell_command(command: str) -> dict:
        return sandbox.call_tool("run_shell_command", {"command": command})
    
    toolkit.register_tool_function(
        sandbox_tool_adapter(execute_shell_command),
        name="execute_shell_command"
    )
    
    return toolkit
```


### 步骤 6：移除宿主机工具回退逻辑

修改 `CoPaw/src/copaw/agents/tools/sandbox_proxy.py`：

```python
# 删除或注释掉所有 shell 命令模拟代码
# 删除 should_route_to_sandbox() 的判断逻辑
# 所有工具调用失败时，只重启容器，不回退宿主机
```

修改 `CoPaw/src/copaw/app/runner/runner.py` 的错误处理：

```python
# 容器调用失败时的处理
try:
    result = sandbox.call_tool(tool_name, args)
except Exception as e:
    logger.error(f"Sandbox tool failed: {e}")
    # 重启容器
    sandbox = await self._restart_sandbox()
    # 重试一次
    result = sandbox.call_tool(tool_name, args)
```


## 工具分类

### 在沙盒容器内执行的工具（9个）
- ✅ read_file, write_file, append_file
- ✅ glob_search, grep_search
- ✅ view_image
- ✅ get_current_time
- ✅ send_file_to_user
- ✅ browser_use（需要安装 Playwright）
- ✅ execute_shell_command (通过 run_shell_command)

### 在宿主机执行的工具（2个例外）
- ⚠️ memory_search - 依赖宿主机记忆管理器
- ⚠️ get_token_usage - 依赖宿主机数据库

### 不支持的工具（1个）
- ❌ desktop_screenshot - 需要桌面环境（已移除）

---


```bash
# 测试容器端点
docker run -d --name test agentscope-registry.ap-southeast-1.cr.aliyuncs.com/agentscope/runtime-sandbox-base:latest
docker exec test curl -X POST http://localhost:8000/fastapi/tools/read_file \
  -H "Content-Type: application/json" -d '{"path": "test.txt"}'
docker exec test curl -X POST http://localhost:8000/fastapi/tools/glob_search \
  -H "Content-Type: application/json" -d '{"pattern": "*.py"}'
docker rm -f test

# 端到端测试
curl -X POST http://localhost:8088/query -d '{"input": "read file test.txt"}'
curl -X POST http://localhost:8088/query -d '{"input": "search for *.py files"}'
```

---

## 关键原则

1. **所有工具都在容器内执行** - 无例外
2. **容器失败 = 重启容器** - 不回退宿主机
3. **Agent 无法访问宿主机** - 只能看到沙盒工具
4. **强制沙盒模式** - sandbox 不存在时抛出异常

---

## 文件清单

**新建：**
- `copaw-sandbox-extension/copaw_tools.py` - 所有工具的容器端点
- `CoPaw/src/copaw/agents/tools/sandbox_tools.py` - 工具包装器

**修改：**
- `CoPaw/src/copaw/agents/react_agent.py` - 强制沙盒，注册所有工具
- `CoPaw/src/copaw/agents/tools/sandbox_proxy.py` - 移除宿主机回退逻辑
- `CoPaw/src/copaw/app/runner/runner.py` - 容器失败时重启

**删除（可选）：**
- `CoPaw/src/copaw/agents/tools/file_io.py` - 宿主机文件操作（已废弃）
- `CoPaw/src/copaw/agents/tools/file_search.py` - 宿主机搜索（已废弃）

**实施时间：** 5-7 天
