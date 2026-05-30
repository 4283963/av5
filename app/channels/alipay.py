from __future__ import annotations

import base64
import json
import time
import uuid
from datetime import datetime
from typing import Any, Union

import httpx
from loguru import logger

import csv
import io

from app.channels.base import BillRecord, ChannelResult, PaymentChannel, PaymentChannelFactory
from app.config import AlipayConfig
from app.exceptions import ChannelError, ChannelSignatureError, ConfigurationError
from app.models.order import Order
from app.models.order import PaymentChannel as PaymentChannelEnum
from app.schemas.callback import CallbackData


@PaymentChannelFactory.register(PaymentChannelEnum.ALIPAY)
class AlipayChannel(PaymentChannel):
    def __init__(self) -> None:
        super().__init__()
        self.config: AlipayConfig = self.settings.alipay
        self._gateway_url = self.config.gateway

    def _validate_config(self) -> None:
        if self.settings.is_testing or self.settings.is_development:
            return
        cfg = self.settings.alipay
        if not cfg.app_id or not cfg.private_key or not cfg.public_key:
            raise ConfigurationError(
                "Alipay configuration is incomplete. "
                "Please check ALIPAY_APP_ID, ALIPAY_PRIVATE_KEY, ALIPAY_PUBLIC_KEY"
            )

    def _generate_sign(self, params: dict[str, Any]) -> str:
        if self.settings.is_testing or self.settings.is_development:
            return f"mock_sign_{int(time.time())}"

        from Crypto.Hash import SHA256
        from Crypto.PublicKey import RSA
        from Crypto.Signature import PKCS1_v1_5

        sorted_params = sorted(params.items(), key=lambda x: x[0])
        sign_content = "&".join([f"{k}={v}" for k, v in sorted_params if v is not None and v != ""])
        private_key = RSA.import_key(self.config.private_key)
        h = SHA256.new(sign_content.encode("utf-8"))
        signer = PKCS1_v1_5.new(private_key)
        signature = signer.sign(h)
        return base64.b64encode(signature).decode("utf-8")

    def _verify_sign(self, params: dict[str, Any]) -> bool:
        if self.settings.is_testing or self.settings.is_development:
            return True

        from Crypto.Hash import SHA256
        from Crypto.PublicKey import RSA
        from Crypto.Signature import PKCS1_v1_5

        sign = params.pop("sign", None)
        params.pop("sign_type", None)
        if not sign:
            return False

        sorted_params = sorted(params.items(), key=lambda x: x[0])
        sign_content = "&".join([f"{k}={v}" for k, v in sorted_params if v is not None and v != ""])
        public_key = RSA.import_key(self.config.public_key)
        h = SHA256.new(sign_content.encode("utf-8"))
        verifier = PKCS1_v1_5.new(public_key)
        try:
            return verifier.verify(h, base64.b64decode(sign))
        except Exception as e:
            logger.error(f"Alipay signature verification failed: {str(e)}")
            return False

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if self.settings.is_testing or self.settings.is_development:
            return self._mock_response(method, params)

        params["sign"] = self._generate_sign(params)
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self._gateway_url, data=params)
            response.raise_for_status()
            return response.json()

    def _mock_response(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        method_map = {
            "alipay.trade.precreate": "alipay_trade_precreate_response",
            "alipay.trade.query": "alipay_trade_query_response",
        }
        response_key = method_map.get(method, "response")
        short_id = uuid.uuid4().hex[:12]
        return {
            response_key: {
                "code": "10000",
                "msg": "Success",
                "out_trade_no": params.get("out_trade_no"),
                "trade_no": f"ALIPAY{short_id}",
                "qr_code": f"https://qr.alipay.com/bax0{short_id}",
                "qr_code_content": f"https://qr.alipay.com/bax0{short_id}",
                "total_amount": params.get("total_amount"),
                "trade_status": "WAIT_BUYER_PAY",
            },
            "sign": f"mock_response_sign_{short_id}",
        }

    async def create_payment(self, order: Order) -> ChannelResult:
        try:
            params = {
                "app_id": self.config.app_id or "MOCK_APP_ID",
                "method": "alipay.trade.precreate",
                "format": "JSON",
                "charset": "utf-8",
                "sign_type": "RSA2",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "version": "1.0",
                "notify_url": self.config.notify_url,
                "biz_content": json.dumps({
                    "out_trade_no": order.order_no,
                    "total_amount": float(order.amount),
                    "subject": order.subject,
                    "body": order.description or "",
                    "timeout_express": f"{self.settings.app.payment_timeout_minutes}m",
                }, ensure_ascii=False),
            }

            logger.info(f"Creating Alipay payment for order: {order.order_no}")
            response = await self._retry_request(self._request, params["method"], params)

            result_key = "alipay_trade_precreate_response"
            result = response.get(result_key, {})
            if result.get("code") == "10000":
                return ChannelResult(
                    success=True,
                    channel_order_no=result.get("trade_no"),
                    qr_code_content=result.get("qr_code"),
                    qr_code=result.get("qr_code"),
                    raw_response=response,
                )
            else:
                return ChannelResult(
                    success=False,
                    error_code=result.get("code"),
                    error_message=result.get("msg"),
                    raw_response=response,
                )
        except Exception as e:
            logger.error(f"Alipay create payment failed: {str(e)}")
            raise ChannelError("alipay", f"Create payment failed: {str(e)}") from e

    async def query_payment(self, order: Order) -> ChannelResult:
        try:
            params = {
                "app_id": self.config.app_id or "MOCK_APP_ID",
                "method": "alipay.trade.query",
                "format": "JSON",
                "charset": "utf-8",
                "sign_type": "RSA2",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "version": "1.0",
                "biz_content": json.dumps({
                    "out_trade_no": order.order_no,
                    "trade_no": order.channel_order_no,
                }, ensure_ascii=False),
            }

            response = await self._retry_request(self._request, params["method"], params)
            result_key = "alipay_trade_query_response"
            result = response.get(result_key, {})

            if result.get("code") == "10000":
                return ChannelResult(
                    success=True,
                    channel_order_no=result.get("trade_no"),
                    raw_response=response,
                )
            else:
                return ChannelResult(
                    success=False,
                    error_code=result.get("code"),
                    error_message=result.get("msg"),
                    raw_response=response,
                )
        except Exception as e:
            logger.error(f"Alipay query payment failed: {str(e)}")
            raise ChannelError("alipay", f"Query payment failed: {str(e)}") from e

    async def verify_callback(self, data: Union[dict[str, Any], str]) -> bool:
        try:
            if isinstance(data, str):
                data_dict: dict[str, Any] = {}
            else:
                data_dict = data
            if not self._verify_sign(data_dict.copy()):
                raise ChannelSignatureError("alipay")
            return True
        except ChannelSignatureError:
            raise
        except Exception as e:
            logger.error(f"Alipay callback verification failed: {str(e)}")
            raise ChannelSignatureError("alipay") from e

    def parse_callback_data(self, data: Union[dict[str, Any], str]) -> CallbackData:
        if isinstance(data, str):
            data_dict: dict[str, Any] = {}
        else:
            data_dict = data
        trade_status = data_dict.get("trade_status", "")
        is_success = trade_status in ("TRADE_SUCCESS", "TRADE_FINISHED")

        return CallbackData(
            order_no=data_dict.get("out_trade_no"),
            channel_order_no=data_dict.get("trade_no"),
            transaction_id=data_dict.get("trade_no"),
            amount=float(data_dict.get("total_amount", 0)),
            payer_id=data_dict.get("buyer_logon_id"),
            paid_at=data_dict.get("gmt_payment"),
            status="success" if is_success else "failed",
            raw_data=data_dict,
        )

    def get_success_response(self) -> str:
        return "success"

    def get_fail_response(self, message: str) -> str:
        return f"fail: {message}"

    async def download_bill(self, bill_date: str) -> list[BillRecord]:
        try:
            params = {
                "app_id": self.config.app_id or "MOCK_APP_ID",
                "method": "alipay.data.dataservice.bill.downloadurl.query",
                "format": "JSON",
                "charset": "utf-8",
                "sign_type": "RSA2",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "version": "1.0",
                "biz_content": json.dumps({
                    "bill_type": "trade",
                    "bill_date": bill_date,
                }, ensure_ascii=False),
            }

            response = await self._retry_request(self._request, params["method"], params)
            result_key = "alipay_data_dataservice_bill_downloadurl_query_response"
            result = response.get(result_key, {})

            if result.get("code") == "10000" and result.get("bill_download_url"):
                bill_url = result["bill_download_url"]
                return await self._download_and_parse_bill(bill_url)

            if self.settings.is_testing or self.settings.is_development:
                return self._mock_bill_records(bill_date)

            logger.error(f"Alipay bill download failed: {result.get('msg')}")
            return []

        except Exception as e:
            if self.settings.is_testing or self.settings.is_development:
                return self._mock_bill_records(bill_date)
            logger.error(f"Alipay download bill failed: {str(e)}")
            raise ChannelError("alipay", f"Download bill failed: {str(e)}") from e

    async def _download_and_parse_bill(self, url: str) -> list[BillRecord]:
        records: list[BillRecord] = []
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            content = resp.text

        lines = content.strip().split("\n")
        for line in lines[5:-4]:
            fields = line.strip().split(",")
            if len(fields) < 12:
                continue
            trade_status = fields[0].strip()
            if trade_status not in ("TRADE_SUCCESS", "TRADE_FINISHED"):
                continue
            records.append(BillRecord(
                channel_order_no=fields[1].strip(),
                order_no=fields[2].strip(),
                amount=float(fields[5].strip()),
                status="success" if trade_status in ("TRADE_SUCCESS", "TRADE_FINISHED") else "failed",
                paid_at=fields[4].strip() if len(fields) > 4 else None,
                payer_id=fields[9].strip() if len(fields) > 9 else None,
                raw_data={"source": "alipay_bill", "trade_status": trade_status},
            ))
        return records

    def _mock_bill_records(self, bill_date: str) -> list[BillRecord]:
        short_id = uuid.uuid4().hex[:8]
        return [
            BillRecord(
                channel_order_no=f"ALIPAY_BILL_{short_id}",
                order_no="",
                amount=100.00,
                status="success",
                paid_at=f"{bill_date} 12:00:00",
                raw_data={"source": "alipay_mock_bill"},
            ),
        ]
