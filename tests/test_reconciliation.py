from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderStatus, PaymentChannel
from app.models.reconciliation import (
    DiscrepancyStatus,
    DiscrepancyType,
    ReconciliationDiscrepancy,
)
from app.schemas.payment import CreatePaymentRequest
from app.services.payment_service import PaymentService
from app.services.reconciliation_service import ReconciliationService


@pytest.mark.asyncio
async def test_reconciliation_channel_missing(db_session: AsyncSession) -> None:

    from app.channels.alipay import AlipayChannel
    from app.channels.base import BillRecord

    payment_service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT_RECON_001",
        merchant_order_no="RECON_TEST_001",
        amount=Decimal("200.00"),
        channel=PaymentChannel.ALIPAY,
        subject="对账测试商品-渠道缺失",
    )

    result = await payment_service.create_payment(request)

    stmt = select(Order).where(Order.order_no == result.order_no)  # type: ignore[arg-type]
    db_result = await db_session.execute(stmt)
    order = db_result.scalar_one()

    order.status = OrderStatus.PAID
    order.paid_at = datetime.now()
    order.channel_order_no = f"ALIPAY_RECON_{datetime.now().strftime('%Y%m%d%H%M%S')}"
    await db_session.flush()

    empty_bill: list[BillRecord] = []
    original_download = AlipayChannel.download_bill

    async def mock_download(self: AlipayChannel, bill_date: str) -> list[BillRecord]:
        return empty_bill

    AlipayChannel.download_bill = mock_download  # type: ignore[assignment]

    try:
        recon_service = ReconciliationService(db_session)
        bill_date = datetime.now().strftime("%Y-%m-%d")
        batch_no, count = await recon_service.reconcile(bill_date, PaymentChannel.ALIPAY)

        assert count >= 1

        stmt2 = select(ReconciliationDiscrepancy).where(
            ReconciliationDiscrepancy.batch_no == batch_no  # type: ignore[arg-type]
        )
        db_result2 = await db_session.execute(stmt2)
        discrepancies = list(db_result2.scalars().all())

        channel_missing = [d for d in discrepancies if d.discrepancy_type == DiscrepancyType.CHANNEL_MISSING]
        assert len(channel_missing) >= 1
        assert result.order_no in [d.order_no for d in channel_missing]
    finally:
        AlipayChannel.download_bill = original_download  # type: ignore[assignment]


@pytest.mark.asyncio
async def test_reconciliation_amount_mismatch(db_session: AsyncSession) -> None:

    from app.channels.base import BillRecord

    payment_service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT_RECON_002",
        merchant_order_no="RECON_TEST_002",
        amount=Decimal("100.00"),
        channel=PaymentChannel.ALIPAY,
        subject="对账测试商品-金额不符",
    )

    result = await payment_service.create_payment(request)
    order = await payment_service.get_order(result.order_no)

    order.status = OrderStatus.PAID
    order.paid_at = datetime.now()
    order.channel_order_no = f"ALIPAY_AMT_{datetime.now().strftime('%Y%m%d%H%M%S')}"
    await db_session.flush()

    mismatch_record = BillRecord(
        channel_order_no=order.channel_order_no,
        order_no=order.order_no,
        amount=50.00,
        status="success",
        paid_at=datetime.now().isoformat(),
    )

    recon_service = ReconciliationService(db_session)

    from app.channels.alipay import AlipayChannel
    original_download = AlipayChannel.download_bill

    async def mock_download(self: AlipayChannel, bill_date: str) -> list[BillRecord]:
        return [mismatch_record]

    AlipayChannel.download_bill = mock_download  # type: ignore[assignment]

    try:
        bill_date = datetime.now().strftime("%Y-%m-%d")
        batch_no, count = await recon_service.reconcile(bill_date, PaymentChannel.ALIPAY)

        assert count >= 1

        stmt = select(ReconciliationDiscrepancy).where(
            ReconciliationDiscrepancy.batch_no == batch_no,  # type: ignore[arg-type]
            ReconciliationDiscrepancy.discrepancy_type == DiscrepancyType.AMOUNT_MISMATCH,  # type: ignore[arg-type]
        )
        db_result = await db_session.execute(stmt)
        amount_mismatches = list(db_result.scalars().all())

        assert len(amount_mismatches) >= 1
        assert amount_mismatches[0].local_amount == Decimal("100.00")
        assert amount_mismatches[0].channel_amount == Decimal("50.00")

    finally:
        AlipayChannel.download_bill = original_download  # type: ignore[assignment]


