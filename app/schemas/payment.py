from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.models.order import OrderStatus, PaymentChannel


class CreatePaymentRequest(BaseModel):
    merchant_id: str = Field(..., description="商户ID", min_length=1, max_length=32)
    merchant_order_no: str = Field(..., description="商户订单号", min_length=1, max_length=64)
    amount: Decimal = Field(..., description="订单金额", gt=0, max_digits=18, decimal_places=2)
    channel: PaymentChannel = Field(..., description="支付渠道")
    subject: str = Field(..., description="订单标题", min_length=1, max_length=256)
    description: Optional[str] = Field(default=None, description="订单描述", max_length=512)
    currency: str = Field(default="CNY", description="货币类型", max_length=3)
    payer_id: Optional[str] = Field(default=None, description="支付方ID", max_length=64)
    notify_url: Optional[str] = Field(default=None, description="业务系统回调地址", max_length=512)

    @field_validator("amount")
    @classmethod
    def check_amount_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("Amount must be positive")
        return v


class CreatePaymentResponse(BaseModel):
    order_no: str = Field(description="网关订单号")
    merchant_order_no: str = Field(description="商户订单号")
    status: OrderStatus = Field(description="订单状态")
    amount: Decimal = Field(description="订单金额")
    channel: PaymentChannel = Field(description="支付渠道")
    qr_code: Optional[str] = Field(default=None, description="支付二维码图片链接")
    qr_code_content: Optional[str] = Field(default=None, description="支付二维码内容（可直接生成二维码）")
    expired_at: Optional[datetime] = Field(default=None, description="订单过期时间")
    created_at: datetime = Field(description="创建时间")


class OrderResponse(BaseModel):
    order_no: str = Field(description="网关订单号")
    merchant_order_no: str = Field(description="商户订单号")
    merchant_id: str = Field(description="商户ID")
    amount: Decimal = Field(description="订单金额")
    currency: str = Field(description="货币类型")
    channel: PaymentChannel = Field(description="支付渠道")
    channel_order_no: Optional[str] = Field(default=None, description="第三方渠道订单号")
    status: OrderStatus = Field(description="订单状态")
    subject: str = Field(description="订单标题")
    description: Optional[str] = Field(default=None, description="订单描述")
    payer_id: Optional[str] = Field(default=None, description="支付方ID")
    paid_at: Optional[datetime] = Field(default=None, description="支付完成时间")
    expired_at: Optional[datetime] = Field(default=None, description="订单过期时间")
    created_at: datetime = Field(description="创建时间")
    updated_at: datetime = Field(description="更新时间")

    class Config:
        from_attributes = True


class PaymentResultResponse(BaseModel):
    order_no: str = Field(description="网关订单号")
    merchant_order_no: str = Field(description="商户订单号")
    status: OrderStatus = Field(description="订单状态")
    amount: Decimal = Field(description="订单金额")
    channel: PaymentChannel = Field(description="支付渠道")
    channel_order_no: Optional[str] = Field(default=None, description="第三方渠道订单号")
    transaction_id: Optional[str] = Field(default=None, description="渠道交易ID")
    paid_at: Optional[datetime] = Field(default=None, description="支付完成时间")
    payer_id: Optional[str] = Field(default=None, description="支付方ID")
