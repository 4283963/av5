from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_db
from app.schemas.common import ApiResponse
from app.schemas.payment import (
    CreatePaymentRequest,
    CreatePaymentResponse,
    OrderResponse,
)
from app.services.payment_service import PaymentService
from app.utils import generate_request_id

router = APIRouter(prefix="/pay", tags=["Payment"])


@router.post(
    "/create",
    response_model=ApiResponse[CreatePaymentResponse],
    summary="创建支付订单",
    description="业务系统调用此接口创建支付订单，网关返回支付二维码",
)
async def create_payment(
    request: Request,
    payload: CreatePaymentRequest,
    db: AsyncSession = Depends(get_async_db),
) -> ApiResponse[CreatePaymentResponse]:
    request_id = getattr(request.state, "request_id", generate_request_id())

    payment_service = PaymentService(db)
    result = await payment_service.create_payment(payload)

    return ApiResponse(
        code=0,
        message="success",
        data=result,
        request_id=request_id,
    )


@router.get(
    "/order/{order_no}",
    response_model=ApiResponse[OrderResponse],
    summary="查询订单信息",
    description="根据网关订单号查询订单详情",
)
async def get_order(
    order_no: str,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
) -> ApiResponse[OrderResponse]:
    request_id = getattr(request.state, "request_id", generate_request_id())

    payment_service = PaymentService(db)
    order = await payment_service.get_order(order_no)

    return ApiResponse(
        code=0,
        message="success",
        data=OrderResponse.model_validate(order),
        request_id=request_id,
    )


@router.get(
    "/merchant/{merchant_id}/order/{merchant_order_no}",
    response_model=ApiResponse[OrderResponse],
    summary="商户订单查询",
    description="根据商户ID和商户订单号查询订单详情",
)
async def get_merchant_order(
    merchant_id: str,
    merchant_order_no: str,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
) -> ApiResponse[OrderResponse]:
    request_id = getattr(request.state, "request_id", generate_request_id())

    payment_service = PaymentService(db)
    order = await payment_service.get_order_by_merchant(merchant_id, merchant_order_no)

    return ApiResponse(
        code=0,
        message="success",
        data=OrderResponse.model_validate(order),
        request_id=request_id,
    )
