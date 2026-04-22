from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
import os
import shutil
import zipfile
import re
from fastapi import UploadFile
from app.models import Skill, SkillVersion
from app.schemas.skill import SkillResponse, SkillCreateRequest, SkillVersionResponse
from app.core.exceptions import NotFoundException
from app.config import settings


def _validate_skill_zip(zf: zipfile.ZipFile) -> str:
    """校验 skill zip 结构，返回顶层目录名。"""
    top_entries = set()
    for name in zf.namelist():
        part = name.split("/")[0]
        if part:
            top_entries.add(part)
    if len(top_entries) != 1:
        raise ValueError(
            "skill ZIP 包结构不合规：解压后必须有且仅有一个顶层目录，"
            "请将所有文件放在一个以 skill 名称命名的文件夹中再打包"
        )
    top_dir = top_entries.pop()
    skill_md_path = f"{top_dir}/SKILL.md"
    if skill_md_path not in zf.namelist():
        raise ValueError(
            f"skill ZIP 包结构不合规：顶层目录 '{top_dir}' 下未找到 SKILL.md 文件"
        )
    return top_dir


class SkillService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_skills(self, org_id: int) -> list[SkillResponse]:
        result = await self.db.execute(
            select(Skill).where(Skill.owner_type == 'global', Skill.org_id == org_id, Skill.status == 'active')
        )
        return [SkillResponse.model_validate(s) for s in result.scalars().all()]

    async def list_user_skills(self, user_id: int) -> list[SkillResponse]:
        result = await self.db.execute(
            select(Skill).where(Skill.owner_type == 'user', Skill.owner_id == user_id, Skill.status == 'active')
        )
        return [SkillResponse.model_validate(s) for s in result.scalars().all()]

    async def create_skill(self, org_id: int, creator_id: int, data: SkillCreateRequest) -> SkillResponse:
        return await self._create(org_id, creator_id, 'global', data)

    async def create_user_skill(self, org_id: int, user_id: int, data: SkillCreateRequest) -> SkillResponse:
        return await self._create(org_id, user_id, 'user', data)

    async def _create(self, org_id: int, owner_id: int, owner_type: str, data: SkillCreateRequest) -> SkillResponse:
        skill = Skill(
            org_id=org_id, owner_type=owner_type, owner_id=owner_id,
            name=data.name, description=data.description,
            current_version=0, status='active', creator_id=owner_id, created_at=datetime.utcnow()
        )
        self.db.add(skill)
        await self.db.commit()
        await self.db.refresh(skill)

        # 如果是全局 Skill，自动创建 all 权限
        if owner_type == 'global':
            from app.models import Permission
            perm = Permission(
                org_id=org_id, asset_type='skill', asset_id=skill.id,
                grantee_type='all', grantee_id='0',
                created_at=datetime.utcnow()
            )
            self.db.add(perm)
            await self.db.commit()

        return SkillResponse.model_validate(skill)

    async def update_skill(self, skill_id: int, data: SkillCreateRequest) -> SkillResponse:
        result = await self.db.execute(select(Skill).where(Skill.id == skill_id))
        skill = result.scalar_one_or_none()
        if not skill:
            raise NotFoundException("Skill 不存在")
        if data.name:
            skill.name = data.name
        if data.description is not None:
            skill.description = data.description
        await self.db.commit()
        await self.db.refresh(skill)
        return SkillResponse.model_validate(skill)

    async def delete_skill(self, skill_id: int):
        from sqlalchemy import update
        from app.models import InstanceSkillBinding, BusinessWorkspace, Notification

        result = await self.db.execute(select(Skill).where(Skill.id == skill_id))
        skill = result.scalar_one_or_none()
        if not skill:
            raise NotFoundException("Skill 不存在")
        skill.status = 'deleted'

        # 批量更新绑定为 detached
        await self.db.execute(
            update(InstanceSkillBinding)
            .where(InstanceSkillBinding.skill_id == skill_id, InstanceSkillBinding.status == 'active')
            .values(status='detached', updated_at=datetime.utcnow())
        )

        # 查询受影响的工作区所有者并发送通知
        binding_result = await self.db.execute(
            select(InstanceSkillBinding.workspace_id)
            .where(InstanceSkillBinding.skill_id == skill_id, InstanceSkillBinding.status == 'detached')
        )
        workspace_ids = [row[0] for row in binding_result.all()]

        if workspace_ids:
            ws_result = await self.db.execute(
                select(BusinessWorkspace.user_id).where(BusinessWorkspace.id.in_(workspace_ids))
            )
            user_ids = set(row[0] for row in ws_result.all())

            for uid in user_ids:
                notif = Notification(
                    org_id=skill.org_id, user_id=uid,
                    type='skill_update_available',
                    title=f'Skill "{skill.name}" 已被移除',
                    content=f'全局 Skill "{skill.name}" 已被管理员删除，相关工作区绑定已自动解除。',
                    ref_type='skill', ref_id=skill_id,
                    created_at=datetime.utcnow()
                )
                self.db.add(notif)

        await self.db.commit()

    async def publish_version(self, skill_id: int, changelog: str, file: UploadFile) -> SkillVersionResponse:
        result = await self.db.execute(select(Skill).where(Skill.id == skill_id))
        skill = result.scalar_one_or_none()
        if not skill:
            raise NotFoundException("Skill 不存在")

        new_version = skill.current_version + 1

        # 校验 ZIP 包结构
        content = await file.read()
        import io
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            _validate_skill_zip(zf)

        # 保存文件
        skill_dir = os.path.join(settings.STORAGE_ROOT, 'skills', str(skill_id))
        os.makedirs(skill_dir, exist_ok=True)
        package_path = os.path.join(skill_dir, f'v{new_version}.zip')
        with open(package_path, 'wb') as f:
            f.write(content)

        # 创建版本记录
        version = SkillVersion(
            skill_id=skill_id, version=new_version, changelog=changelog,
            package_path=package_path, published_at=datetime.utcnow()
        )
        self.db.add(version)

        # 更新 Skill 当前版本
        skill.current_version = new_version
        skill.latest_package_path = package_path

        await self.db.commit()
        await self.db.refresh(version)
        return SkillVersionResponse.model_validate(version)

    async def list_versions(self, skill_id: int) -> list[SkillVersionResponse]:
        result = await self.db.execute(
            select(SkillVersion).where(SkillVersion.skill_id == skill_id).order_by(SkillVersion.version.desc())
        )
        return [SkillVersionResponse.model_validate(v) for v in result.scalars().all()]

    async def create_from_zip(self, org_id: int, owner_id: int, owner_type: str, file: UploadFile) -> SkillResponse:
        """从 ZIP 文件创建 Skill（提取 SKILL.md 元数据）"""
        import tempfile

        # 保存临时文件
        temp_dir = tempfile.mkdtemp()
        temp_zip = os.path.join(temp_dir, file.filename or 'skill.zip')
        content = await file.read()
        with open(temp_zip, 'wb') as f:
            f.write(content)

        try:
            # 校验 ZIP 包结构 + 解析 SKILL.md
            with zipfile.ZipFile(temp_zip, 'r') as zf:
                _validate_skill_zip(zf)

                skill_md = None
                for name in zf.namelist():
                    if name.endswith('SKILL.md') or name.endswith('skill.md'):
                        skill_md = zf.read(name).decode('utf-8')
                        break

                if not skill_md:
                    raise ValueError("ZIP 文件中未找到 SKILL.md")

                # 解析 frontmatter
                match = re.match(r'^---\s*\n(.*?)\n---\s*\n', skill_md, re.DOTALL)
                if not match:
                    raise ValueError("SKILL.md 缺少 frontmatter")

                frontmatter = match.group(1)
                name_match = re.search(r'name:\s*(.+)', frontmatter)
                desc_match = re.search(r'description:\s*(.+)', frontmatter)

                skill_name = name_match.group(1).strip() if name_match else file.filename.replace('.zip', '')
                skill_desc = desc_match.group(1).strip() if desc_match else None

            # 创建 Skill
            skill = Skill(
                org_id=org_id, owner_type=owner_type, owner_id=owner_id,
                name=skill_name, description=skill_desc,
                current_version=1, status='active', creator_id=owner_id, created_at=datetime.utcnow()
            )
            self.db.add(skill)
            await self.db.flush()

            # 保存 ZIP 到正式路径
            skill_dir = os.path.join(settings.STORAGE_ROOT, 'skills', str(skill.id))
            os.makedirs(skill_dir, exist_ok=True)
            package_path = os.path.join(skill_dir, 'v1.zip')
            shutil.copy(temp_zip, package_path)

            # 创建版本记录
            version = SkillVersion(
                skill_id=skill.id, version=1, changelog='初始版本',
                package_path=package_path, published_at=datetime.utcnow()
            )
            self.db.add(version)

            skill.latest_package_path = package_path

            # 如果是全局 Skill，自动创建 all 权限
            if owner_type == 'global':
                from app.models import Permission
                perm = Permission(
                    org_id=org_id, asset_type='skill', asset_id=skill.id,
                    grantee_type='all', grantee_id='0',
                    created_at=datetime.utcnow()
                )
                self.db.add(perm)

            await self.db.commit()
            await self.db.refresh(skill)

            return SkillResponse.model_validate(skill)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
