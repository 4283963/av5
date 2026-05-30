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


class OrderStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    CLOSED = "closed"
    REFUNDED = "refunded"


class PaymentChannel(str, Enum):
    ALIPAY = "alipay"
    WECHAT = "wechat"


class Order(Base):
    __tablename__ = "orders"

    id: int = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    order_no: str = Column(String(64), unique=True, nullable=False, index=True, comment="订单号")
    merchant_order_no: str = Column(String(64), nullable=False, index=True, comment="商户订单号")
    merchant_id: str = Column(String(32), nullable=False, index=True, comment="商户ID")

    amount: Decimal = Column(DECIMAL(18, 2), nullable=False, comment="订单金额")
    currency: str = Column(String(3), nullable=False, default="CNY", comment="货币类型")

    channel: PaymentChannel = Column(String(16), nullable=False, index=True, comment="支付渠道")
    channel_order_no: Optional[str] = Column(String(64), unique=True, comment="第三方渠道订单号")

    status: OrderStatus = Column(
        String(16),
        nullable=False,
        default=OrderStatus.PENDING,
        index=True,
        comment="订单状态",
    )

    subject: str = Column(String(256), nullable=False, comment="订单标题")
    description: Optional[str] = Column(String(512), comment="订单描述")

    payer_id: Optional[str] = Column(String(64), index=True, comment="支付方ID")

    paid_at: Optional[datetime] = Column(DateTime, comment="支付完成时间")
    expired_at: Optional[datetime] = Column(DateTime, index=True, comment="订单过期时间")

    qr_code: Optional[str] = Column(String(512), comment="支付二维码链接")
    qr_code_content: Optional[str] = Column(String(1024), comment="支付二维码内容")

    version: int = Column(
        Integer,
        nullable=False,
        default=1,
        comment="乐观锁版本号",
    )

    created_at: datetime = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        index=True,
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
        UniqueConstraint("merchant_id", "merchant_order_no", name="uk_merchant_order"),
        Index("idx_status_created", "status", "created_at"),
        Index("idx_channel_status", "channel", "status"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "支付订单表"},
    )

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, order_no='{self.order_no}', status='{self.status}')>"
