"""沙盒工具包装器 - 部分工具在宿主机执行"""
import httpx
import os
from agentscope_runtime.adapters.agentscope.tool import sandbox_tool_adapter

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

    # 获取沙盒容器的 HTTP 客户端
    info = sandbox.get_info()
    base_url = f"http://localhost:{info['ports'][0]}"
    token = info.get('runtime_token') or info.get('token', 'secret_token123')

    def _call_tool_endpoint(tool_name: str, args: dict) -> dict:
        """直接调用工具的 HTTP 端点"""
        with httpx.Client(timeout=60.0) as client:
            response = client.post(
                f"{base_url}/fastapi/tools/{tool_name}",
                json=args,
                headers={"Authorization": f"Bearer {token}"}
            )
            response.raise_for_status()
            return response.json()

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

    def read_file(path: str) -> dict:
        """读取文件 - 宿主机执行"""
        try:
            host_path = _safe_path(path)
            with open(host_path, 'r', encoding='utf-8') as f:
                return {"content": [{"type": "text", "text": f.read()}]}
        except Exception as e:
            return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}

    def view_image(path: str):
        """查看图片 - 宿主机执行"""
        from agentscope.tool import ToolResponse
        from agentscope.message import ImageBlock, TextBlock

        try:
            host_path = _safe_path(path)
            # 返回给 LLM 的 URL 使用容器路径格式（/workspace/...），不暴露宿主机路径
            # model_factory.py 中的 _format_anthropic_image_block 会处理这个路径
            display_path = path if path.startswith("/workspace") else "/workspace/" + os.path.relpath(host_path, workspace_dir_abs)
            return ToolResponse(content=[
                ImageBlock(type="image", source={"type": "url", "url": display_path}),
                TextBlock(type="text", text=f"Image: {os.path.basename(path)}")
            ])
        except Exception as e:
            return ToolResponse(content=[
                TextBlock(type="text", text=f"Error: {str(e)}")
            ])

    def glob_search(pattern: str, path: str = "/workspace") -> dict:
        """文件名搜索 - 宿主机执行"""
        import glob
        try:
            host_path = _safe_path(path)
            search_pattern = os.path.join(host_path, pattern)
            matches = glob.glob(search_pattern, recursive=True)
            # 转换回容器路径格式
            container_matches = [
                m.replace(workspace_dir, "/workspace") for m in matches
            ]
            return {"content": [{"type": "text", "text": "\n".join(container_matches)}]}
        except Exception as e:
            return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}

    def grep_search(pattern: str, path: str = "/workspace", context_lines: int = 0) -> dict:
        """文件内容搜索 - 宿主机执行"""
        import subprocess
        try:
            host_path = _safe_path(path)
            cmd = ["grep", "-r", "-n"]
            if context_lines > 0:
                cmd.extend(["-C", str(context_lines)])
            cmd.extend([pattern, host_path])
            result = subprocess.run(cmd, capture_output=True, text=True)
            output = result.stdout if result.stdout else "No matches found"
            # 转换回容器路径格式
            output = output.replace(workspace_dir, "/workspace")
            return {"content": [{"type": "text", "text": output}]}
        except Exception as e:
            return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}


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

    def browser_use(action: str, **kwargs) -> dict:
        """浏览器自动化 - 容器执行"""
        return _call_tool_endpoint("browser_use", {"action": action, **kwargs})

    return {
        'read_file': sandbox_tool_adapter(read_file),
        'write_file': sandbox_tool_adapter(write_file),
        'append_file': sandbox_tool_adapter(append_file),
        'glob_search': sandbox_tool_adapter(glob_search),
        'grep_search': sandbox_tool_adapter(grep_search),
        'view_image': view_image,
        'get_current_time': sandbox_tool_adapter(get_current_time),
        'send_file_to_user': sandbox_tool_adapter(send_file_to_user),
        'browser_use': sandbox_tool_adapter(browser_use),
    }

def create_host_only_tools(memory_manager):
    """创建必须在宿主机执行的工具"""
    from .memory_search import create_memory_search_tool
    from .get_token_usage import get_token_usage

    tools = {}
    if memory_manager:
        tools['memory_search'] = create_memory_search_tool(memory_manager)
    tools['get_token_usage'] = get_token_usage
    return tools
