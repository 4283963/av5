from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payment_log import PaymentLog, PaymentLogType
from app.utils import generate_request_id


class LogService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_log(
        self,
        order_no: str,
        log_type: PaymentLogType,
        channel: Optional[str] = None,
        raw_request: Optional[Any] = None,
        raw_response: Optional[Any] = None,
        extra_data: Optional[dict[str, Any]] = None,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
        status: int = 1,
        request_id: Optional[str] = None,
    ) -> PaymentLog:
        log = PaymentLog(
            order_no=order_no,
            log_type=log_type,
            channel=channel,
            request_id=request_id or generate_request_id(),
            raw_request=self._serialize(raw_request),
            raw_response=self._serialize(raw_response),
            extra_data=extra_data,
            error_code=error_code,
            error_message=error_message,
            status=status,
        )
        self.db.add(log)
        await self.db.flush()
        return log

    @staticmethod
    def _serialize(data: Any) -> Optional[str]:
        if data is None:
            return None
        if isinstance(data, str):
            return data
        try:
            return json.dumps(data, ensure_ascii=False)
        except (TypeError, ValueError):
            return str(data)
