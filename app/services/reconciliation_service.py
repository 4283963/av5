from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels.base import BillRecord, PaymentChannelFactory
from app.models.order import Order, OrderStatus
from app.models.order import PaymentChannel as PaymentChannelEnum
from app.models.reconciliation import (
    DiscrepancyStatus,
    DiscrepancyType,
    ReconciliationDiscrepancy,
)
from app.utils import generate_order_no


class ReconciliationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def reconcile(self, bill_date: str, channel_type: PaymentChannelEnum) -> tuple[str, int]:
        batch_no = generate_order_no("REC")

        logger.info(f"Starting reconciliation: batch={batch_no}, date={bill_date}, channel={channel_type}")

        channel = PaymentChannelFactory.get_channel(channel_type)
        bill_records = await channel.download_bill(bill_date)

        logger.info(f"Downloaded {len(bill_records)} bill records from {channel_type}")

        local_orders = await self._get_local_paid_orders(bill_date, channel_type)
        logger.info(f"Found {len(local_orders)} local paid orders for {channel_type} on {bill_date}")

        discrepancy_count = 0

        channel_order_map: dict[str, BillRecord] = {}
        for record in bill_records:
            key = record.order_no or record.channel_order_no
            channel_order_map[key] = record

        local_order_map: dict[str, Order] = {}
        for order in local_orders:
            keys = [order.order_no]
            if order.channel_order_no:
                keys.append(order.channel_order_no)
            for k in keys:
                local_order_map[k] = order

        matched_keys: set[str] = set()

        for order in local_orders:
            lookup_keys = [order.order_no]
            if order.channel_order_no:
                lookup_keys.append(order.channel_order_no)

            bill_record: Optional[BillRecord] = None
            for k in lookup_keys:
                if k in channel_order_map:
                    bill_record = channel_order_map[k]
                    matched_keys.add(k)
                    break

            if bill_record is None:
                discrepancy_count += await self._create_discrepancy(
                    batch_no=batch_no,
                    bill_date=bill_date,
                    channel=channel_type,
                    discrepancy_type=DiscrepancyType.CHANNEL_MISSING,
                    order=order,
                    remark="Local order has no matching channel bill record",
                )
                continue

            if abs(Decimal(str(bill_record.amount)) - order.amount) > Decimal("0.01"):
                discrepancy_count += await self._create_discrepancy(
                    batch_no=batch_no,
                    bill_date=bill_date,
                    channel=channel_type,
                    discrepancy_type=DiscrepancyType.AMOUNT_MISMATCH,
                    order=order,
                    bill_record=bill_record,
                    remark=f"Amount mismatch: local={order.amount}, channel={bill_record.amount}",
                )

        for key, bill_record in channel_order_map.items():
            if key in matched_keys:
                continue

            local_order = local_order_map.get(key)
            if local_order is None:
                discrepancy_count += await self._create_discrepancy(
                    batch_no=batch_no,
                    bill_date=bill_date,
                    channel=channel_type,
                    discrepancy_type=DiscrepancyType.LOCAL_MISSING,
                    bill_record=bill_record,
                    remark="Channel bill record has no matching local order",
                )

        logger.info(
            f"Reconciliation completed: batch={batch_no}, "
            f"discrepancies={discrepancy_count}"
        )

        return batch_no, discrepancy_count

    async def _get_local_paid_orders(
        self, bill_date: str, channel_type: PaymentChannelEnum
    ) -> list[Order]:
        start_time = datetime.strptime(bill_date, "%Y-%m-%d")
        from datetime import timedelta
        end_time = start_time + timedelta(days=1)

        stmt = (
            select(Order)
            .where(
                Order.channel == channel_type,  # type: ignore[arg-type]
                Order.status == OrderStatus.PAID,  # type: ignore[arg-type]
                Order.paid_at >= start_time,  # type: ignore[arg-type, operator]
                Order.paid_at < end_time,  # type: ignore[arg-type, operator]
            )
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def _create_discrepancy(
        self,
        batch_no: str,
        bill_date: str,
        channel: PaymentChannelEnum,
        discrepancy_type: DiscrepancyType,
        order: Optional[Order] = None,
        bill_record: Optional[BillRecord] = None,
        remark: Optional[str] = None,
    ) -> int:
        discrepancy = ReconciliationDiscrepancy(
            batch_no=batch_no,
            bill_date=bill_date,
            channel=channel,
            discrepancy_type=discrepancy_type,
            status=DiscrepancyStatus.PENDING,
            order_no=order.order_no if order else None,
            merchant_id=order.merchant_id if order else None,
            channel_order_no=(
                order.channel_order_no if order
                else bill_record.channel_order_no if bill_record
                else None
            ),
            local_amount=order.amount if order else None,
            channel_amount=Decimal(str(bill_record.amount)) if bill_record else None,
            local_status=order.status if order else None,
            channel_status=bill_record.status if bill_record else None,
            local_paid_at=order.paid_at if order else None,
            channel_paid_at=(
                datetime.fromisoformat(bill_record.paid_at)
                if bill_record and bill_record.paid_at
                else None
            ),
            remark=remark,
        )
        self.db.add(discrepancy)
        await self.db.flush()

        logger.info(
            f"Discrepancy created: batch={batch_no}, type={discrepancy_type}, "
            f"order_no={discrepancy.order_no}, channel_order_no={discrepancy.channel_order_no}"
        )
        return 1

    async def query_discrepancies(
        self,
        bill_date: Optional[str] = None,
        channel: Optional[str] = None,
        discrepancy_type: Optional[str] = None,
        status: Optional[str] = None,
        batch_no: Optional[str] = None,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[ReconciliationDiscrepancy], int]:
        conditions = []
        if bill_date:
            conditions.append(ReconciliationDiscrepancy.bill_date == bill_date)  # type: ignore[arg-type]
        if channel:
            conditions.append(ReconciliationDiscrepancy.channel == channel)  # type: ignore[arg-type]
        if discrepancy_type:
            conditions.append(ReconciliationDiscrepancy.discrepancy_type == discrepancy_type)  # type: ignore[arg-type]
        if status:
            conditions.append(ReconciliationDiscrepancy.status == status)  # type: ignore[arg-type]
        if batch_no:
            conditions.append(ReconciliationDiscrepancy.batch_no == batch_no)  # type: ignore[arg-type]

        from sqlalchemy import and_, func as sa_func

        count_stmt = select(sa_func.count()).select_from(ReconciliationDiscrepancy).where(and_(*conditions))  # type: ignore[arg-type]
        count_result = await self.db.execute(count_stmt)
        total = count_result.scalar() or 0

        stmt = (
            select(ReconciliationDiscrepancy)
            .where(and_(*conditions))  # type: ignore[arg-type]
            .order_by(ReconciliationDiscrepancy.created_at.desc())  # type: ignore[attr-defined]
            .offset(offset)
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        items = list(result.scalars().all())

        return items, total

    async def resolve_discrepancy(
        self,
        discrepancy_id: int,
        resolved_by: str,
        status: DiscrepancyStatus = DiscrepancyStatus.RESOLVED,
        remark: Optional[str] = None,
    ) -> ReconciliationDiscrepancy:
        stmt = select(ReconciliationDiscrepancy).where(
            ReconciliationDiscrepancy.id == discrepancy_id  # type: ignore[arg-type]
        )
        result = await self.db.execute(stmt)
        discrepancy = result.scalar_one_or_none()

        if not discrepancy:
            from app.exceptions import OrderNotFoundError
            raise OrderNotFoundError(f"discrepancy_id:{discrepancy_id}")

        discrepancy.status = status  # type: ignore[assignment]
        discrepancy.resolved_by = resolved_by
        discrepancy.resolved_at = datetime.now()
        if remark:
            discrepancy.remark = remark

        await self.db.flush()

        logger.info(
            f"Discrepancy {discrepancy_id} resolved by {resolved_by}, "
            f"status={status}"
        )
        return discrepancy
