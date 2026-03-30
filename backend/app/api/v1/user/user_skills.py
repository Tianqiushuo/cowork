from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.skill import SkillResponse, SkillCreateRequest, SkillVersionResponse
from app.services.skill_service import SkillService

router = APIRouter(prefix="/skills", tags=["user-skills"])


@router.get("", response_model=list[SkillResponse])
async def list_my_skills(principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).list_user_skills(principal.user_id)


@router.post("", response_model=SkillResponse)
async def create_skill(data: SkillCreateRequest, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).create_user_skill(principal.org_id, principal.user_id, data)


@router.put("/{skill_id}", response_model=SkillResponse)
async def update_skill(skill_id: int, data: SkillCreateRequest, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).update_skill(skill_id, data)


@router.delete("/{skill_id}")
async def delete_skill(skill_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await SkillService(db).delete_skill(skill_id)
    return {"message": "ok"}


@router.post("/{skill_id}/versions", response_model=SkillVersionResponse)
async def publish_version(
    skill_id: int,
    changelog: str = Form(...),
    file: UploadFile = File(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await SkillService(db).publish_version(skill_id, changelog, file)


@router.get("/{skill_id}/versions", response_model=list[SkillVersionResponse])
async def list_versions(skill_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await SkillService(db).list_versions(skill_id)
