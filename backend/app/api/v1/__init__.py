from fastapi import APIRouter
from app.api.v1 import (
    auth,
    upload,
    internal,
    internal_scheduled_tasks,
    internal_wecom,
)
from app.api.v1.common import (
    sys_dict_controller,
    hrm_sys_user_controller,
    hrm_sys_dept_controller as user_hrm_sys_dept_controller,
)
from app.api.v1.admin import (
    templates,
    hrm_sys_dept_controller,
    models,
    dashboard,
    skills as admin_skills,
    mcps as admin_mcps,
    reviews as admin_reviews,
    sandbox,
    permissions as admin_permissions,
    pool_status,
)
from app.api.v1.user import plaza, workspaces, chat, sessions, workspace_models, workspace_memory, notifications, user_skills, user_mcps, workspace_skills, workspace_mcps, workspace_files, workspace_config, reviews as user_reviews, workspace_channels, workspace_crons

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(upload.router)

# Common routes
common_router = APIRouter(prefix="/common", tags=["common"])
common_router.include_router(sys_dict_controller.router)
common_router.include_router(hrm_sys_user_controller.router)
common_router.include_router(user_hrm_sys_dept_controller.router)
api_router.include_router(common_router)

# Admin routes
admin_router = APIRouter(prefix="/admin", tags=["admin"])
admin_router.include_router(templates.router)
admin_router.include_router(hrm_sys_dept_controller.router)
admin_router.include_router(models.router)
admin_router.include_router(models.model_entries_router)
admin_router.include_router(dashboard.router)
admin_router.include_router(admin_skills.router)
admin_router.include_router(admin_mcps.router)
admin_router.include_router(admin_reviews.router)
admin_router.include_router(sandbox.router)
admin_router.include_router(admin_permissions.router)
admin_router.include_router(pool_status.router)
api_router.include_router(admin_router)

# User routes
user_router = APIRouter(prefix="/user", tags=["user"])
user_router.include_router(plaza.router)
user_router.include_router(workspaces.router)
user_router.include_router(chat.router)
user_router.include_router(sessions.router)
user_router.include_router(workspace_models.router)
user_router.include_router(workspace_memory.router)
user_router.include_router(notifications.router)
user_router.include_router(user_skills.router)
user_router.include_router(user_mcps.router)
user_router.include_router(workspace_skills.router)
user_router.include_router(workspace_mcps.router)
user_router.include_router(workspace_files.router)
user_router.include_router(workspace_config.router)
user_router.include_router(user_reviews.router)
user_router.include_router(workspace_channels.router)
user_router.include_router(workspace_crons.router)
api_router.include_router(user_router)

# Internal routes
api_router.include_router(internal.router)
api_router.include_router(internal_scheduled_tasks.router)
api_router.include_router(internal_wecom.router)
