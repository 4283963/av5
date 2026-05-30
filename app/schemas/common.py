from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, Field, field_validator

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = Field(default=0, description="响应码，0表示成功")
    message: str = Field(default="success", description="响应消息")
    data: Optional[T] = Field(default=None, description="响应数据")
    timestamp: datetime = Field(default_factory=datetime.now, description="响应时间戳")
    request_id: Optional[str] = Field(default=None, description="请求ID")


class PaginationRequest(BaseModel):
    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数")


class PaginationResponse(BaseModel, Generic[T]):
    items: list[T] = Field(description="数据列表")
    total: int = Field(description="总条数")
    page: int = Field(description="当前页码")
    page_size: int = Field(description="每页条数")
    total_pages: int = Field(description="总页数")

    @field_validator("total_pages", mode="before")
    @classmethod
    def calculate_total_pages(cls, v: int, info: Any) -> int:
        if isinstance(v, int):
            return v
        values = info.data
        total = values.get("total", 0)
        page_size = values.get("page_size", 20)
        return (total + page_size - 1) // page_size if page_size > 0 else 0
