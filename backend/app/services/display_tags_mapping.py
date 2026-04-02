"""Resolve display_tags (sys_dict values) to names for templates and reviews."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.sys_dict_service import SysDictService

# 与前端 APP_TAG_DICT_TYPE（如 TemplateEditor）一致
APP_TAG_DICT_TYPE_NAME = "AI智能体应用标签"


def normalize_display_tag_values(raw_tags) -> list[str]:
    if not isinstance(raw_tags, list):
        return []
    values: list[str] = []
    for item in raw_tags:
        if item is None:
            continue
        s = str(item).strip()
        if s:
            values.append(s)
    return values


async def map_display_tags_name_by_id(
    db: AsyncSession,
    rows: list,
) -> dict[int, list[str]]:
    """entity id -> display_tags_name. Each row must have .id and .display_tags."""
    if not rows:
        return {}

    dict_rows = await SysDictService(db).list_by_type_name(
        APP_TAG_DICT_TYPE_NAME
    )
    value_to_name: dict[str, str] = {}
    for row in dict_rows:
        value = str(row.get("value") or "").strip()
        if not value:
            continue
        name = str(row.get("name") or "").strip() or value
        value_to_name[value] = name

    mapped: dict[int, list[str]] = {}
    for obj in rows:
        values = normalize_display_tag_values(
            getattr(obj, "display_tags", None)
        )
        mapped[int(obj.id)] = [value_to_name.get(v, v) for v in values]
    return mapped
