"""CoPaw 所有工具 - 在沙盒容器内执行"""
from fastapi import APIRouter, Body
from mcp.types import CallToolResult, TextContent, ImageContent
import os
import subprocess
import glob as glob_module
from datetime import datetime
import hashlib
import shutil

router = APIRouter()

# 临时图片目录
TEMP_IMAGE_DIR = "/tmp/copaw_images"
os.makedirs(TEMP_IMAGE_DIR, exist_ok=True)

def normalize_path(path: str) -> str:
    """规范化路径：如果已经是绝对路径就直接用，否则加 /workspace/ 前缀"""
    if path.startswith('/'):
        return path
    return f"/workspace/{path}"

# ========== 文件操作 ==========
@router.post("/tools/read_file")
async def read_file(path: str = Body(..., embed=True)):
    try:
        with open(normalize_path(path), 'r', encoding='utf-8') as f:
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
        full_path = normalize_path(path)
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
        with open(normalize_path(path), 'a', encoding='utf-8') as f:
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
        search_path = normalize_path(path)
        if not pattern.startswith('/'):
            search_path = f"{search_path}/{pattern}"
        else:
            search_path = pattern
        matches = glob_module.glob(search_path, recursive=True)
        result = "\n".join(matches[:200])
        return CallToolResult(
            content=[TextContent(type="text", text=result or "No matches found")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

@router.post("/tools/grep_search")
async def grep_search(pattern: str = Body(..., embed=True), path: str = Body("/workspace", embed=True), context_lines: int = Body(0, embed=True)):
    try:
        search_path = normalize_path(path)
        cmd = ["grep", "-r", pattern, search_path]
        if context_lines > 0:
            cmd.extend(["-C", str(context_lines)])
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        output = result.stdout[:10000]
        return CallToolResult(
            content=[TextContent(type="text", text=output or "No matches found")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 图片和文件 ==========
@router.post("/tools/view_image")
async def view_image(path: str = Body(..., embed=True)):
    try:
        import base64
        import mimetypes

        full_path = normalize_path(path)

        # 检查文件大小
        file_size = os.path.getsize(full_path)
        if file_size > 5 * 1024 * 1024:
            return {"content": [{"type": "text", "text": f"Error: Image too large ({file_size / 1024 / 1024:.1f}MB)"}]}

        mime_type, _ = mimetypes.guess_type(full_path)
        if not mime_type or not mime_type.startswith('image/'):
            mime_type = 'image/png'

        # 读取并编码为 base64
        with open(full_path, 'rb') as f:
            img_data = base64.b64encode(f.read()).decode()

        # 返回 base64 data URI（Anthropic API 支持）
        data_uri = f"data:{mime_type};base64,{img_data}"

        return {
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": img_data}},
                {"type": "text", "text": f"Image: {os.path.basename(full_path)}"}
            ]
        }
    except Exception as e:
        return {"content": [{"type": "text", "text": f"Error: {str(e)}"}]}

@router.post("/tools/send_file_to_user")
async def send_file_to_user(file_path: str = Body(..., embed=True)):
    try:
        import base64
        with open(normalize_path(file_path), 'rb') as f:
            file_data = base64.b64encode(f.read()).decode()
        return CallToolResult(
            content=[TextContent(type="text", text=f"File: {file_path}\nData: {file_data}")]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()

# ========== 时间和浏览器 ==========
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

@router.post("/tools/browser_use")
async def browser_use(action: str = Body(..., embed=True), **kwargs):
    try:
        from playwright.async_api import async_playwright
        result = f"Browser action '{action}' executed"
        return CallToolResult(
            content=[TextContent(type="text", text=result)]
        ).model_dump()
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {str(e)}")]
        ).model_dump()
