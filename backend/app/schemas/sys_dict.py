from pydantic import BaseModel


class SysDictItemResponse(BaseModel):
    name: str | None = None
    value: str | None = None
    remark: str | None = None

