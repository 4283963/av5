from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderStatus, PaymentChannel
from app.models.payment_log import PaymentLog, PaymentLogType
from app.schemas.payment import CreatePaymentRequest
from app.services.payment_service import PaymentService


@pytest.mark.asyncio
async def test_create_payment_service(db_session: AsyncSession) -> None:
    service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT001",
        merchant_order_no="TEST_ORDER_001",
        amount=Decimal("100.00"),
        channel=PaymentChannel.ALIPAY,
        subject="测试商品",
        description="这是一个测试订单",
    )

    result = await service.create_payment(request)

    assert result.order_no.startswith("PAY")
    assert result.merchant_order_no == "TEST_ORDER_001"
    assert result.status == OrderStatus.PENDING
    assert result.amount == Decimal("100.00")
    assert result.channel == PaymentChannel.ALIPAY
    assert result.qr_code is not None
    assert result.qr_code_content is not None
    assert result.expired_at is not None

    stmt = select(Order).where(Order.order_no == result.order_no)
    order = (await db_session.execute(stmt)).scalar_one()

    assert order.order_no == result.order_no
    assert order.status == OrderStatus.PENDING
    assert order.version == 1
    assert order.channel_order_no is not None

    stmt = select(PaymentLog).where(PaymentLog.order_no == result.order_no)
    logs = (await db_session.execute(stmt)).scalars().all()

    log_types = [log.log_type for log in logs]
    assert PaymentLogType.CREATE_ORDER in log_types
    assert PaymentLogType.CHANNEL_REQUEST in log_types
    assert PaymentLogType.CHANNEL_RESPONSE in log_types


@pytest.mark.asyncio
async def test_create_payment_duplicate_order(db_session: AsyncSession) -> None:
    from app.exceptions import OrderAlreadyExistsError

    service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT001",
        merchant_order_no="TEST_ORDER_002",
        amount=Decimal("200.00"),
        channel=PaymentChannel.WECHAT,
        subject="测试商品2",
    )

    await service.create_payment(request)

    with pytest.raises(OrderAlreadyExistsError) as exc_info:
        await service.create_payment(request)

    assert exc_info.value.code == "ORDER_ALREADY_EXISTS"


def test_create_payment_api(client: TestClient) -> None:
    payload = {
        "merchant_id": "MERCHANT001",
        "merchant_order_no": "API_TEST_001",
        "amount": "299.99",
        "channel": "alipay",
        "subject": "API测试商品",
        "description": "API测试订单描述",
    }

    response = client.post("/api/v1/pay/create", json=payload)

    assert response.status_code == 200
    data = response.json()

    assert data["code"] == 0
    assert data["message"] == "success"
    assert data["data"]["order_no"].startswith("PAY")
    assert data["data"]["status"] == "pending"
    assert data["data"]["amount"] == "299.99"
    assert data["data"]["channel"] == "alipay"
    assert data["data"]["qr_code"] is not None
    assert data["request_id"] is not None
    assert "X-Request-ID" in response.headers


def test_create_payment_api_invalid_channel(client: TestClient) -> None:
    payload = {
        "merchant_id": "MERCHANT001",
        "merchant_order_no": "API_TEST_002",
        "amount": "99.99",
        "channel": "invalid_channel",
        "subject": "测试商品",
    }

    response = client.post("/api/v1/pay/create", json=payload)

    assert response.status_code == 422


def test_create_payment_api_negative_amount(client: TestClient) -> None:
    payload = {
        "merchant_id": "MERCHANT001",
        "merchant_order_no": "API_TEST_003",
        "amount": "-10.00",
        "channel": "alipay",
        "subject": "测试商品",
    }

    response = client.post("/api/v1/pay/create", json=payload)

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_order_service(db_session: AsyncSession) -> None:
    from app.exceptions import OrderNotFoundError

    service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT002",
        merchant_order_no="TEST_ORDER_003",
        amount=Decimal("50.00"),
        channel=PaymentChannel.ALIPAY,
        subject="查询测试商品",
    )

    result = await service.create_payment(request)

    order = await service.get_order(result.order_no)
    assert order.order_no == result.order_no
    assert order.merchant_order_no == "TEST_ORDER_003"

    with pytest.raises(OrderNotFoundError):
        await service.get_order("NON_EXISTENT_ORDER")


@pytest.mark.asyncio
async def test_get_order_by_merchant_service(db_session: AsyncSession) -> None:
    service = PaymentService(db_session)

    request = CreatePaymentRequest(
        merchant_id="MERCHANT003",
        merchant_order_no="TEST_ORDER_004",
        amount=Decimal("75.00"),
        channel=PaymentChannel.WECHAT,
        subject="商户查询测试商品",
    )

    await service.create_payment(request)

    order = await service.get_order_by_merchant("MERCHANT003", "TEST_ORDER_004")
    assert order.merchant_id == "MERCHANT003"
    assert order.merchant_order_no == "TEST_ORDER_004"


def test_health_check(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "payment-gateway"}
