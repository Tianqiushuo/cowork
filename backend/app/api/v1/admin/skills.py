from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.skill import SkillResponse, SkillCreateRequest, SkillVersionResponse
from app.services.skill_service import SkillService
from app.core.exceptions import NotFoundException

router = APIRouter(prefix="/skills", tags=["admin-skills"])


@router.get("", response_model=list[SkillResponse])
async def list_skills(principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).list_skills(principal.org_id)


@router.post("", response_model=SkillResponse)
async def create_skill(data: SkillCreateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).create_skill(principal.org_id, principal.user_id, data)


@router.put("/{skill_id}", response_model=SkillResponse)
async def update_skill(skill_id: int, data: SkillCreateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).update_skill(skill_id, data)


@router.delete("/{skill_id}")
async def delete_skill(skill_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await SkillService(db).delete_skill(skill_id)
    return {"message": "ok"}


@router.post("/{skill_id}/versions", response_model=SkillVersionResponse)
async def publish_version(
    skill_id: int,
    changelog: str = Form(...),
    file: UploadFile = File(...),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await SkillService(db).publish_version(skill_id, changelog, file)


@router.get("/{skill_id}/versions", response_model=list[SkillVersionResponse])
async def list_versions(skill_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).list_versions(skill_id)


@router.get("/{skill_id}", response_model=SkillResponse)
async def get_skill(skill_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    from app.models import Skill
    result = await db.execute(select(Skill).where(Skill.id == skill_id))
    skill = result.scalar_one_or_none()
    if not skill:
        raise NotFoundException("Skill 不存在")
    return SkillResponse.model_validate(skill)


@router.get("/{skill_id}/versions/{version}", response_model=SkillVersionResponse)
async def get_version(skill_id: int, version: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    from app.models import SkillVersion
    result = await db.execute(
        select(SkillVersion).where(SkillVersion.skill_id == skill_id, SkillVersion.version == version)
    )
    ver = result.scalar_one_or_none()
    if not ver:
        raise NotFoundException("版本不存在")
    return SkillVersionResponse.model_validate(ver)


@router.post("/upload", response_model=SkillResponse)
async def upload_skill(
    file: UploadFile = File(...),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """上传 ZIP 文件创建全局 Skill"""
    return await SkillService(db).create_from_zip(principal.org_id, principal.user_id, 'global', file)
