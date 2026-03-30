from fastapi import APIRouter, Depends
from app.deps import require_admin, Principal

router = APIRouter(prefix="/sandbox", tags=["admin-sandbox"])


@router.get("/status")
async def get_sandbox_status(
    principal: Principal = Depends(require_admin),
):
    """查询沙箱容器状态（管理员）"""
    return {
        "message": "Sandbox status endpoint - to be implemented",
        "note": "Requires CoPaw to expose sandbox manager API"
    }


@router.post("/recycle/{workspace_id}")
async def recycle_sandbox(
    workspace_id: int,
    principal: Principal = Depends(require_admin),
):
    """手动回收指定 workspace 的沙箱容器（管理员）"""
    return {
        "message": f"Recycle sandbox for workspace {workspace_id}",
        "note": "To be implemented"
    }
