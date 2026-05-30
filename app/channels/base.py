from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

from loguru import logger
from tenacity import AsyncRetrying, RetryError, stop_after_attempt, wait_exponential

from app.config import get_settings
from app.exceptions import ChannelError, ConfigurationError
from app.models.order import Order
from app.models.order import PaymentChannel as PaymentChannelEnum
from app.schemas.callback import CallbackData


@dataclass
class ChannelResult:
    success: bool
    channel_order_no: Optional[str] = None
    qr_code: Optional[str] = None
    qr_code_content: Optional[str] = None
    raw_response: dict[str, Any] = field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None


@dataclass
class BillRecord:
    channel_order_no: str
    order_no: str
    amount: float
    status: str
    paid_at: Optional[str] = None
    payer_id: Optional[str] = None
    raw_data: dict[str, Any] = field(default_factory=dict)


class PaymentChannel(ABC):
    def __init__(self) -> None:
        self.settings = get_settings()
        self._validate_config()

    @abstractmethod
    def _validate_config(self) -> None:
        pass

    @abstractmethod
    async def create_payment(self, order: Order) -> ChannelResult:
        pass

    @abstractmethod
    async def query_payment(self, order: Order) -> ChannelResult:
        pass

    @abstractmethod
    async def verify_callback(self, data: Union[dict[str, Any], str]) -> bool:
        pass

    @abstractmethod
    def parse_callback_data(self, data: Union[dict[str, Any], str]) -> CallbackData:
        pass

    @abstractmethod
    def get_success_response(self) -> Any:
        pass

    @abstractmethod
    def get_fail_response(self, message: str) -> Any:
        pass

    @abstractmethod
    async def download_bill(self, bill_date: str) -> list[BillRecord]:
        pass

    async def _retry_request(self, func, *args, **kwargs) -> Any:
        max_retries = self.settings.app.max_retry_times
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(max_retries),
                wait=wait_exponential(multiplier=1, min=1, max=10),
                reraise=True,
            ):
                with attempt:
                    if attempt.retry_state.attempt_number > 1:
                        logger.warning(
                            f"Retrying channel request, attempt {attempt.retry_state.attempt_number}/{max_retries}"
                        )
                    return await func(*args, **kwargs)
        except RetryError as e:
            last_exception = e.last_attempt.exception()
            logger.error(f"Channel request failed after {max_retries} retries: {str(last_exception)}")
            raise ChannelError(
                channel=self.__class__.__name__,
                message=f"Request failed after {max_retries} retries",
                details={"original_error": str(last_exception)},
            ) from last_exception


class PaymentChannelFactory:
    _channels: dict[PaymentChannelEnum, type["PaymentChannel"]] = {}

    @classmethod
    def register(
        cls, channel_type: PaymentChannelEnum
    ) -> Callable[[type["PaymentChannel"]], type["PaymentChannel"]]:
        def decorator(channel_class: type["PaymentChannel"]) -> type["PaymentChannel"]:
            cls._channels[channel_type] = channel_class
            return channel_class
        return decorator

    @classmethod
    def get_channel(cls, channel_type: PaymentChannelEnum) -> "PaymentChannel":
        channel_class = cls._channels.get(channel_type)
        if not channel_class:
            raise ConfigurationError(f"No channel registered for type: {channel_type}")
        return channel_class()

    @classmethod
    def get_all_channels(cls) -> dict[PaymentChannelEnum, type["PaymentChannel"]]:
        return cls._channels.copy()
