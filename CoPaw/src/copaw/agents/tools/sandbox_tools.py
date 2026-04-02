"""沙盒工具包装器 - 所有工具都在容器内执行"""
import httpx
from agentscope_runtime.adapters.agentscope.tool import sandbox_tool_adapter

def create_sandbox_tools(sandbox):
    """创建所有沙盒工具 - 直接调用 HTTP 端点"""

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

    def read_file(path: str) -> dict:
        """读取文件"""
        return _call_tool_endpoint("read_file", {"path": path})

    def write_file(path: str, content: str) -> dict:
        """写入文件"""
        return _call_tool_endpoint("write_file", {"path": path, "content": content})

    def append_file(path: str, content: str) -> dict:
        """追加文件"""
        return _call_tool_endpoint("append_file", {"path": path, "content": content})

    def glob_search(pattern: str, path: str = "/workspace") -> dict:
        """文件名搜索"""
        return _call_tool_endpoint("glob_search", {"pattern": pattern, "path": path})

    def grep_search(pattern: str, path: str = "/workspace", context_lines: int = 0) -> dict:
        """文件内容搜索"""
        return _call_tool_endpoint("grep_search", {"pattern": pattern, "path": path, "context_lines": context_lines})

    def view_image(path: str):
        """查看图片 - 处理 base64 source"""
        from agentscope.tool import ToolResponse
        from agentscope.message import ImageBlock, TextBlock

        # 调用容器端点
        result = _call_tool_endpoint("view_image", {"path": path})

        # 手动构造 ToolResponse
        content = []
        for block in result.get("content", []):
            if block.get("type") == "image":
                source = block.get("source", {})
                if source.get("type") == "base64":
                    # 转换为 AgentScope 的 Base64Source 格式
                    from agentscope.message import Base64Source
                    content.append(ImageBlock(
                        type="image",
                        source=Base64Source(
                            type="base64",
                            media_type=source.get("media_type", "image/png"),
                            data=source.get("data", "")
                        )
                    ))
                else:
                    content.append(ImageBlock(**block))
            elif block.get("type") == "text":
                content.append(TextBlock(**block))

        return ToolResponse(content=content)

    def get_current_time() -> dict:
        """获取当前时间"""
        return _call_tool_endpoint("get_current_time", {})

    def send_file_to_user(file_path: str) -> dict:
        """发送文件给用户"""
        return _call_tool_endpoint("send_file_to_user", {"file_path": file_path})

    def browser_use(action: str, **kwargs) -> dict:
        """浏览器自动化"""
        return _call_tool_endpoint("browser_use", {"action": action, **kwargs})

    return {
        'read_file': sandbox_tool_adapter(read_file),
        'write_file': sandbox_tool_adapter(write_file),
        'append_file': sandbox_tool_adapter(append_file),
        'glob_search': sandbox_tool_adapter(glob_search),
        'grep_search': sandbox_tool_adapter(grep_search),
        'view_image': view_image,  # 不使用 adapter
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
