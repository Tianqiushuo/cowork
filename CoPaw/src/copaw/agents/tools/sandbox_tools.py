"""沙盒工具包装器 - 部分工具在宿主机执行"""
import asyncio
import functools
import httpx
import os

from agentscope.message import TextBlock
from agentscope.tool import ToolResponse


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
            as_content = (
                MCPClientBase._convert_mcp_content_to_as_blocks(
                    mcp_res.content,
                )
            )
            return ToolResponse(
                content=as_content,
                metadata=mcp_res.meta,
            )
        except Exception:
            return ToolResponse(
                content=[TextBlock(text=str(res))],
            )
    return wrapper


def create_sandbox_tools(sandbox):
    """创建所有沙盒工具"""
    from copaw.config.context import get_current_workspace_dir
    from copaw.constant import WORKING_DIR

    # 获取工作区路径
    workspace_dir_path = get_current_workspace_dir()
    if workspace_dir_path:
        workspace_dir = str(workspace_dir_path)
    else:
        workspace_dir = str(WORKING_DIR)
    workspace_dir_abs = os.path.abspath(workspace_dir)

    # 获取沙盒容器的 HTTP 客户端信息
    info = sandbox.get_info()
    base_url = f"http://localhost:{info['ports'][0]}"
    token = (
        info.get('runtime_token')
        or info.get('token', 'secret_token123')
    )

    async def _call_tool_endpoint_async(
        tool_name: str,
        args: dict,
    ) -> dict:
        """异步调用工具的 HTTP 端点"""
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{base_url}/fastapi/tools/{tool_name}",
                json=args,
                headers={
                    "Authorization": f"Bearer {token}",
                },
            )
            response.raise_for_status()
            return response.json()

    def _safe_path(container_path: str) -> str:
        """安全地转换容器路径到宿主机路径"""
        if container_path.startswith(workspace_dir_abs):
            return container_path
        if not container_path.startswith("/workspace"):
            raise ValueError("Path must start with /workspace")
        relative = (
            container_path.removeprefix("/workspace/").lstrip("/")
        )
        host_path = os.path.abspath(
            os.path.join(workspace_dir, relative),
        )
        if (
            not host_path.startswith(workspace_dir_abs + os.sep)
            and host_path != workspace_dir_abs
        ):
            raise ValueError("Path traversal detected")
        return host_path

    async def read_file(path: str) -> dict:
        """读取文件 - 宿主机执行"""
        try:
            host_path = _safe_path(path)
            content = await asyncio.to_thread(
                lambda: open(
                    host_path, 'r', encoding='utf-8',
                ).read(),
            )
            return {
                "content": [
                    {"type": "text", "text": content},
                ],
            }
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {str(e)}"},
                ],
            }

    async def view_image(path: str):
        """查看图片 - 宿主机执行"""
        from agentscope.message import ImageBlock

        try:
            host_path = _safe_path(path)
            display_path = (
                path
                if path.startswith("/workspace")
                else "/workspace/"
                + os.path.relpath(host_path, workspace_dir_abs)
            )
            return ToolResponse(content=[
                ImageBlock(
                    type="image",
                    source={
                        "type": "url",
                        "url": display_path,
                    },
                ),
                TextBlock(
                    type="text",
                    text=f"Image: {os.path.basename(path)}",
                ),
            ])
        except Exception as e:
            return ToolResponse(content=[
                TextBlock(
                    type="text",
                    text=f"Error: {str(e)}",
                ),
            ])

    async def glob_search(
        pattern: str,
        path: str = "/workspace",
    ) -> dict:
        """文件名搜索 - 宿主机执行"""
        import glob
        try:
            host_path = _safe_path(path)
            search_pattern = os.path.join(host_path, pattern)
            matches = await asyncio.to_thread(
                glob.glob, search_pattern, recursive=True,
            )
            container_matches = [
                m.replace(workspace_dir, "/workspace")
                for m in matches
            ]
            return {
                "content": [
                    {
                        "type": "text",
                        "text": "\n".join(container_matches),
                    },
                ],
            }
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {str(e)}"},
                ],
            }

    async def grep_search(
        pattern: str,
        path: str = "/workspace",
        context_lines: int = 0,
    ) -> dict:
        """文件内容搜索 - 宿主机执行"""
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
            output = (
                stdout.decode()
                if stdout
                else "No matches found"
            )
            output = output.replace(
                workspace_dir, "/workspace",
            )
            return {
                "content": [
                    {"type": "text", "text": output},
                ],
            }
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {str(e)}"},
                ],
            }

    async def write_file(path: str, content: str) -> dict:
        """写入文件 - 宿主机执行"""
        try:
            host_path = _safe_path(path)

            def _write():
                os.makedirs(
                    os.path.dirname(host_path), exist_ok=True,
                )
                with open(
                    host_path, 'w', encoding='utf-8',
                ) as f:
                    f.write(content)

            await asyncio.to_thread(_write)
            return {
                "content": [
                    {
                        "type": "text",
                        "text": f"File written: {path}",
                    },
                ],
            }
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {str(e)}"},
                ],
            }

    async def append_file(path: str, content: str) -> dict:
        """追加文件 - 宿主机执行"""
        try:
            host_path = _safe_path(path)

            def _append():
                os.makedirs(
                    os.path.dirname(host_path), exist_ok=True,
                )
                with open(
                    host_path, 'a', encoding='utf-8',
                ) as f:
                    f.write(content)

            await asyncio.to_thread(_append)
            return {
                "content": [
                    {
                        "type": "text",
                        "text": f"Content appended: {path}",
                    },
                ],
            }
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {str(e)}"},
                ],
            }

    async def get_current_time() -> dict:
        """获取当前时间 - 宿主机执行"""
        from datetime import datetime
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return {
            "content": [{"type": "text", "text": now}],
        }

    async def send_file_to_user(file_path: str) -> dict:
        """发送文件给用户 - 宿主机执行"""
        try:
            def _check():
                host_path = _safe_path(file_path)
                if not os.path.exists(host_path):
                    return {
                        "content": [
                            {
                                "type": "text",
                                "text": f"Error: File not found: "
                                f"{file_path}",
                            },
                        ],
                    }
                return {
                    "content": [
                        {
                            "type": "text",
                            "text": f"File ready to send: "
                            f"{file_path}",
                        },
                    ],
                }

            return await asyncio.to_thread(_check)
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {str(e)}"},
                ],
            }

    async def browser_use(action: str, **kwargs) -> dict:
        """浏览器自动化 - 容器执行"""
        return await _call_tool_endpoint_async(
            "browser_use", {"action": action, **kwargs},
        )

    return {
        'read_file': async_sandbox_tool_adapter(read_file),
        'write_file': async_sandbox_tool_adapter(write_file),
        'append_file': async_sandbox_tool_adapter(append_file),
        'glob_search': async_sandbox_tool_adapter(glob_search),
        'grep_search': async_sandbox_tool_adapter(grep_search),
        'view_image': view_image,
        'get_current_time': async_sandbox_tool_adapter(
            get_current_time,
        ),
        'send_file_to_user': async_sandbox_tool_adapter(
            send_file_to_user,
        ),
        'browser_use': async_sandbox_tool_adapter(browser_use),
    }


def create_host_only_tools(memory_manager):
    """创建必须在宿主机执行的工具"""
    from .memory_search import create_memory_search_tool
    from .get_token_usage import get_token_usage

    tools = {}
    if memory_manager:
        tools['memory_search'] = create_memory_search_tool(
            memory_manager,
        )
    tools['get_token_usage'] = get_token_usage
    return tools
