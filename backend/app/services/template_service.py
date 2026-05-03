import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import (
    select,
    func,
    distinct,
    delete as sql_delete,
    exists,
    false,
    literal,
    union_all,
)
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
    User,
    SysDict,
    ai_app_layer_join_on,
    dict_display_name,
)
from app.schemas.template import TemplateCreateRequest, TemplateUpdateRequest, TemplateResponse, TemplateDetailResponse, PublishVersionRequest
from app.schemas.common import PaginatedData
from app.core.exceptions import NotFoundException
from app.services.display_tags_mapping import map_display_tags_name_by_id
from app.deps import Principal

logger = logging.getLogger(__name__)
class TemplateService:
    @staticmethod
    def _plaza_permission_exists_union(
        principal: Principal,
        template_id_expr,
    ):
        """广场数据权限：EXISTS( UNION ALL all/department/user )。"""
        org_id = principal.org_id
        viewer_user_id = principal.user_id
        dept_ids = [
            str(d).strip()
            for d in (principal.dept_hierarchy or [])
            if d is not None and str(d).strip()
        ]
        p = Permission
        common = (
            p.org_id == org_id,
            p.asset_type == "template",
            p.asset_id == template_id_expr,
        )
        # 三段命中任一即可可见：全员、部门链命中、指定用户。
        q_all = (
            select(literal(1))
            .select_from(p)
            .where(*common, p.grantee_type == "all")
            .correlate_except(Permission)
        )
        dept_ok = p.grantee_id.in_(dept_ids) if dept_ids else false()
        q_dept = (
            select(literal(1))
            .select_from(p)
            .where(
                *common,
                p.grantee_type == "department",
                dept_ok,
            )
            .correlate_except(Permission)
        )
        q_user = (
            select(literal(1))
            .select_from(p)
            .where(
                *common,
                p.grantee_type == "user",
                p.grantee_id == str(viewer_user_id),
            )
            .correlate_except(Permission)
        )
        permission_union = union_all(q_all, q_dept, q_user).subquery("perm_hit")
        # 外层只判断子查询是否有记录，不返回任何权限明细。
        return exists(
            select(literal(1))
            .select_from(permission_union)
            .correlate(PlazaTemplate)
        )

    async def _map_display_tags_name(
        self,
        templates: list[PlazaTemplate],
    ) -> dict[int, list[str]]:
        """查询标签字典并将模板 display_tags 反查为 display_tags_name。"""
        return await map_display_tags_name_by_id(self.db, templates)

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

    async def _with_collect_meta(
        self,
        org_id: int,
        rows: list[tuple[PlazaTemplate, str | None]],
        user_id: int | None,
    ) -> list[TemplateResponse]:
        templates = [r[0] for r in rows]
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
        tags_name_map = await self._map_display_tags_name(templates)

        items: list[TemplateResponse] = []
        for t, dname in rows:
            payload = TemplateResponse.model_validate(t).model_dump()
            ws_id = collected_map.get(int(t.id))
            payload["is_collected"] = ws_id is not None
            payload["collected_workspace_id"] = ws_id
            total, users = stats.get(int(t.id), (0, 0))
            payload["enter_click_count"] = total
            payload["users_count"] = users
            payload["display_category_name"] = dict_display_name(dname)
            payload["display_tags_name"] = tags_name_map.get(int(t.id), [])
            items.append(TemplateResponse.model_validate(payload))
        return items

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _load_template_response(self, template_id: int) -> TemplateResponse:
        """主表 LEFT JOIN sys_dict 取 display_category_name（与列表查询一致）。"""
        row = await self.db.execute(
            select(PlazaTemplate, SysDict.name)
            .outerjoin(
                SysDict,
                ai_app_layer_join_on(PlazaTemplate.display_category),
            )
            .where(PlazaTemplate.id == template_id)
        )
        one = row.one_or_none()
        if not one:
            raise NotFoundException("模板不存在")
        template, dname = one[0], one[1]
        payload = TemplateResponse.model_validate(template).model_dump()
        payload["display_category_name"] = dict_display_name(dname)
        return TemplateResponse.model_validate(payload)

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
        return await self._load_template_response(int(template.id))

    async def list_templates(
        self,
        org_id: int,
        page: int = 1,
        page_size: int = 20,
        status: str = None,
        user_id: int | None = None,
    ) -> PaginatedData:
        base_where = [PlazaTemplate.org_id == org_id]
        if status:
            base_where.append(PlazaTemplate.status == status)

        count_q = select(func.count()).select_from(PlazaTemplate).where(*base_where)
        total = await self.db.scalar(count_q)

        list_q = (
            select(PlazaTemplate, SysDict.name)
            .outerjoin(
                SysDict,
                ai_app_layer_join_on(PlazaTemplate.display_category),
            )
            .where(*base_where)
            .order_by(PlazaTemplate.display_order.asc(), PlazaTemplate.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self.db.execute(list_q)
        paired = [(r[0], r[1]) for r in result.all()]
        items = await self._with_collect_meta(org_id, paired, user_id)

        return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)

    async def list_plaza_templates(
        self,
        principal: Principal,
        page: int = 1,
        page_size: int = 20,
        status: str = "published",
    ) -> PaginatedData:
        """用户广场分页列表（permission 子查询，仅广场使用）。"""
        base_where = [
            PlazaTemplate.org_id == principal.org_id,
            PlazaTemplate.status == status,
            self._plaza_permission_exists_union(principal, PlazaTemplate.id),
        ]
        count_q = select(func.count()).select_from(PlazaTemplate).where(*base_where)
        total = await self.db.scalar(count_q)
        list_q = (
            select(PlazaTemplate, SysDict.name)
            .outerjoin(
                SysDict,
                ai_app_layer_join_on(PlazaTemplate.display_category),
            )
            .where(*base_where)
            .order_by(PlazaTemplate.display_order.asc(), PlazaTemplate.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self.db.execute(list_q)
        paired = [(r[0], r[1]) for r in result.all()]
        items = await self._with_collect_meta(
            principal.org_id, paired, principal.user_id
        )
        return PaginatedData(
            items=items, total=total or 0, page=page, page_size=page_size
        )

    async def list_templates_all(
        self, org_id: int, status: str = None, user_id: int | None = None
    ) -> list[TemplateResponse]:
        base_where = [PlazaTemplate.org_id == org_id]
        if status:
            base_where.append(PlazaTemplate.status == status)

        list_q = (
            select(PlazaTemplate, SysDict.name)
            .outerjoin(
                SysDict,
                ai_app_layer_join_on(PlazaTemplate.display_category),
            )
            .where(*base_where)
            .order_by(PlazaTemplate.display_order.asc(), PlazaTemplate.created_at.desc())
        )
        result = await self.db.execute(list_q)
        paired = [(r[0], r[1]) for r in result.all()]
        return await self._with_collect_meta(org_id, paired, user_id)

    async def list_plaza_template_cards(
        self,
        principal: Principal,
        status: str = "published",
    ) -> list[TemplateResponse]:
        """用户广场卡片全量列表（permission 子查询，仅广场使用）。"""
        # 仅返回当前租户、已发布、且命中 permission 的模板卡片。
        base_where = [
            PlazaTemplate.org_id == principal.org_id,
            PlazaTemplate.status == status,
            self._plaza_permission_exists_union(principal, PlazaTemplate.id),
        ]
        list_q = (
            select(PlazaTemplate, SysDict.name)
            .outerjoin(
                SysDict,
                ai_app_layer_join_on(PlazaTemplate.display_category),
            )
            .where(*base_where)
            .order_by(PlazaTemplate.display_order.asc(), PlazaTemplate.created_at.desc())
        )
        result = await self.db.execute(list_q)
        paired = [(r[0], r[1]) for r in result.all()]
        # 统一补充「是否已收藏」与展示字段映射。
        return await self._with_collect_meta(principal.org_id, paired, principal.user_id)

    async def get_template(self, template_id: int, org_id: int) -> TemplateDetailResponse:
        result = await self.db.execute(
            select(PlazaTemplate, SysDict.name)
            .outerjoin(
                SysDict,
                ai_app_layer_join_on(PlazaTemplate.display_category),
            )
            .where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
            )
        )
        row = result.one_or_none()
        if not row:
            raise NotFoundException("模板不存在")
        template, dname = row[0], row[1]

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
        perms = perm_result.scalars().all()
        user_grantee_ids = [
            int(p.grantee_id) for p in perms
            if p.grantee_type == 'user' and str(p.grantee_id).strip().isdigit()
        ]
        user_map: dict[str, tuple[str, str | None]] = {}
        if user_grantee_ids:
            user_rows = await self.db.execute(
                select(User.id, User.name, User.user_code).where(User.id.in_(user_grantee_ids))
            )
            for uid, uname, ucode in user_rows.all():
                user_map[str(uid)] = (uname, ucode)
        permissions_list = []
        for p in perms:
            item: dict = {"id": p.id, "grantee_type": p.grantee_type, "grantee_id": p.grantee_id}
            if p.grantee_type == 'user' and p.grantee_id in user_map:
                name, code = user_map[p.grantee_id]
                item["grantee_name"] = name
                item["grantee_user_code"] = code
            permissions_list.append(item)

        base = TemplateResponse.model_validate(template).model_dump()
        stats = await self._enter_log_stats(org_id, [template_id])
        total, users = stats.get(int(template_id), (0, 0))
        base["enter_click_count"] = total
        base["users_count"] = users
        base["display_category_name"] = dict_display_name(dname)

        return TemplateDetailResponse(
            **base,
            config_snapshot=config_snapshot,
            skill_bindings=skill_bindings_list,
            mcp_bindings=mcp_bindings_list,
            permissions=permissions_list,
        )

    async def get_plaza_template_detail(
        self,
        principal: Principal,
        template_id: int,
    ) -> TemplateDetailResponse:
        """广场模板详情：须通过 permission（与列表一致）。"""
        hit = await self.db.scalar(
            select(PlazaTemplate.id).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == principal.org_id,
                self._plaza_permission_exists_union(principal, PlazaTemplate.id),
            )
        )
        if hit is None:
            raise NotFoundException("模板不存在")
        return await self.get_template(template_id, principal.org_id)

    async def update_template(
        self,
        template_id: int,
        org_id: int,
        data: TemplateUpdateRequest,
    ) -> TemplateResponse:
        result = await self.db.execute(
            select(PlazaTemplate).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
            )
        )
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

        if data.department_ids is not None or data.user_ids is not None:
            await self.db.execute(
                sql_delete(Permission).where(
                    Permission.asset_type == "template",
                    Permission.asset_id == template_id,
                )
            )
            seen: set[str] = set()
            for raw in (data.department_ids or []):
                did = str(raw or "").strip()
                if not did or did in seen:
                    continue
                seen.add(did)
                self.db.add(
                    Permission(
                        org_id=org_id,
                        asset_type="template",
                        asset_id=template_id,
                        grantee_type="department",
                        grantee_id=did,
                        created_at=datetime.utcnow(),
                    )
                )
            seen_users: set[str] = set()
            for raw in (data.user_ids or []):
                uid = str(raw or "").strip()
                if not uid or uid in seen_users:
                    continue
                seen_users.add(uid)
                self.db.add(
                    Permission(
                        org_id=org_id,
                        asset_type="template",
                        asset_id=template_id,
                        grantee_type="user",
                        grantee_id=uid,
                        created_at=datetime.utcnow(),
                    )
                )

        template.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(template)
        return await self._load_template_response(template_id)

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

    async def record_plaza_enter_click(
        self,
        principal: Principal,
        template_id: int,
    ) -> tuple[int, int]:
        """广场进入打点：须通过 permission。"""
        result = await self.db.execute(
            select(PlazaTemplate.id).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == principal.org_id,
                PlazaTemplate.status == "published",
                self._plaza_permission_exists_union(principal, PlazaTemplate.id),
            )
        )
        if result.scalar_one_or_none() is None:
            raise NotFoundException("模板不存在或已下线")

        row = PlazaTemplateLog(
            org_id=principal.org_id,
            template_id=template_id,
            user_id=principal.user_id,
            created_at=datetime.utcnow(),
        )
        self.db.add(row)
        await self.db.commit()

        stats = await self._enter_log_stats(principal.org_id, [template_id])
        return stats.get(int(template_id), (0, 0))
