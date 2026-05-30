from __future__ import annotations

from typing import Any, Optional


class PaymentGatewayError(Exception):
    def __init__(self, message: str, code: str = "INTERNAL_ERROR", details: Optional[dict[str, Any]] = None) -> None:
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"


class OrderNotFoundError(PaymentGatewayError):
    def __init__(self, order_no: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=f"Order not found: {order_no}",
            code="ORDER_NOT_FOUND",
            details=details or {"order_no": order_no},
        )


class OrderAlreadyExistsError(PaymentGatewayError):
    def __init__(self, merchant_order_no: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=f"Merchant order already exists: {merchant_order_no}",
            code="ORDER_ALREADY_EXISTS",
            details=details or {"merchant_order_no": merchant_order_no},
        )


class OrderStatusError(PaymentGatewayError):
    def __init__(self, order_no: str, current_status: str, expected_status: str,
                 details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=f"Invalid order status: {order_no}, current={current_status}, expected={expected_status}",
            code="ORDER_STATUS_ERROR",
            details=details or {
                "order_no": order_no,
                "current_status": current_status,
                "expected_status": expected_status,
            },
        )


class OptimisticLockError(PaymentGatewayError):
    def __init__(self, order_no: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=f"Optimistic lock conflict: {order_no}",
            code="OPTIMISTIC_LOCK_CONFLICT",
            details=details or {"order_no": order_no},
        )


class ChannelError(PaymentGatewayError):
    def __init__(self, channel: str, message: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=f"Channel error [{channel}]: {message}",
            code="CHANNEL_ERROR",
            details=details or {"channel": channel},
        )


class ChannelSignatureError(ChannelError):
    def __init__(self, channel: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            channel=channel,
            message="Signature verification failed",
            details=details,
        )


class InvalidChannelError(PaymentGatewayError):
    def __init__(self, channel: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=f"Invalid payment channel: {channel}",
            code="INVALID_CHANNEL",
            details=details or {"channel": channel},
        )


class ValidationError(PaymentGatewayError):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            code="VALIDATION_ERROR",
            details=details,
        )


class ConfigurationError(PaymentGatewayError):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            code="CONFIGURATION_ERROR",
            details=details,
        )


class AssetFlowError(PaymentGatewayError):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            code="ASSET_FLOW_ERROR",
            details=details,
        )
