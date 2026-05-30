from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    func,
)

from app.database import Base


class PaymentLogType(str, Enum):
    CREATE_ORDER = "create_order"
    CHANNEL_REQUEST = "channel_request"
    CHANNEL_RESPONSE = "channel_response"
    CALLBACK_RECEIVED = "callback_received"
    CALLBACK_VERIFIED = "callback_verified"
    ORDER_UPDATED = "order_updated"
    ASSET_FLOW_CREATED = "asset_flow_created"
    ERROR = "error"


class PaymentLog(Base):
    __tablename__ = "payment_logs"

    id: int = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    order_no: str = Column(String(64), nullable=False, index=True, comment="订单号")

    log_type: PaymentLogType = Column(
        String(32),
        nullable=False,
        index=True,
        comment="日志类型",
    )

    channel: Optional[str] = Column(String(16), index=True, comment="支付渠道")

    request_id: Optional[str] = Column(String(64), index=True, comment="请求ID")

    raw_request: Optional[str] = Column(Text, comment="原始请求内容")
    raw_response: Optional[str] = Column(Text, comment="原始响应内容")

    extra_data: Optional[dict] = Column(JSON, comment="扩展数据")

    error_code: Optional[str] = Column(String(32), comment="错误码")
    error_message: Optional[str] = Column(String(512), comment="错误信息")

    status: int = Column(Integer, nullable=False, default=1, comment="状态 1成功 0失败")

    created_at: datetime = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        index=True,
        comment="创建时间",
    )

    __table_args__ = (
        Index("idx_order_log_type", "order_no", "log_type"),
        Index("idx_created_at_type", "created_at", "log_type"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "支付日志表"},
    )

    def __repr__(self) -> str:
        return f"<PaymentLog(id={self.id}, order_no='{self.order_no}', type='{self.log_type}')>"
