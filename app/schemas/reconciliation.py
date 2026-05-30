from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from app.models.order import PaymentChannel
from app.models.reconciliation import DiscrepancyStatus, DiscrepancyType


class ReconciliationRequest(BaseModel):
    bill_date: str = Field(..., description="账单日期 YYYY-MM-DD", pattern=r"^\d{4}-\d{2}-\d{2}$")
    channel: PaymentChannel = Field(..., description="支付渠道")


class ReconciliationResponse(BaseModel):
    batch_no: str = Field(description="对账批次号")
    bill_date: str = Field(description="账单日期")
    channel: PaymentChannel = Field(description="支付渠道")
    discrepancy_count: int = Field(description="差异数量")


class DiscrepancyQueryRequest(BaseModel):
    bill_date: Optional[str] = Field(default=None, description="账单日期")
    channel: Optional[str] = Field(default=None, description="支付渠道")
    discrepancy_type: Optional[str] = Field(default=None, description="差异类型")
    status: Optional[str] = Field(default=None, description="处理状态")
    batch_no: Optional[str] = Field(default=None, description="批次号")
    offset: int = Field(default=0, ge=0, description="偏移量")
    limit: int = Field(default=20, ge=1, le=100, description="每页数量")


class DiscrepancyResponse(BaseModel):
    id: int = Field(description="主键ID")
    batch_no: str = Field(description="批次号")
    bill_date: str = Field(description="账单日期")
    channel: str = Field(description="支付渠道")
    discrepancy_type: DiscrepancyType = Field(description="差异类型")
    status: DiscrepancyStatus = Field(description="处理状态")
    order_no: Optional[str] = Field(default=None, description="网关订单号")
    merchant_id: Optional[str] = Field(default=None, description="商户ID")
    channel_order_no: Optional[str] = Field(default=None, description="渠道订单号")
    local_amount: Optional[Decimal] = Field(default=None, description="本地金额")
    channel_amount: Optional[Decimal] = Field(default=None, description="渠道金额")
    local_status: Optional[str] = Field(default=None, description="本地状态")
    channel_status: Optional[str] = Field(default=None, description="渠道状态")
    local_paid_at: Optional[datetime] = Field(default=None, description="本地支付时间")
    channel_paid_at: Optional[datetime] = Field(default=None, description="渠道支付时间")
    remark: Optional[str] = Field(default=None, description="备注")
    resolved_at: Optional[datetime] = Field(default=None, description="处理时间")
    resolved_by: Optional[str] = Field(default=None, description="处理人")
    created_at: datetime = Field(description="创建时间")

    class Config:
        from_attributes = True


class DiscrepancyListResponse(BaseModel):
    items: list[DiscrepancyResponse] = Field(description="差异列表")
    total: int = Field(description="总数")
    offset: int = Field(description="偏移量")
    limit: int = Field(description="每页数量")


class ResolveDiscrepancyRequest(BaseModel):
    status: DiscrepancyStatus = Field(default=DiscrepancyStatus.RESOLVED, description="处理状态")
    remark: Optional[str] = Field(default=None, description="备注")
    resolved_by: str = Field(..., description="处理人", min_length=1)
