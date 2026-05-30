from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class CallbackResponse(BaseModel):
    success: bool = Field(default=True, description="是否处理成功")
    message: str = Field(default="success", description="响应消息")
    code: Optional[str] = Field(default=None, description="响应码")

    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "message": "success",
                "code": None,
            }
        }


class AlipayCallbackRequest(BaseModel):
    pass


class WeChatCallbackRequest(BaseModel):
    pass


class CallbackData(BaseModel):
    order_no: Optional[str] = Field(default=None, description="网关订单号")
    channel_order_no: str = Field(description="渠道订单号")
    transaction_id: Optional[str] = Field(default=None, description="渠道交易ID")
    amount: float = Field(description="支付金额")
    payer_id: Optional[str] = Field(default=None, description="支付方ID")
    paid_at: Optional[str] = Field(default=None, description="支付完成时间")
    status: str = Field(description="支付状态")
    raw_data: dict[str, Any] = Field(default_factory=dict, description="原始回调数据")
