from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional, Union

from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.channels.base import PaymentChannelFactory
from app.exceptions import (
    AssetFlowError,
    ChannelSignatureError,
    OptimisticLockError,
    OrderNotFoundError,
    OrderStatusError,
)
from app.models.asset_flow import AssetFlowType
from app.models.order import Order, OrderStatus
from app.models.order import PaymentChannel as PaymentChannelEnum
from app.models.payment_log import PaymentLogType
from app.schemas.callback import CallbackData
from app.services.asset_service import AssetService
from app.services.log_service import LogService


class CallbackService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.log_service = LogService(db)
        self.asset_service = AssetService(db)

    async def handle_callback(
        self,
        channel_type: PaymentChannelEnum,
        callback_data: Union[dict[str, Any], str],
    ) -> tuple[bool, str]:
        channel = PaymentChannelFactory.get_channel(channel_type)

        try:
            await channel.verify_callback(callback_data)
            logger.info(f"[{channel_type}] Callback signature verified successfully")
        except ChannelSignatureError as e:
            logger.error(f"[{channel_type}] Callback signature verification failed: {str(e)}")
            return False, channel.get_fail_response("Signature verification failed")

        parsed_data = channel.parse_callback_data(callback_data)

        try:
            await self._process_callback(channel_type, parsed_data)
            return True, channel.get_success_response()
        except Exception as e:
            logger.error(f"[{channel_type}] Callback processing failed: {str(e)}")
            return False, channel.get_fail_response(str(e))

    async def _process_callback(self, channel_type: str, data: CallbackData) -> None:
        order_no = data.order_no or await self._find_order_no_by_channel_order(data.channel_order_no)

        if not order_no:
            logger.error(f"[{channel_type}] Order not found for channel order: {data.channel_order_no}")
            raise OrderNotFoundError(f"channel_order_no:{data.channel_order_no}")

        await self.log_service.create_log(
            order_no=order_no,
            log_type=PaymentLogType.CALLBACK_RECEIVED,
            channel=channel_type,
            raw_request=data.raw_data,
        )

        async with self.db.begin_nested():
            await self._update_order_with_optimistic_lock(
                order_no=order_no,
                data=data,
                channel_type=channel_type,
            )

            await self.log_service.create_log(
                order_no=order_no,
                log_type=PaymentLogType.CALLBACK_VERIFIED,
                channel=channel_type,
                extra_data=data.model_dump(),
            )

            if data.status == "success":
                order = await self._get_order_for_update(order_no)
                await self._handle_success_payment(order, data)

            await self.log_service.create_log(
                order_no=order_no,
                log_type=PaymentLogType.ORDER_UPDATED,
                channel=channel_type,
                extra_data={"new_status": data.status},
            )

        logger.info(f"[{channel_type}] Callback processed successfully for order: {order_no}")

    async def _update_order_with_optimistic_lock(
        self,
        order_no: str,
        data: CallbackData,
        channel_type: str,
        max_retries: int = 3,
    ) -> None:
        for attempt in range(max_retries):
            try:
                order = await self._get_order_for_update(order_no)

                if order.status in (OrderStatus.PAID, OrderStatus.REFUNDED, OrderStatus.CLOSED):
                    logger.warning(
                        f"Order {order_no} already in final status: {order.status}, skipping update"
                    )
                    return

                if order.status != OrderStatus.PENDING and data.status == "success":
                    raise OrderStatusError(
                        order_no=order_no,
                        current_status=order.status,
                        expected_status=OrderStatus.PENDING,
                    )

                new_status = OrderStatus.PAID if data.status == "success" else OrderStatus.FAILED
                paid_at = datetime.fromisoformat(data.paid_at) if data.paid_at else datetime.now()
                amount = Decimal(str(data.amount))

                if abs(amount - order.amount) > Decimal("0.01"):
                    logger.warning(
                        f"Amount mismatch for order {order_no}: "
                        f"expected {order.amount}, got {amount}"
                    )

                stmt = (
                    update(Order)
                    .where(
                        Order.id == order.id,  # type: ignore[arg-type]
                        Order.version == order.version,  # type: ignore[arg-type]
                    )
                    .values(
                        status=new_status,
                        channel_order_no=data.channel_order_no or order.channel_order_no,
                        payer_id=data.payer_id or order.payer_id,
                        paid_at=paid_at if data.status == "success" else order.paid_at,
                        version=order.version + 1,
                    )
                    .execution_options(synchronize_session=False)
                )

                result = await self.db.execute(stmt)

                if result.rowcount == 0:
                    raise OptimisticLockError(
                        order_no,
                        details={"attempt": attempt + 1, "current_version": order.version},
                    )

                logger.info(
                    f"Order {order_no} updated with optimistic lock, "
                    f"version {order.version} -> {order.version + 1}"
                )
                return

            except OptimisticLockError as e:
                if attempt < max_retries - 1:
                    logger.warning(
                        f"Optimistic lock conflict for order {order_no}, "
                        f"retrying (attempt {attempt + 1}/{max_retries}): {str(e)}"
                    )
                    await self.db.rollback()
                    continue
                logger.error(f"Optimistic lock failed after {max_retries} attempts for order {order_no}")
                raise
            except StaleDataError as e:
                await self.db.rollback()
                current_order = await self._get_order_for_update(order_no)
                if current_order.status in (OrderStatus.PAID, OrderStatus.REFUNDED, OrderStatus.CLOSED):
                    logger.warning(
                        f"StaleDataError for order {order_no}, but order already in final status: "
                        f"{current_order.status}, treating as duplicate callback success"
                    )
                    return
                if attempt < max_retries - 1:
                    logger.warning(
                        f"StaleDataError for order {order_no}, "
                        f"retrying (attempt {attempt + 1}/{max_retries}): {str(e)}"
                    )
                    continue
                logger.error(f"StaleDataError failed after {max_retries} attempts for order {order_no}")
                raise OptimisticLockError(order_no, details={"error": "StaleDataError", "attempts": max_retries}) from e

    async def _get_order_for_update(self, order_no: str) -> Order:
        stmt = (
            select(Order)
            .where(Order.order_no == order_no)  # type: ignore[arg-type]
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        order = result.scalar_one_or_none()

        if not order:
            raise OrderNotFoundError(order_no)

        return order

    async def _find_order_no_by_channel_order(self, channel_order_no: str) -> Optional[str]:
        stmt = select(Order).where(Order.channel_order_no == channel_order_no)  # type: ignore[arg-type]
        result = await self.db.execute(stmt)
        order = result.scalar_one_or_none()
        return order.order_no if order else None

    async def _handle_success_payment(self, order: Order, data: CallbackData) -> None:
        if await self.asset_service.check_flow_exists(order.order_no, AssetFlowType.PAYMENT):
            logger.warning(
                f"Asset flow already exists for order {order.order_no}, skipping creation"
            )
            return

        try:
            flow = await self.asset_service.create_payment_flow(
                order=order,
                transaction_id=data.transaction_id,
            )
            logger.info(
                f"Asset flow created for order {order.order_no}: "
                f"{flow.flow_no}, amount {flow.amount}"
            )

            await self.log_service.create_log(
                order_no=order.order_no,
                log_type=PaymentLogType.ASSET_FLOW_CREATED,
                channel=order.channel,
                extra_data={
                    "flow_no": flow.flow_no,
                    "amount": str(flow.amount),
                    "balance_before": str(flow.balance_before),
                    "balance_after": str(flow.balance_after),
                },
            )

        except AssetFlowError as e:
            logger.error(f"Failed to create asset flow for order {order.order_no}: {str(e)}")
            raise
