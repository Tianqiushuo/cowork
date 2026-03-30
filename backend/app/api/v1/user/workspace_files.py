from fastapi import APIRouter, Depends, Request, UploadFile, File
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
    """列出工作区文件"""
    ws = await _get_workspace(workspace_id, principal, db)
    copaw = request.app.state.copaw_client
    return await copaw.list_agent_files(ws.copaw_agent_id)


@router.get("/files/{filename:path}")
async def read_file(
    workspace_id: int,
    filename: str,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """读取工作区文件"""
    ws = await _get_workspace(workspace_id, principal, db)
    copaw = request.app.state.copaw_client
    return await copaw.get_agent_file(ws.copaw_agent_id, filename)


@router.put("/files/{filename:path}")
async def write_file(
    workspace_id: int,
    filename: str,
    body: dict,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """写入工作区文件"""
    ws = await _get_workspace(workspace_id, principal, db)
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许编辑文件")
    copaw = request.app.state.copaw_client
    return await copaw.put_agent_file(ws.copaw_agent_id, filename, body.get("content", ""))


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
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """上传 ZIP 到工作区"""
    ws = await _get_workspace(workspace_id, principal, db)
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许上传文件")

    if not file.filename.endswith('.zip'):
        raise BadRequestException("只支持 ZIP 格式")

    workspace_dir = Path(f"/data/workspaces/{ws.org_id}/{workspace_id}")
    workspace_dir.mkdir(parents=True, exist_ok=True)

    content = await file.read()
    if len(content) > 100 * 1024 * 1024:  # 100MB
        raise BadRequestException("文件大小不能超过 100MB")

    try:
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            for name in zf.namelist():
                if '..' in name or name.startswith('/'):
                    raise BadRequestException("ZIP 文件包含非法路径")
            zf.extractall(workspace_dir)
    except zipfile.BadZipFile:
        raise BadRequestException("无效的 ZIP 文件")

    return {"success": True, "message": "上传成功"}


@router.get("/system-prompt-files")
async def get_system_prompt_files(
    workspace_id: int,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取启用的 System Prompt 文件列表"""
    ws = await _get_workspace(workspace_id, principal, db)
    copaw = request.app.state.copaw_client
    return await copaw.get_system_prompt_files(ws.copaw_agent_id)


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
    copaw = request.app.state.copaw_client
    return await copaw.set_system_prompt_files(ws.copaw_agent_id, files)

