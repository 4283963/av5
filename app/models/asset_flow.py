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
    UniqueConstraint,
    func,
)

from app.database import Base


class AssetFlowType(str, Enum):
    PAYMENT = "payment"
    REFUND = "refund"
    TRANSFER = "transfer"
    FEE = "fee"


class AssetFlowDirection(str, Enum):
    IN = "in"
    OUT = "out"


class AssetFlow(Base):
    __tablename__ = "asset_flows"

    id: int = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")

    flow_no: str = Column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="流水号",
    )

    order_no: str = Column(String(64), nullable=False, index=True, comment="关联订单号")
    merchant_id: str = Column(String(32), nullable=False, index=True, comment="商户ID")

    flow_type: AssetFlowType = Column(
        String(16),
        nullable=False,
        index=True,
        comment="流水类型",
    )
    direction: AssetFlowDirection = Column(
        String(8),
        nullable=False,
        index=True,
        comment="资金方向",
    )

    amount: Decimal = Column(DECIMAL(18, 2), nullable=False, comment="变动金额")
    currency: str = Column(String(3), nullable=False, default="CNY", comment="货币类型")

    balance_before: Decimal = Column(DECIMAL(18, 2), nullable=False, comment="变动前余额")
    balance_after: Decimal = Column(DECIMAL(18, 2), nullable=False, comment="变动后余额")

    channel: Optional[str] = Column(String(16), index=True, comment="支付渠道")
    channel_order_no: Optional[str] = Column(String(64), index=True, comment="渠道订单号")

    transaction_id: Optional[str] = Column(String(64), index=True, comment="渠道交易ID")

    remark: Optional[str] = Column(String(256), comment="备注")

    created_at: datetime = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        index=True,
        comment="创建时间",
    )

    __table_args__ = (
        UniqueConstraint("order_no", "flow_type", name="uk_order_flow_type"),
        Index("idx_merchant_created", "merchant_id", "created_at"),
        Index("idx_flow_type_created", "flow_type", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "资产流水表"},
    )

    def __repr__(self) -> str:
        return f"<AssetFlow(id={self.id}, flow_no='{self.flow_no}', amount={self.amount})>"
