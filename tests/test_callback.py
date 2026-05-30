from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset_flow import AssetFlow, AssetFlowType
from app.models.order import Order, OrderStatus, PaymentChannel
from app.models.payment_log import PaymentLog, PaymentLogType
from app.schemas.callback import CallbackData
from app.schemas.payment import CreatePaymentRequest
from app.services.callback_service import CallbackService
from app.services.payment_service import PaymentService


@pytest.mark.asyncio
async def test_callback_alipay_success(db_session: AsyncSession) -> None:
    payment_service = PaymentService(db_session)
    callback_service = CallbackService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT001",
        merchant_order_no="CALLBACK_TEST_001",
        amount=Decimal("199.99"),
        channel=PaymentChannel.ALIPAY,
        subject="回调测试商品",
    )

    result = await payment_service.create_payment(request)
    order_no = result.order_no

    callback_data = {
        "trade_status": "TRADE_SUCCESS",
        "out_trade_no": order_no,
        "trade_no": "ALIPAY1234567890",
        "total_amount": "199.99",
        "buyer_logon_id": "user@example.com",
        "gmt_payment": datetime.now().isoformat(),
    }

    success, response = await callback_service.handle_callback(
        channel_type=PaymentChannel.ALIPAY,
        callback_data=callback_data,
    )

    assert success is True
    assert response == "success"

    stmt = select(Order).where(Order.order_no == order_no)
    order = (await db_session.execute(stmt)).scalar_one()

    assert order.status == OrderStatus.PAID
    assert order.version == 2
    assert order.channel_order_no == "ALIPAY1234567890"
    assert order.payer_id == "user@example.com"
    assert order.paid_at is not None

    stmt = select(AssetFlow).where(
        AssetFlow.order_no == order_no,
        AssetFlow.flow_type == AssetFlowType.PAYMENT,
    )
    flow = (await db_session.execute(stmt)).scalar_one()

    assert flow is not None
    assert flow.amount == Decimal("199.99")
    assert flow.direction == "in"
    assert flow.balance_after == flow.balance_before + Decimal("199.99")
    assert flow.transaction_id == "ALIPAY1234567890"

    stmt = select(PaymentLog).where(PaymentLog.order_no == order_no)
    logs = (await db_session.execute(stmt)).scalars().all()
    log_types = [log.log_type for log in logs]

    assert PaymentLogType.CALLBACK_RECEIVED in log_types
    assert PaymentLogType.CALLBACK_VERIFIED in log_types
    assert PaymentLogType.ORDER_UPDATED in log_types
    assert PaymentLogType.ASSET_FLOW_CREATED in log_types


@pytest.mark.asyncio
async def test_callback_wechat_success(db_session: AsyncSession) -> None:
    payment_service = PaymentService(db_session)
    callback_service = CallbackService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT002",
        merchant_order_no="CALLBACK_TEST_002",
        amount=Decimal("88.88"),
        channel=PaymentChannel.WECHAT,
        subject="微信回调测试商品",
    )

    result = await payment_service.create_payment(request)
    order_no = result.order_no

    callback_xml = f"""
    <xml>
        <return_code>SUCCESS</return_code>
        <result_code>SUCCESS</result_code>
        <out_trade_no>{order_no}</out_trade_no>
        <transaction_id>WX1234567890</transaction_id>
        <total_fee>8888</total_fee>
        <openid>wx_user_001</openid>
        <time_end>{datetime.now().strftime('%Y%m%d%H%M%S')}</time_end>
    </xml>
    """.strip()

    success, response = await callback_service.handle_callback(
        channel_type=PaymentChannel.WECHAT,
        callback_data=callback_xml,
    )

    assert success is True
    assert "SUCCESS" in response

    stmt = select(Order).where(Order.order_no == order_no)
    order = (await db_session.execute(stmt)).scalar_one()

    assert order.status == OrderStatus.PAID
    assert order.version == 2
    assert order.channel_order_no == "WX1234567890"
    assert order.payer_id == "wx_user_001"


@pytest.mark.asyncio
async def test_callback_idempotency(db_session: AsyncSession) -> None:
    payment_service = PaymentService(db_session)
    callback_service = CallbackService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT003",
        merchant_order_no="CALLBACK_TEST_003",
        amount=Decimal("66.66"),
        channel=PaymentChannel.ALIPAY,
        subject="幂等性测试商品",
    )

    result = await payment_service.create_payment(request)
    order_no = result.order_no

    callback_data = {
        "trade_status": "TRADE_SUCCESS",
        "out_trade_no": order_no,
        "trade_no": "ALIPAY9999999999",
        "total_amount": "66.66",
        "buyer_logon_id": "user2@example.com",
        "gmt_payment": datetime.now().isoformat(),
    }

    success1, _ = await callback_service.handle_callback(
        channel_type=PaymentChannel.ALIPAY,
        callback_data=callback_data,
    )

    success2, _ = await callback_service.handle_callback(
        channel_type=PaymentChannel.ALIPAY,
        callback_data=callback_data,
    )

    assert success1 is True
    assert success2 is True

    stmt = select(Order).where(Order.order_no == order_no)
    order = (await db_session.execute(stmt)).scalar_one()

    assert order.status == OrderStatus.PAID
    assert order.version == 2

    stmt = select(AssetFlow).where(
        AssetFlow.order_no == order_no,
        AssetFlow.flow_type == AssetFlowType.PAYMENT,
    )
    flows = (await db_session.execute(stmt)).scalars().all()

    assert len(flows) == 1


