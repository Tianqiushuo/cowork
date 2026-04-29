from fastapi import APIRouter, Depends, Request, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace
from app.core.exceptions import NotFoundException, ForbiddenException, BadRequestException
import zipfile
import io
from pathlib import Path

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["user-workspace-files"])


async def _get_workspace(workspace_id: int, principal: Principal, db: AsyncSession) -> BusinessWorkspace:
    """获取并验证工作区权限"""
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    ws = ws_result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    return ws


@router.get("/files")
async def list_files(
    workspace_id: int,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """文件管理器用：列出 docs 目录下的所有文件（递归）"""
    from datetime import datetime
    ws = await _get_workspace(workspace_id, principal, db)
    docs_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs")

    if not docs_dir.exists():
        return []

    files = []
    for file_path in docs_dir.rglob('*'):
        if file_path == docs_dir:
            continue
        stat = file_path.stat()
        relative_path = file_path.relative_to(docs_dir)
        if file_path.is_file():
            files.append({
                "filename": str(relative_path),
                "path": str(file_path),
                "size": stat.st_size,
                "type": "file",
                "created_time": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            })
        elif file_path.is_dir():
            files.append({
                "filename": str(relative_path),
                "path": str(file_path),
                "size": 0,
                "type": "folder",
                "created_time": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            })

    return files


@router.get("/core-files")
async def list_core_files(
    workspace_id: int,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """工作区文件页面用：列出根目录下的核心 .md 文件（不包括子目录）"""
    from datetime import datetime
    ws = await _get_workspace(workspace_id, principal, db)
    workspace_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}")

    if not workspace_dir.exists():
        return []

    files = []
    for file_path in workspace_dir.glob("*.md"):
        if file_path.is_file():
            stat = file_path.stat()
            files.append({
                "filename": file_path.name,
                "path": str(file_path),
                "size": stat.st_size,
                "type": "file",
                "created_time": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            })

    return files


@router.get("/core-files/{filename:path}")
async def read_core_file(
    workspace_id: int,
    filename: str,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """工作区文件页面用：读取根目录下的核心文件"""
    ws = await _get_workspace(workspace_id, principal, db)
    file_path = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/{filename}")

    if not file_path.exists() or not file_path.is_file():
        raise NotFoundException("文件不存在")

    try:
        content = file_path.read_text(encoding='utf-8')
        return {"content": content}
    except UnicodeDecodeError:
        raise BadRequestException("文件编码错误，无法预览")


@router.get("/files/{filename:path}")
async def read_file(
    workspace_id: int,
    filename: str,
    request: Request,
    download: int = 0,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """文件管理器用：读取 docs 目录下的文件"""
    from fastapi.responses import FileResponse
    import mimetypes
    ws = await _get_workspace(workspace_id, principal, db)
    file_path = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs/{filename}")

    if not file_path.exists() or not file_path.is_file():
        raise NotFoundException("文件不存在")

    # 下载模式：直接返回原始文件流
    if download:
        media_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
        return FileResponse(file_path, media_type=media_type, filename=file_path.name)

    # 预览模式：文本文件返回JSON
    text_extensions = ['.txt', '.md', '.json', '.xml', '.csv', '.log', '.py', '.js', '.ts', '.html', '.css']
    if any(filename.lower().endswith(ext) for ext in text_extensions):
        try:
            content = file_path.read_text(encoding='utf-8')
            return {"content": content}
        except UnicodeDecodeError:
            raise BadRequestException("文件编码错误，无法预览")

    # 其他文件直接返回文件流
    media_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    return FileResponse(file_path, media_type=media_type)


@router.put("/files/{filename:path}")
async def write_file(
    workspace_id: int,
    filename: str,
    body: dict,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """文件管理器用：写入 docs 目录下的文件"""
    ws = await _get_workspace(workspace_id, principal, db)
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许编辑文件")
    # 写入 docs 目录
    docs_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs")
    docs_dir.mkdir(parents=True, exist_ok=True)
    file_path = docs_dir / filename
    file_path.write_text(body.get("content", ""), encoding="utf-8")
    return {"success": True}


@router.put("/core-files/{filename:path}")
async def write_core_file(
    workspace_id: int,
    filename: str,
    body: dict,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """工作区文件页面用：写入根目录下的核心文件"""
    ws = await _get_workspace(workspace_id, principal, db)
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许编辑文件")
    # 写入根目录
    workspace_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}")
    workspace_dir.mkdir(parents=True, exist_ok=True)
    file_path = workspace_dir / filename
    file_path.write_text(body.get("content", ""), encoding="utf-8")
    # 同时同步到 CoPaw
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    result = await worker.client.put_agent_file(ws.copaw_agent_id, filename, body.get("content", ""))
    # 清除缓存 agent，确保 prompt 文件变更生效
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return result


@router.get("/download")
async def download_workspace(
    workspace_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """下载工作区为 ZIP"""
    ws = await _get_workspace(workspace_id, principal, db)
    workspace_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}")

    if not workspace_dir.exists():
        raise NotFoundException("工作区目录不存在")

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for file_path in workspace_dir.rglob('*'):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(workspace_dir))

    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=workspace_{workspace_id}.zip"}
    )


@router.post("/upload")
async def upload_workspace(
    workspace_id: int,
    file: UploadFile = File(...),
    path: str = Form(""),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """上传文件到工作区 docs 目录"""
    ws = await _get_workspace(workspace_id, principal, db)

    workspace_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs")
    if path:
        workspace_dir = workspace_dir / path
    workspace_dir.mkdir(parents=True, exist_ok=True)

    content = await file.read()
    if len(content) > 100 * 1024 * 1024:  # 100MB
        raise BadRequestException("文件大小不能超过 100MB")

    file_path = workspace_dir / file.filename
    file_path.write_bytes(content)

    return {"success": True, "message": "上传成功", "filename": file.filename}


@router.post("/mkdir")
async def create_folder(
    workspace_id: int,
    body: dict,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """创建文件夹"""
    ws = await _get_workspace(workspace_id, principal, db)

    folder_name = body.get("name", "").strip()
    path = body.get("path", "").strip()
    if not folder_name:
        raise BadRequestException("文件夹名称不能为空")

    base_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs")
    if path:
        base_dir = base_dir / path
    folder_path = base_dir / folder_name
    folder_path.mkdir(parents=True, exist_ok=True)

    return {"success": True, "message": "创建成功"}


@router.post("/rename")
async def rename_file(
    workspace_id: int,
    body: dict,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """重命名文件或文件夹"""
    ws = await _get_workspace(workspace_id, principal, db)

    old_name = body.get("old_name", "").strip()
    new_name = body.get("new_name", "").strip()
    if not old_name or not new_name:
        raise BadRequestException("文件名不能为空")

    base_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs")
    old_path = base_dir / old_name
    new_path = base_dir / new_name

    if not old_path.exists():
        raise NotFoundException("文件不存在")
    if new_path.exists():
        raise BadRequestException("目标文件已存在")

    old_path.rename(new_path)
    return {"success": True, "message": "重命名成功"}


@router.delete("/files/{filename:path}")
async def delete_file(
    workspace_id: int,
    filename: str,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """文件管理器用：删除 docs 目录下的文件或文件夹"""
    import shutil
    ws = await _get_workspace(workspace_id, principal, db)

    file_path = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}/docs/{filename}")
    if not file_path.exists():
        raise NotFoundException("文件不存在")

    if file_path.is_dir():
        shutil.rmtree(file_path)
    else:
        file_path.unlink()

    return {"success": True, "message": "删除成功"}


@router.get("/system-prompt-files")
async def get_system_prompt_files(
    workspace_id: int,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取启用的 System Prompt 文件列表"""
    ws = await _get_workspace(workspace_id, principal, db)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    return await worker.client.get_system_prompt_files(ws.copaw_agent_id)


@router.put("/system-prompt-files")
async def set_system_prompt_files(
    workspace_id: int,
    files: list[str],
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """设置启用的 System Prompt 文件列表"""
    ws = await _get_workspace(workspace_id, principal, db)
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许修改配置")
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    result = await worker.client.set_system_prompt_files(ws.copaw_agent_id, files)
    # 清除缓存 agent，确保下次查询使用新 prompt
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return result