@pytest.mark.asyncio
async def test_reconciliation_local_missing(db_session: AsyncSession) -> None:
    from app.channels.base import BillRecord

    fake_record = BillRecord(
        channel_order_no="NONEXISTENT_CHANNEL_001",
        order_no="NONEXISTENT_ORDER_001",
        amount=999.99,
        status="success",
        paid_at=datetime.now().isoformat(),
    )

    recon_service = ReconciliationService(db_session)

    from app.channels.alipay import AlipayChannel
    original_download = AlipayChannel.download_bill

    async def mock_download(self: AlipayChannel, bill_date: str) -> list[BillRecord]:
        return [fake_record]

    AlipayChannel.download_bill = mock_download  # type: ignore[assignment]

    try:
        bill_date = datetime.now().strftime("%Y-%m-%d")
        batch_no, count = await recon_service.reconcile(bill_date, PaymentChannel.ALIPAY)

        assert count >= 1

        stmt = select(ReconciliationDiscrepancy).where(
            ReconciliationDiscrepancy.batch_no == batch_no,  # type: ignore[arg-type]
            ReconciliationDiscrepancy.discrepancy_type == DiscrepancyType.LOCAL_MISSING,  # type: ignore[arg-type]
        )
        db_result = await db_session.execute(stmt)
        local_missing = list(db_result.scalars().all())

        assert len(local_missing) >= 1
        assert local_missing[0].channel_order_no == "NONEXISTENT_CHANNEL_001"
        assert local_missing[0].channel_amount == Decimal("999.99")

    finally:
        AlipayChannel.download_bill = original_download  # type: ignore[assignment]


@pytest.mark.asyncio
async def test_query_discrepancies(db_session: AsyncSession) -> None:
    recon_service = ReconciliationService(db_session)

    discrepancy = ReconciliationDiscrepancy(
        batch_no="REC_TEST_QUERY",
        bill_date="2026-05-29",
        channel="alipay",
        discrepancy_type=DiscrepancyType.AMOUNT_MISMATCH,
        status=DiscrepancyStatus.PENDING,
        order_no="PAY_QUERY_TEST",
        channel_order_no="ALIPAY_QUERY_TEST",
        local_amount=Decimal("100.00"),
        channel_amount=Decimal("99.00"),
    )
    db_session.add(discrepancy)
    await db_session.flush()

    items, total = await recon_service.query_discrepancies(
        bill_date="2026-05-29",
        channel="alipay",
    )

    assert total >= 1
    assert any(d.batch_no == "REC_TEST_QUERY" for d in items)


@pytest.mark.asyncio
async def test_resolve_discrepancy(db_session: AsyncSession) -> None:
    recon_service = ReconciliationService(db_session)

    discrepancy = ReconciliationDiscrepancy(
        batch_no="REC_TEST_RESOLVE",
        bill_date="2026-05-29",
        channel="wechat",
        discrepancy_type=DiscrepancyType.CHANNEL_MISSING,
        status=DiscrepancyStatus.PENDING,
        order_no="PAY_RESOLVE_TEST",
        channel_order_no="WX_RESOLVE_TEST",
        local_amount=Decimal("50.00"),
    )
    db_session.add(discrepancy)
    await db_session.flush()

    resolved = await recon_service.resolve_discrepancy(
        discrepancy_id=discrepancy.id,
        resolved_by="admin",
        status=DiscrepancyStatus.RESOLVED,
        remark="Verified and resolved",
    )

    assert resolved.status == DiscrepancyStatus.RESOLVED
    assert resolved.resolved_by == "admin"
    assert resolved.resolved_at is not None
    assert resolved.remark == "Verified and resolved"
