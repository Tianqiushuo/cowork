from pydantic import BaseModel, Field
from typing import Optional, Union
from datetime import datetime


# Schedule config types
class OnceScheduleConfig(BaseModel):
    datetime: str


class DailyScheduleConfig(BaseModel):
    time: str
    weekdays: list[int]


class IntervalScheduleConfig(BaseModel):
    interval_hours: int
    weekdays: list[int]


class WeeklyScheduleConfig(BaseModel):
    weekday: int   # 1=周一 ... 7=周日
    time: str      # "HH:mm"


class MonthlyScheduleConfig(BaseModel):
    day_option: str  # "first" | "last" | "mid"
    time: str        # "HH:mm"


ScheduleConfig = Union[
    OnceScheduleConfig, DailyScheduleConfig, IntervalScheduleConfig,
    WeeklyScheduleConfig, MonthlyScheduleConfig,
]


# Request schemas
class ScheduledTaskCreate(BaseModel):
    task_name: str = Field(..., max_length=200)
    task_description: str
    target_session_id: int
    schedule_type: str = Field(..., pattern="^(once|daily|interval|weekly|monthly)$")
    schedule_config: dict


class ScheduledTaskUpdate(BaseModel):
    task_name: Optional[str] = Field(None, max_length=200)
    task_description: Optional[str] = None
    target_session_id: Optional[int] = None
    schedule_type: Optional[str] = Field(None, pattern="^(once|daily|interval|weekly|monthly)$")
    schedule_config: Optional[dict] = None


# Response schemas
class ScheduledTaskResponse(BaseModel):
    id: int
    workspace_id: int
    target_session_id: int
    task_name: str
    task_description: str
    schedule_type: str
    schedule_config: dict
    cron_expr: str
    next_run_at: Optional[datetime]
    status: str
    source: str
    last_run_at: Optional[datetime]
    last_run_status: Optional[str]
    run_count: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ScheduledTaskListItem(BaseModel):
    id: int
    task_name: str
    schedule_type: str
    next_run_at: Optional[datetime]
    status: str
    source: str
    last_run_status: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# Internal API schemas
class InternalScheduledTaskCreate(BaseModel):
    task_name: str = Field(..., max_length=200)
    task_description: str
    target_session_id: Optional[int] = None
    copaw_session_id: Optional[str] = None
    schedule_type: str = Field(..., pattern="^(once|daily|interval|weekly|monthly)$")
    schedule_config: dict
    # 创建/更新任务时传入，加密入库；定时触发时解密并写入工作区 .dc_platform_authorization
    platform_authorization: Optional[str] = Field(
        None,
        description="Full Authorization header value, e.g. Bearer <jwt>",
    )


class SessionInfo(BaseModel):
    id: int
    copaw_session_id: Optional[str]
    title: Optional[str]
    session_source_type: str
    status: str

    class Config:
        from_attributes = True
