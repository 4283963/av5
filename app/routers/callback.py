from __future__ import annotations

from typing import Any, Union

from fastapi import APIRouter, Depends, Request
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_db
from app.exceptions import InvalidChannelError
from app.models.order import PaymentChannel
from app.services.callback_service import CallbackService

router = APIRouter(prefix="/callback", tags=["Callback"])


@router.post(
    "/notify/{channel}",
    summary="支付回调通知",
    description="第三方支付渠道（支付宝/微信）的异步回调通知接口",
)
async def payment_callback(
    channel: str,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
) -> Any:
    try:
        channel_enum = PaymentChannel(channel)
    except ValueError as err:
        logger.error(f"Invalid channel in callback: {channel}")
        raise InvalidChannelError(channel) from err

    logger.info(f"Received callback from channel: {channel}")

    callback_data: Union[str, dict[str, Any]]
    try:
        if channel_enum == PaymentChannel.WECHAT:
            body = await request.body()
            callback_data = body.decode("utf-8")
        else:
            form_data = await request.form()
            callback_data = {k: str(v) for k, v in form_data.items()}

        logger.info(
            f"Callback data received from {channel}: "
            f"{str(callback_data)[:500]}..."
        )

    except Exception as e:
        logger.error(f"Failed to parse callback data from {channel}: {str(e)}")
        return _get_error_response(channel_enum, "Failed to parse callback data")

    try:
        callback_service = CallbackService(db)
        success, response_content = await callback_service.handle_callback(
            channel_type=channel_enum,
            callback_data=callback_data,
        )

        if success:
            logger.info(f"Callback processed successfully for channel: {channel}")
        else:
            logger.error(f"Callback processing failed for channel: {channel}")

        return response_content

    except Exception as e:
        logger.error(f"Unexpected error handling callback from {channel}: {str(e)}")
        return _get_error_response(channel_enum, str(e))


def _get_error_response(channel: PaymentChannel, message: str) -> str:
    from app.channels.base import PaymentChannelFactory

    channel_instance = PaymentChannelFactory.get_channel(channel)
    return channel_instance.get_fail_response(message)