@pytest.mark.asyncio
async def test_optimistic_lock_concurrent_update(db_session: AsyncSession) -> None:
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.exceptions import OptimisticLockError

    payment_service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT004",
        merchant_order_no="CALLBACK_TEST_004",
        amount=Decimal("1000.00"),
        channel=PaymentChannel.ALIPAY,
        subject="乐观锁测试商品",
    )

    result = await payment_service.create_payment(request)
    order_no = result.order_no

    callback_service = CallbackService(db_session)

    callback_data = CallbackData(
        order_no=order_no,
        channel_order_no="ALIPAY_CONCURRENT_001",
        transaction_id="ALIPAY_CONCURRENT_001",
        amount=1000.00,
        payer_id="concurrent_user",
        paid_at=datetime.now().isoformat(),
        status="success",
        raw_data={},
    )

    order = await callback_service._get_order_for_update(order_no)
    old_version = order.version

    from sqlalchemy import update as sql_update
    stmt = (
        sql_update(Order)
        .where(Order.id == order.id)  # type: ignore[arg-type]
        .values(version=old_version + 1)
    )
    await db_session.execute(stmt)
    await db_session.flush()

    stale_order = SimpleNamespace(
        id=order.id,
        version=old_version,
        status=OrderStatus.PENDING,
        amount=order.amount,
        channel_order_no=order.channel_order_no,
        payer_id=order.payer_id,
        paid_at=order.paid_at,
    )

    callback_service._get_order_for_update = AsyncMock(return_value=stale_order)  # type: ignore[method-assign]

    with pytest.raises(OptimisticLockError):
        await callback_service._update_order_with_optimistic_lock(
            order_no=order_no,
            data=callback_data,
            channel_type=PaymentChannel.ALIPAY,
            max_retries=1,
        )


@pytest.mark.asyncio
async def test_callback_transaction_consistency(db_session: AsyncSession) -> None:
    payment_service = PaymentService(db_session)
    callback_service = CallbackService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT005",
        merchant_order_no="CALLBACK_TEST_005",
        amount=Decimal("500.00"),
        channel=PaymentChannel.ALIPAY,
        subject="事务一致性测试商品",
    )

    result = await payment_service.create_payment(request)
    order_no = result.order_no

    callback_data = {
        "trade_status": "TRADE_SUCCESS",
        "out_trade_no": order_no,
        "trade_no": "ALIPAY_TRANSACTION_001",
        "total_amount": "500.00",
        "buyer_logon_id": "tx_user@example.com",
        "gmt_payment": datetime.now().isoformat(),
    }

    success, _ = await callback_service.handle_callback(
        channel_type=PaymentChannel.ALIPAY,
        callback_data=callback_data,
    )

    assert success is True

    stmt = select(Order).where(Order.order_no == order_no)
    order = (await db_session.execute(stmt)).scalar_one()

    stmt = select(AssetFlow).where(
        AssetFlow.order_no == order_no,
        AssetFlow.flow_type == AssetFlowType.PAYMENT,
    )
    flow = (await db_session.execute(stmt)).scalar_one()

    stmt = select(PaymentLog).where(
        PaymentLog.order_no == order_no,
        PaymentLog.log_type == PaymentLogType.ASSET_FLOW_CREATED,
    )
    log = (await db_session.execute(stmt)).scalar_one()

    assert order.status == OrderStatus.PAID
    assert flow is not None
    assert log is not None
    assert flow.amount == order.amount
    assert flow.flow_no is not None
    assert flow.transaction_id == "ALIPAY_TRANSACTION_001"


@pytest.mark.asyncio
async def test_callback_failed_status(db_session: AsyncSession) -> None:
    payment_service = PaymentService(db_session)
    callback_service = CallbackService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT006",
        merchant_order_no="CALLBACK_TEST_006",
        amount=Decimal("123.45"),
        channel=PaymentChannel.ALIPAY,
        subject="失败状态测试商品",
    )

    result = await payment_service.create_payment(request)
    order_no = result.order_no

    callback_data = {
        "trade_status": "TRADE_FAILED",
        "out_trade_no": order_no,
        "trade_no": "ALIPAY_FAILED_001",
        "total_amount": "123.45",
    }

    success, _ = await callback_service.handle_callback(
        channel_type=PaymentChannel.ALIPAY,
        callback_data=callback_data,
    )

    assert success is True

    stmt = select(Order).where(Order.order_no == order_no)
    order = (await db_session.execute(stmt)).scalar_one()

    assert order.status == OrderStatus.FAILED
    assert order.version == 2

    stmt = select(AssetFlow).where(
        AssetFlow.order_no == order_no,
        AssetFlow.flow_type == AssetFlowType.PAYMENT,
    )
    flow = (await db_session.execute(stmt)).scalar_one_or_none()

    assert flow is None
