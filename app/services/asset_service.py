from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import AssetFlowError
from app.models.asset_flow import (
    AssetFlow,
    AssetFlowDirection,
    AssetFlowType,
)
from app.models.order import Order
from app.utils import generate_flow_no


class AssetService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_payment_flow(
        self,
        order: Order,
        transaction_id: Optional[str] = None,
        remark: Optional[str] = None,
    ) -> AssetFlow:
        balance_before = await self._get_current_balance(order.merchant_id)
        balance_after = balance_before + order.amount

        flow = AssetFlow(
            flow_no=generate_flow_no("FLW"),
            order_no=order.order_no,
            merchant_id=order.merchant_id,
            flow_type=AssetFlowType.PAYMENT,
            direction=AssetFlowDirection.IN,
            amount=order.amount,
            currency=order.currency,
            balance_before=balance_before,
            balance_after=balance_after,
            channel=order.channel,
            channel_order_no=order.channel_order_no,
            transaction_id=transaction_id,
            remark=remark or f"Payment received for order {order.order_no}",
        )

        self.db.add(flow)
        await self.db.flush()
        return flow

    async def _get_current_balance(self, merchant_id: str) -> Decimal:
        stmt = (
            select(AssetFlow)
            .where(AssetFlow.merchant_id == merchant_id)  # type: ignore[arg-type]
            .order_by(AssetFlow.id.desc())  # type: ignore[attr-defined]
            .limit(1)
        )
        result = await self.db.execute(stmt)
        last_flow = result.scalar_one_or_none()

        if last_flow:
            return last_flow.balance_after
        return Decimal("0")

    async def check_flow_exists(self, order_no: str, flow_type: AssetFlowType) -> bool:
        stmt = select(AssetFlow).where(
            AssetFlow.order_no == order_no,  # type: ignore[arg-type]
            AssetFlow.flow_type == flow_type,  # type: ignore[arg-type]
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def create_flow(
        self,
        order: Order,
        flow_type: AssetFlowType,
        direction: AssetFlowDirection,
        amount: Optional[Decimal] = None,
        transaction_id: Optional[str] = None,
        remark: Optional[str] = None,
    ) -> AssetFlow:
        if await self.check_flow_exists(order.order_no, flow_type):
            raise AssetFlowError(
                f"Asset flow already exists for order {order.order_no}, type {flow_type}",
                details={"order_no": order.order_no, "flow_type": flow_type},
            )

        actual_amount = amount or order.amount
        balance_before = await self._get_current_balance(order.merchant_id)

        if direction == AssetFlowDirection.IN:
            balance_after = balance_before + actual_amount
        else:
            balance_after = balance_before - actual_amount
            if balance_after < 0:
                raise AssetFlowError(
                    "Insufficient balance for asset flow",
                    details={
                        "merchant_id": order.merchant_id,
                        "balance_before": str(balance_before),
                        "amount": str(actual_amount),
                    },
                )

        flow = AssetFlow(
            flow_no=generate_flow_no("FLW"),
            order_no=order.order_no,
            merchant_id=order.merchant_id,
            flow_type=flow_type,
            direction=direction,
            amount=actual_amount,
            currency=order.currency,
            balance_before=balance_before,
            balance_after=balance_after,
            channel=order.channel,
            channel_order_no=order.channel_order_no,
            transaction_id=transaction_id,
            remark=remark,
        )

        self.db.add(flow)
        await self.db.flush()
        return flow
