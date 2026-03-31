"""HRM 系统部门表 sys_dept（与库表结构一致，单独文件维护）。"""

from sqlalchemy import Column, DateTime, Integer, SmallInteger, String

from app.database import Base


class SysDept(Base):
    __tablename__ = "sys_dept"

    dept_id = Column(String(32), primary_key=True)
    parent_id = Column(String(32), index=True)
    parent_code = Column(String(45))
    parent_name = Column(String(100))
    code = Column(String(45), unique=True)
    name = Column(String(100), index=True)
    order_num = Column(Integer)
    del_flag = Column(SmallInteger)
    status = Column(SmallInteger, nullable=False, default=1)
    remark = Column(String(255))
    created_by = Column(String(32))
    modified_by = Column(String(32))
    created_date = Column(DateTime)
    modified_date = Column(DateTime)
    full_name = Column(String(250), default="")
    dep_abbr = Column(String(100))
    com_id = Column(String(10))
    dep_grade = Column(SmallInteger)
    dep_grade_desc = Column(String(100))
    dep_type = Column(SmallInteger)
    dep_type_desc = Column(String(100))
    dep_cost = Column(SmallInteger)
    dep_cost_desc = Column(String(100))
    director_id = Column(String(16))
    director_code = Column(String(10))
    director_name = Column(String(50))
    higher_director_id = Column(String(16))
    higher_director_code = Column(String(10))
    higher_director_name = Column(String(50))
    emp_num = Column(Integer)
    dep_num = Column(Integer)
    disabled_date = Column(DateTime)
    finance_dep = Column(String(100))
    name_en = Column(String(100))
