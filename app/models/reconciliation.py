from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import (
    DECIMAL,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    func,
)

from app.database import Base


class DiscrepancyType(str, Enum):
    AMOUNT_MISMATCH = "amount_mismatch"
    LOCAL_MISSING = "local_missing"
    CHANNEL_MISSING = "channel_missing"
    STATUS_MISMATCH = "status_mismatch"


class DiscrepancyStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    RESOLVED = "resolved"
    IGNORED = "ignored"


class ReconciliationDiscrepancy(Base):
    __tablename__ = "reconciliation_discrepancies"

    id: int = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")

    batch_no: str = Column(String(64), nullable=False, index=True, comment="对账批次号")
    bill_date: str = Column(String(10), nullable=False, index=True, comment="账单日期 YYYY-MM-DD")
    channel: str = Column(String(16), nullable=False, index=True, comment="支付渠道")

    discrepancy_type: DiscrepancyType = Column(
        String(32),
        nullable=False,
        index=True,
        comment="差异类型",
    )
    status: DiscrepancyStatus = Column(
        String(16),
        nullable=False,
        default=DiscrepancyStatus.PENDING,
        index=True,
        comment="处理状态",
    )

    order_no: Optional[str] = Column(String(64), index=True, comment="网关订单号")
    merchant_id: Optional[str] = Column(String(32), comment="商户ID")
    channel_order_no: Optional[str] = Column(String(64), comment="第三方渠道订单号")

    local_amount: Optional[Decimal] = Column(DECIMAL(18, 2), comment="本地订单金额")
    channel_amount: Optional[Decimal] = Column(DECIMAL(18, 2), comment="第三方账单金额")
    local_status: Optional[str] = Column(String(16), comment="本地订单状态")
    channel_status: Optional[str] = Column(String(16), comment="第三方账单状态")

    local_paid_at: Optional[datetime] = Column(DateTime, comment="本地支付时间")
    channel_paid_at: Optional[datetime] = Column(DateTime, comment="第三方支付时间")

    remark: Optional[str] = Column(String(512), comment="备注")

    resolved_at: Optional[datetime] = Column(DateTime, comment="处理时间")
    resolved_by: Optional[str] = Column(String(32), comment="处理人")

    created_at: datetime = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        comment="创建时间",
    )
    updated_at: datetime = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="更新时间",
    )

    __table_args__ = (
        Index("idx_batch_channel", "batch_no", "channel"),
        Index("idx_bill_date_channel", "bill_date", "channel"),
        Index("idx_status_type", "status", "discrepancy_type"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "对账差异表"},
    )

    def __repr__(self) -> str:
        return (
            f"<ReconciliationDiscrepancy(id={self.id}, "
            f"batch='{self.batch_no}', type='{self.discrepancy_type}')>"
        )
