from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse


class AppException(Exception):
    def __init__(self, code: int, message: str, data=None):
        self.code = code
        self.message = message
        self.data = data
        super().__init__(message)


class UnauthorizedException(AppException):
    def __init__(self, message: str = "未认证"):
        super().__init__(40100, message)


class ForbiddenException(AppException):
    def __init__(self, message: str = "无权限", code: int = 40300):
        super().__init__(code, message)


class NotFoundException(AppException):
    def __init__(self, message: str = "资源不存在"):
        super().__init__(40400, message)


class BadRequestException(AppException):
    def __init__(self, message: str = "请求参数错误"):
        super().__init__(40000, message)


class ConflictException(AppException):
    def __init__(self, code: int = 40900, message: str = "资源冲突"):
        super().__init__(code, message)


class CoPawSyncException(AppException):
    def __init__(self, message: str = "CoPaw 通信失败"):
        super().__init__(50200, message)


async def app_exception_handler(request: Request, exc: AppException):
    return JSONResponse(
        status_code=exc.code // 100,
        content={"code": exc.code, "message": exc.message, "data": exc.data},
    )
