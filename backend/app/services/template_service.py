import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, delete as sql_delete
from sqlalchemy.exc import OperationalError, ProgrammingError
from datetime import datetime
from app.models import (
    PlazaTemplate,
    PlazaTemplateLog,
    TemplateVersion,
    TemplateSkillBinding,
    TemplateMcpBinding,
    Permission,
    BusinessWorkspace,
)
from app.schemas.template import TemplateCreateRequest, TemplateUpdateRequest, TemplateResponse, TemplateDetailResponse, PublishVersionRequest
from app.schemas.common import PaginatedData
from app.core.exceptions import NotFoundException

logger = logging.getLogger(__name__)


class TemplateService:
    async def _enter_log_stats(
        self, org_id: int, template_ids: list[int]
    ) -> dict[int, tuple[int, int]]:
        """template_id -> (总进入次数, 去重用户数)"""
        if not template_ids:
            return {}
        try:
            stmt = (
                select(
                    PlazaTemplateLog.template_id,
                    func.count(PlazaTemplateLog.id).label("total"),
                    func.count(distinct(PlazaTemplateLog.user_id)).label(
                        "users"
                    ),
                )
                .where(
                    PlazaTemplateLog.org_id == org_id,
                    PlazaTemplateLog.template_id.in_(template_ids),
                )
                .group_by(PlazaTemplateLog.template_id)
            )
            result = await self.db.execute(stmt)
        except (OperationalError, ProgrammingError) as e:
            logger.warning(
                "plaza_template_logs 统计失败（请确认已建表）: %s",
                e,
            )
            return {}
        out: dict[int, tuple[int, int]] = {}
        for row in result.all():
            tid, total, users = row[0], row[1], row[2]
            out[int(tid)] = (int(total or 0), int(users or 0))
        return out

    async def _with_collect_meta(self, org_id: int, templates: list[PlazaTemplate], user_id: int | None) -> list[TemplateResponse]:
        collected_map: dict[int, int] = {}
        template_ids = [int(t.id) for t in templates]
        if user_id is not None and templates:
            collected_result = await self.db.execute(
                select(BusinessWorkspace.id, BusinessWorkspace.source_template_id).where(
                    BusinessWorkspace.org_id == org_id,
                    BusinessWorkspace.user_id == user_id,
                    BusinessWorkspace.type == 'personal_instance',
                    BusinessWorkspace.status == 'active',
                    BusinessWorkspace.source_template_id.in_(template_ids),
                )
            )
            for workspace_id, source_template_id in collected_result.all():
                if source_template_id is not None:
                    collected_map[int(source_template_id)] = int(workspace_id)

        stats = await self._enter_log_stats(org_id, template_ids)

        items: list[TemplateResponse] = []
        for t in templates:
            payload = TemplateResponse.model_validate(t).model_dump()
            ws_id = collected_map.get(int(t.id))
            payload["is_collected"] = ws_id is not None
            payload["collected_workspace_id"] = ws_id
            total, users = stats.get(int(t.id), (0, 0))
            payload["enter_click_count"] = total
            payload["users_count"] = users
            items.append(TemplateResponse.model_validate(payload))
        return items

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_template(self, org_id: int, creator_id: int, data: TemplateCreateRequest) -> TemplateResponse:
        # Create template
        template = PlazaTemplate(
            org_id=org_id,
            name=data.name,
            description=data.description,
            creator_id=creator_id,
            creator_type='admin',
            status='published',
            usage_mode=data.usage_mode,
            current_version=1,
            display_category=data.display_category,
            display_tags=data.display_tags,
            display_icon_url=data.display_icon_url,
            display_order=data.display_order,
            display_link=data.display_link,
            welcome_content=data.welcome_content,
            example_questions=data.example_questions,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(template)
        await self.db.flush()

        # Create version
        version = TemplateVersion(
            template_id=template.id,
            version=1,
            config_snapshot=data.config_snapshot,
            published_at=datetime.utcnow(),
            publisher_id=creator_id,
        )
        self.db.add(version)
        await self.db.flush()

        # Create permissions
        for perm in data.permissions:
            permission = Permission(
                org_id=org_id,
                asset_type='template',
                asset_id=template.id,
                grantee_type=perm['grantee_type'],
                grantee_id=perm['grantee_id'],
                created_at=datetime.utcnow(),
            )
            self.db.add(permission)

        await self.db.commit()
        await self.db.refresh(template)
        return TemplateResponse.model_validate(template)

    async def list_templates(
        self,
        org_id: int,
        page: int = 1,
        page_size: int = 20,
        status: str = None,
        user_id: int | None = None,
    ) -> PaginatedData:
        query = select(PlazaTemplate).where(PlazaTemplate.org_id == org_id)
        if status:
            query = query.where(PlazaTemplate.status == status)

        # Count
        count_query = select(func.count()).select_from(query.subquery())
        total = await self.db.scalar(count_query)

        # Paginate
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        templates = result.scalars().all()
        items = await self._with_collect_meta(org_id, templates, user_id)

        return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)

    async def list_templates_all(self, org_id: int, status: str = None, user_id: int | None = None) -> list[TemplateResponse]:
        query = select(PlazaTemplate).where(PlazaTemplate.org_id == org_id)
        if status:
            query = query.where(PlazaTemplate.status == status)
        result = await self.db.execute(query)
        templates = result.scalars().all()
        return await self._with_collect_meta(org_id, templates, user_id)

    async def get_template(self, template_id: int, org_id: int) -> TemplateDetailResponse:
        result = await self.db.execute(
            select(PlazaTemplate).where(PlazaTemplate.id == template_id, PlazaTemplate.org_id == org_id)
        )
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在")

        config_snapshot = {}
        skill_bindings_list = []
        mcp_bindings_list = []

        version_result = await self.db.execute(
            select(TemplateVersion).where(
                TemplateVersion.template_id == template_id,
                TemplateVersion.version == template.current_version
            )
        )
        version = version_result.scalar_one_or_none()

        if version:
            config_snapshot = version.config_snapshot or {}
            skill_bindings_result = await self.db.execute(
                select(TemplateSkillBinding).where(TemplateSkillBinding.template_version_id == version.id)
            )
            skill_bindings_list = [
                {"id": b.id, "skill_id": b.skill_id, "template_version_id": b.template_version_id}
                for b in skill_bindings_result.scalars().all()
            ]
            mcp_bindings_result = await self.db.execute(
                select(TemplateMcpBinding).where(TemplateMcpBinding.template_version_id == version.id)
            )
            mcp_bindings_list = [
                {"id": b.id, "mcp_id": b.mcp_id, "template_version_id": b.template_version_id}
                for b in mcp_bindings_result.scalars().all()
            ]

        perm_result = await self.db.execute(
            select(Permission).where(Permission.asset_type == 'template', Permission.asset_id == template_id)
        )
        permissions_list = [
            {"id": p.id, "grantee_type": p.grantee_type, "grantee_id": p.grantee_id}
            for p in perm_result.scalars().all()
        ]

        base = TemplateResponse.model_validate(template).model_dump()
        stats = await self._enter_log_stats(org_id, [template_id])
        total, users = stats.get(int(template_id), (0, 0))
        base["enter_click_count"] = total
        base["users_count"] = users

        return TemplateDetailResponse(
            **base,
            config_snapshot=config_snapshot,
            skill_bindings=skill_bindings_list,
            mcp_bindings=mcp_bindings_list,
            permissions=permissions_list,
        )

    async def update_template(self, template_id: int, data: TemplateUpdateRequest) -> TemplateResponse:
        result = await self.db.execute(select(PlazaTemplate).where(PlazaTemplate.id == template_id))
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在")

        if data.name is not None:
            template.name = data.name
        if data.description is not None:
            template.description = data.description
        if data.display_category is not None:
            template.display_category = data.display_category
        if data.display_tags is not None:
            template.display_tags = data.display_tags
        if data.display_icon_url is not None:
            template.display_icon_url = data.display_icon_url
        if data.display_order is not None:
            template.display_order = data.display_order
        if data.display_link is not None:
            template.display_link = data.display_link
        if data.welcome_content is not None:
            template.welcome_content = data.welcome_content
        if data.example_questions is not None:
            template.example_questions = data.example_questions

        template.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(template)
        return TemplateResponse.model_validate(template)

    async def delete_template(self, template_id: int):
        result = await self.db.execute(select(PlazaTemplate).where(PlazaTemplate.id == template_id))
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在")

        await self.db.execute(
            sql_delete(PlazaTemplateLog).where(
                PlazaTemplateLog.template_id == template_id
            )
        )
        # 删除权限
        await self.db.execute(sql_delete(Permission).where(Permission.asset_type == 'template', Permission.asset_id == template_id))
        # 删除版本及绑定
        versions_result = await self.db.execute(select(TemplateVersion).where(TemplateVersion.template_id == template_id))
        for v in versions_result.scalars().all():
            await self.db.execute(sql_delete(TemplateSkillBinding).where(TemplateSkillBinding.template_version_id == v.id))
            await self.db.execute(sql_delete(TemplateMcpBinding).where(TemplateMcpBinding.template_version_id == v.id))
            await self.db.delete(v)
        # 删除模板
        await self.db.delete(template)
        await self.db.commit()

    async def offline_template(self, template_id: int):
        result = await self.db.execute(select(PlazaTemplate).where(PlazaTemplate.id == template_id))
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在")

        template.status = 'offline'
        template.updated_at = datetime.utcnow()
        await self.db.commit()

    async def record_plaza_template_enter(
        self, org_id: int, template_id: int, user_id: int
    ) -> tuple[int, int]:
        """写入一条进入流水，返回该模板当前 (总次数, 去重人数)。"""
        result = await self.db.execute(
            select(PlazaTemplate.id).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
                PlazaTemplate.status == "published",
            )
        )
        if result.scalar_one_or_none() is None:
            raise NotFoundException("模板不存在或已下线")

        row = PlazaTemplateLog(
            org_id=org_id,
            template_id=template_id,
            user_id=user_id,
            created_at=datetime.utcnow(),
        )
        self.db.add(row)
        await self.db.commit()

        stats = await self._enter_log_stats(org_id, [template_id])
        return stats.get(int(template_id), (0, 0))
