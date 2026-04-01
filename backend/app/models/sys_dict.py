"""sys_dict 表映射（供 LEFT JOIN 解析展示名等只读场景）。"""

from sqlalchemy import BigInteger, Column, Integer, String, and_

from app.database import Base

# 广场 / 审核应用分类（与前端 sys-dict 的 type_name 一致）
AI_APP_LAYER_TYPE_NAME = "AI智能体应用分层"


class SysDict(Base):
    __tablename__ = "sys_dict"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=True)
    value = Column(String(255), nullable=True)
    type_name = Column(String(255), nullable=True)
    status = Column(Integer, nullable=False, default=1)
    del_flag = Column(Integer, nullable=False, default=0)


def dict_display_name(raw: str | None) -> str | None:
    """字典 name 列可能为 NULL 或空字符串，统一成 API 字段。"""
    if raw is None:
        return None
    s = str(raw).strip()
    return s if s else None


def ai_app_layer_join_on(display_category_column):
    """plaza_template / template_review.display_category 左关联应用分层字典的 ON 条件。"""
    return and_(
        SysDict.del_flag == 0,
        SysDict.status == 1,
        SysDict.type_name == AI_APP_LAYER_TYPE_NAME,
        SysDict.value == display_category_column,
    )
