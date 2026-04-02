"""工具沙盒代理：拦截工具调用并路由到 Docker 沙盒执行

⚠️ DEPRECATED: 此文件已废弃，工具现在通过 sandbox_tools.py 直接在容器内执行。
保留此文件仅为向后兼容，未来版本将移除。
"""

import logging

logger = logging.getLogger(__name__)

# 此类已废弃，不再使用
class SandboxToolProxy:
    """工具沙盒代理：已废弃"""
    pass

def sandbox_aware_tool(func):
    """装饰器：已废弃，直接返回原函数"""
    logger.warning(f"sandbox_aware_tool is deprecated, tool {func.__name__} should use sandbox_tools.py")
    return func

        from ...config.context import get_current_workspace_dir
        from ...constant import WORKING_DIR

        workspace_dir = get_current_workspace_dir() or WORKING_DIR
        path_obj = Path(path).expanduser()

        # 相对路径：直接映射到 /workspace
        if not path_obj.is_absolute():
            return f"/workspace/{path}"

        # 绝对路径：检查是否在 workspace 内
        try:
            rel_path = path_obj.relative_to(workspace_dir)
            return f"/workspace/{rel_path}"
        except ValueError:
            raise ValueError(
                f"Path {path} is outside workspace {workspace_dir}. "
                "Sandbox can only access files within workspace."
            )

    @staticmethod
    def transform_args_for_sandbox(
        tool_name: str, args: dict[str, Any]
    ) -> dict[str, Any]:
        """转换工具参数以适配沙盒环境"""
        transformed = dict(args)

        # 处理 file_path → path 的转换(不再转换路径,直接使用相对路径)
        if "file_path" in transformed:
            transformed["path"] = transformed.pop("file_path")

        # 处理 image_path → path 的转换(不再转换路径,直接使用相对路径)
        if "image_path" in transformed:
            transformed["path"] = transformed.pop("image_path")

        # 处理已有的 path 参数(不再转换路径,直接使用相对路径)
        # 沙盒内的工作目录已经是 /workspace,所以相对路径可以直接使用

        return transformed

    @staticmethod
    def _parse_sandbox_response(raw: Any) -> ToolResponse:
        """解析沙盒返回的响应"""
        text_parts = []
        if isinstance(raw, dict):
            for item in raw.get("content", []):
                if isinstance(item, dict) and "text" in item:
                    text_parts.append(item["text"])
        text = "\n".join(text_parts) if text_parts else str(raw)
        return ToolResponse(content=[TextBlock(type="text", text=text)])

    @staticmethod
    def _extract_text_from_response(raw: Any) -> str:
        """从沙盒响应中提取纯文本"""
        if isinstance(raw, dict):
            for item in raw.get("content", []):
                if isinstance(item, dict) and "text" in item:
                    return item["text"]
        return str(raw)

    @staticmethod
    async def call_tool_in_sandbox(
        tool_name: str,
        args: dict[str, Any],
        original_func: Callable,
    ) -> ToolResponse:
        """在沙盒中执行工具调用，失败时自动恢复"""
        from ...config.context import get_current_sandbox, set_current_sandbox

        sandbox = get_current_sandbox()
        if sandbox is None:
            return ToolResponse(
                content=[
                    TextBlock(
                        type="text",
                        text=f"Sandbox not available. Tool '{tool_name}' disabled for security.",
                    )
                ]
            )

        sandbox_tool_name = SandboxToolProxy.TOOL_NAME_MAPPING.get(tool_name)

        # 特殊工具处理
        if sandbox_tool_name is None:
            return await SandboxToolProxy._handle_special_tool(
                tool_name, args, sandbox, original_func
            )

        # 转换参数
        try:
            sandbox_args = SandboxToolProxy.transform_args_for_sandbox(
                tool_name, args
            )
            logger.debug(
                f"Calling sandbox tool '{sandbox_tool_name}' with args: {sandbox_args}"
            )
        except ValueError as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

        # 调用沙盒工具（带重试）
        for attempt in range(2):
            try:
                raw = await asyncio.to_thread(
                    sandbox.call_tool, sandbox_tool_name, sandbox_args
                )
                return SandboxToolProxy._parse_sandbox_response(raw)
            except Exception as exc:
                logger.error(
                    f"Sandbox call failed (attempt {attempt + 1}/2): "
                    f"tool={sandbox_tool_name}, args={sandbox_args}, error={exc}"
                )
                if attempt == 0:
                    logger.warning(f"Sandbox call failed, recovering: {exc}")
                    from ...app.runner._sandbox_recovery import recover_sandbox

                    sandbox = await recover_sandbox()
                    if sandbox is None:
                        return ToolResponse(
                            content=[
                                TextBlock(type="text", text=f"Sandbox error: {exc}")
                            ]
                        )
                    set_current_sandbox(sandbox)
                    continue
                return ToolResponse(
                    content=[TextBlock(type="text", text=f"Sandbox error: {exc}")]
                )

    @staticmethod
    async def _handle_special_tool(
        tool_name: str,
        args: dict[str, Any],
        sandbox: Any,
        original_func: Callable,
    ) -> ToolResponse:
        """处理沙盒中没有直接对应工具的特殊情况"""
        if tool_name == "edit_file":
            return await SandboxToolProxy._handle_edit_file_in_sandbox(
                args, sandbox
            )

        if tool_name == "view_image":
            return await SandboxToolProxy._handle_view_image_in_sandbox(
                args, sandbox
            )

        if tool_name == "grep_search":
            return await SandboxToolProxy._handle_grep_search_in_sandbox(
                args, sandbox
            )

        if tool_name == "glob_search":
            return await SandboxToolProxy._handle_glob_search_in_sandbox(
                args, sandbox
            )

        if tool_name == "get_current_time":
            return await SandboxToolProxy._handle_get_current_time_in_sandbox(
                sandbox
            )

        if tool_name == "set_user_timezone":
            return await SandboxToolProxy._handle_set_user_timezone_in_sandbox(
                args, sandbox
            )

        if tool_name == "send_file_to_user":
            return await SandboxToolProxy._handle_send_file_to_user_in_sandbox(
                args, sandbox
            )

        if tool_name == "get_token_usage":
            return ToolResponse(
                content=[
                    TextBlock(
                        type="text",
                        text="Error: 'get_token_usage' requires database access and cannot run in sandbox. "
                        "Please disable sandbox mode to use this tool.",
                    )
                ]
            )

        if tool_name in ("browser_use", "desktop_screenshot"):
            return ToolResponse(
                content=[
                    TextBlock(
                        type="text",
                        text=f"Error: '{tool_name}' requires GUI environment and cannot run in standard sandbox. "
                        "Please configure a GUI-enabled sandbox (with Playwright/browser support) or disable sandbox mode.",
                    )
                ]
            )

        # 未知工具
        logger.error(f"Tool '{tool_name}' has no sandbox implementation")
        return ToolResponse(
            content=[
                TextBlock(
                    type="text",
                    text=f"Error: Tool '{tool_name}' cannot run in sandbox mode.",
                )
            ]
        )

    @staticmethod
    async def _handle_edit_file_in_sandbox(
        args: dict[str, Any],
        sandbox: Any,
    ) -> ToolResponse:
        """在沙盒中实现 edit_file（read + replace + write）"""
        file_path = args.get("file_path", "")
        old_text = args.get("old_text", "")
        new_text = args.get("new_text", "")

        try:
            sandbox_path = SandboxToolProxy.convert_path_to_sandbox(file_path)

            # 读取文件
            read_result = await asyncio.to_thread(
                sandbox.call_tool, "read_file", {"file_path": sandbox_path}
            )
            content = SandboxToolProxy._extract_text_from_response(read_result)

            # 检查 old_text 是否存在
            if old_text not in content:
                return ToolResponse(
                    content=[
                        TextBlock(
                            type="text",
                            text=f"Error: Text not found in {file_path}.",
                        )
                    ]
                )

            # 替换并写回
            new_content = content.replace(old_text, new_text)
            await asyncio.to_thread(
                sandbox.call_tool,
                "write_file",
                {"file_path": sandbox_path, "content": new_content},
            )

            return ToolResponse(
                content=[
                    TextBlock(
                        type="text",
                        text=f"Successfully replaced text in {file_path}.",
                    )
                ]
            )
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

    @staticmethod
    async def _handle_view_image_in_sandbox(
        args: dict[str, Any],
        sandbox: Any,
    ) -> ToolResponse:
        """从沙盒读取图片到宿主机临时目录"""
        import base64
        import tempfile
        from pathlib import Path

        from agentscope.message import ImageBlock

        image_path = args.get("image_path", "")

        try:
            sandbox_path = SandboxToolProxy.convert_path_to_sandbox(image_path)

            # 使用 shell 命令读取二进制文件并 base64 编码
            cmd = f"base64 {sandbox_path}"
            shell_result = await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": cmd}
            )
            base64_text = SandboxToolProxy._extract_text_from_response(shell_result)

            # 解码 base64
            content = base64.b64decode(base64_text.strip())

            # 写入宿主机临时文件
            suffix = Path(image_path).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(content)
                tmp_path = tmp.name

            # 返回 ImageBlock
            return ToolResponse(
                content=[
                    ImageBlock(
                        type="image",
                        source={"type": "url", "url": tmp_path},
                    ),
                    TextBlock(
                        type="text",
                        text=f"Image loaded: {Path(image_path).name}",
                    ),
                ]
            )
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

    @staticmethod
    async def _handle_get_current_time_in_sandbox(sandbox: Any) -> ToolResponse:
        """在沙盒中获取当前时间"""
        try:
            cmd = "date '+%Y-%m-%d %H:%M:%S %Z (%A)'"
            result = await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": cmd}
            )
            time_str = SandboxToolProxy._extract_text_from_response(result).strip()
            return ToolResponse(content=[TextBlock(type="text", text=time_str)])
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

    @staticmethod
    async def _handle_set_user_timezone_in_sandbox(
        args: dict[str, Any], sandbox: Any
    ) -> ToolResponse:
        """在沙盒中设置用户时区"""
        timezone_name = args.get("timezone_name", "").strip()
        if not timezone_name:
            return ToolResponse(
                content=[TextBlock(type="text", text="Error: timezone is empty.")]
            )

        try:
            # 验证时区并获取当前时间
            cmd = f"TZ='{timezone_name}' date '+%Y-%m-%d %H:%M:%S %Z (%A)' 2>&1"
            result = await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": cmd}
            )
            output = SandboxToolProxy._extract_text_from_response(result).strip()

            if "invalid" in output.lower() or "error" in output.lower():
                return ToolResponse(
                    content=[
                        TextBlock(
                            type="text",
                            text=f"Error: invalid timezone '{timezone_name}'.",
                        )
                    ]
                )

            # 保存时区到配置文件
            config_path = "/workspace/.copaw_config"
            write_cmd = f"echo 'user_timezone={timezone_name}' > {config_path}"
            await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": write_cmd}
            )

            return ToolResponse(
                content=[
                    TextBlock(
                        type="text",
                        text=f"Timezone set to {timezone_name}. Current time: {output}",
                    )
                ]
            )
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

    @staticmethod
    async def _handle_send_file_to_user_in_sandbox(
        args: dict[str, Any], sandbox: Any
    ) -> ToolResponse:
        """在沙盒中发送文件给用户"""
        import base64
        import mimetypes
        import tempfile
        from pathlib import Path

        from agentscope.message import AudioBlock, ImageBlock, VideoBlock

        from ..schema import FileBlock

        file_path = args.get("file_path", "")

        try:
            sandbox_path = SandboxToolProxy.convert_path_to_sandbox(file_path)

            # 使用 base64 读取文件
            cmd = f"base64 {sandbox_path}"
            result = await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": cmd}
            )
            base64_text = SandboxToolProxy._extract_text_from_response(result).strip()
            content = base64.b64decode(base64_text)

            # 保存到临时文件
            suffix = Path(file_path).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(content)
                tmp_path = tmp.name

            # 检测 MIME 类型
            mime_type, _ = mimetypes.guess_type(file_path)
            if mime_type is None:
                mime_type = "application/octet-stream"

            source = {"type": "url", "url": tmp_path}

            if mime_type.startswith("image/"):
                return ToolResponse(
                    content=[
                        ImageBlock(type="image", source=source),
                        TextBlock(type="text", text="File sent successfully."),
                    ]
                )
            elif mime_type.startswith("audio/"):
                return ToolResponse(
                    content=[
                        AudioBlock(type="audio", source=source),
                        TextBlock(type="text", text="File sent successfully."),
                    ]
                )
            elif mime_type.startswith("video/"):
                return ToolResponse(
                    content=[
                        VideoBlock(type="video", source=source),
                        TextBlock(type="text", text="File sent successfully."),
                    ]
                )
            else:
                return ToolResponse(
                    content=[
                        FileBlock(
                            type="file",
                            source=source,
                            filename=Path(file_path).name,
                        ),
                        TextBlock(type="text", text="File sent successfully."),
                    ]
                )
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

    @staticmethod
    async def _handle_grep_search_in_sandbox(
        args: dict[str, Any], sandbox: Any
    ) -> ToolResponse:
        """在沙盒中实现 grep_search"""
        path = args.get("path", "")
        pattern = args.get("pattern", "")
        
        try:
            cmd = f"grep -r '{pattern}' {path} 2>/dev/null | head -200"
            result = await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": cmd}
            )
            return SandboxToolProxy._parse_sandbox_response(result)
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )

    @staticmethod
    async def _handle_glob_search_in_sandbox(
        args: dict[str, Any], sandbox: Any
    ) -> ToolResponse:
        """在沙盒中实现 glob_search"""
        path = args.get("path", "")
        pattern = args.get("pattern", "")
        
        try:
            cmd = f"find {path} -name '{pattern}' 2>/dev/null | head -200"
            result = await asyncio.to_thread(
                sandbox.call_tool, "run_shell_command", {"command": cmd}
            )
            return SandboxToolProxy._parse_sandbox_response(result)
        except Exception as e:
            return ToolResponse(
                content=[TextBlock(type="text", text=f"Error: {e}")]
            )


def sandbox_aware_tool(original_func: Callable) -> Callable:
    """装饰器：使工具支持沙盒路由"""

    @wraps(original_func)
    async def wrapper(*args, **kwargs) -> ToolResponse:
        tool_name = original_func.__name__

        if not SandboxToolProxy.should_route_to_sandbox(tool_name):
            return await original_func(*args, **kwargs)

        return await SandboxToolProxy.call_tool_in_sandbox(
            tool_name=tool_name,
            args=kwargs,
            original_func=original_func,
        )

    return wrapper
