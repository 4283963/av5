from __future__ import annotations

from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels.base import PaymentChannelFactory
from app.config import get_settings
from app.exceptions import OrderAlreadyExistsError, OrderNotFoundError
from app.models.order import Order, OrderStatus
from app.models.payment_log import PaymentLogType
from app.schemas.payment import CreatePaymentRequest, CreatePaymentResponse
from app.services.asset_service import AssetService
from app.services.log_service import LogService
from app.utils import generate_order_no


class PaymentService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.settings = get_settings()
        self.log_service = LogService(db)
        self.asset_service = AssetService(db)

    async def create_payment(self, request: CreatePaymentRequest) -> CreatePaymentResponse:
        logger.info(f"Creating payment for merchant {request.merchant_id}, order {request.merchant_order_no}")

        await self._check_duplicate_order(request.merchant_id, request.merchant_order_no)

        order = await self._create_pending_order(request)

        await self.log_service.create_log(
            order_no=order.order_no,
            log_type=PaymentLogType.CREATE_ORDER,
            channel=order.channel,
            raw_request=request.model_dump(),
        )

        try:
            channel = PaymentChannelFactory.get_channel(order.channel)

            await self.log_service.create_log(
                order_no=order.order_no,
                log_type=PaymentLogType.CHANNEL_REQUEST,
                channel=order.channel,
            )

            result = await channel.create_payment(order)

            await self.log_service.create_log(
                order_no=order.order_no,
                log_type=PaymentLogType.CHANNEL_RESPONSE,
                channel=order.channel,
                raw_response=result.raw_response,
                status=1 if result.success else 0,
                error_code=result.error_code,
                error_message=result.error_message,
            )

            if result.success:
                order.channel_order_no = result.channel_order_no
                order.qr_code = result.qr_code
                order.qr_code_content = result.qr_code_content
                await self.db.flush()
            else:
                logger.error(
                    f"Channel create payment failed for order {order.order_no}: "
                    f"{result.error_code} - {result.error_message}"
                )

            return CreatePaymentResponse(
                order_no=order.order_no,
                merchant_order_no=order.merchant_order_no,
                status=order.status,
                amount=order.amount,
                channel=order.channel,
                qr_code=order.qr_code,
                qr_code_content=order.qr_code_content,
                expired_at=order.expired_at,
                created_at=order.created_at,
            )

        except Exception as e:
            logger.error(f"Create payment failed for order {order.order_no}: {str(e)}")
            await self.log_service.create_log(
                order_no=order.order_no,
                log_type=PaymentLogType.ERROR,
                channel=order.channel,
                error_message=str(e),
                status=0,
            )
            raise

    async def _check_duplicate_order(self, merchant_id: str, merchant_order_no: str) -> None:
        stmt = select(Order).where(
            Order.merchant_id == merchant_id,  # type: ignore[arg-type]
            Order.merchant_order_no == merchant_order_no,  # type: ignore[arg-type]
        )
        result = await self.db.execute(stmt)
        existing_order = result.scalar_one_or_none()

        if existing_order:
            raise OrderAlreadyExistsError(
                merchant_order_no,
                details={"order_no": existing_order.order_no, "status": existing_order.status},
            )

    async def _create_pending_order(self, request: CreatePaymentRequest) -> Order:
        order_no = generate_order_no("PAY")
        expired_at = datetime.now() + timedelta(minutes=self.settings.app.payment_timeout_minutes)

        order = Order(
            order_no=order_no,
            merchant_order_no=request.merchant_order_no,
            merchant_id=request.merchant_id,
            amount=request.amount,
            currency=request.currency,
            channel=request.channel,
            status=OrderStatus.PENDING,
            subject=request.subject,
            description=request.description,
            payer_id=request.payer_id,
            expired_at=expired_at,
            version=1,
        )

        self.db.add(order)
        await self.db.flush()
        await self.db.refresh(order)

        logger.info(f"Pending order created: {order_no}")
        return order

    async def get_order(self, order_no: str) -> Order:
        stmt = select(Order).where(Order.order_no == order_no)  # type: ignore[arg-type]
        result = await self.db.execute(stmt)
        order = result.scalar_one_or_none()

        if not order:
            raise OrderNotFoundError(order_no)

        return order

    async def get_order_by_merchant(self, merchant_id: str, merchant_order_no: str) -> Order:
        stmt = select(Order).where(
            Order.merchant_id == merchant_id,  # type: ignore[arg-type]
            Order.merchant_order_no == merchant_order_no,  # type: ignore[arg-type]
        )
        result = await self.db.execute(stmt)
        order = result.scalar_one_or_none()

        if not order:
            raise OrderNotFoundError(
                f"{merchant_id}/{merchant_order_no}",
                details={"merchant_id": merchant_id, "merchant_order_no": merchant_order_no},
            )

        return order
