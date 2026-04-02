"""应用标签（display_tags）与数据字典「AI智能体应用标签」的 value→name 映射。"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.sys_dict_service import SysDictService

APP_TAG_DICT_TYPE_NAME = "AI智能体应用标签"


def normalize_display_tag_values(raw_tags: Any) -> list[str]:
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


async def load_app_tag_value_to_name(db: AsyncSession) -> dict[str, str]:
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
    return value_to_name


def values_to_display_names(
    values: list[str], value_to_name: dict[str, str]
) -> list[str]:
    return [value_to_name.get(v, v) for v in values]


async def map_display_tags_name_by_id(
    db: AsyncSession, entities: list[Any]
) -> dict[int, list[str]]:
    """对每条记录的 display_tags 做字典反查，返回 id -> 展示名列表。"""
    if not entities:
        return {}
    value_to_name = await load_app_tag_value_to_name(db)
    mapped: dict[int, list[str]] = {}
    for ent in entities:
        vals = normalize_display_tag_values(getattr(ent, "display_tags", None))
        mapped[int(getattr(ent, "id"))] = values_to_display_names(
            vals, value_to_name
        )
    return mapped
