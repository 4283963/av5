from __future__ import annotations

import hashlib
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Union

import httpx
from loguru import logger

from app.channels.base import BillRecord, ChannelResult, PaymentChannel, PaymentChannelFactory
from app.config import WeChatConfig
from app.exceptions import ChannelError, ChannelSignatureError, ConfigurationError
from app.models.order import Order
from app.models.order import PaymentChannel as PaymentChannelEnum
from app.schemas.callback import CallbackData


@PaymentChannelFactory.register(PaymentChannelEnum.WECHAT)
class WeChatChannel(PaymentChannel):
    def __init__(self) -> None:
        super().__init__()
        self.config: WeChatConfig = self.settings.wechat
        self._gateway_url = self.config.gateway

    def _validate_config(self) -> None:
        if self.settings.is_testing or self.settings.is_development:
            return
        cfg = self.settings.wechat
        if not cfg.app_id or not cfg.mch_id or not cfg.api_key:
            raise ConfigurationError(
                "WeChat configuration is incomplete. "
                "Please check WECHAT_APP_ID, WECHAT_MCH_ID, WECHAT_API_KEY"
            )

    def _generate_sign(self, params: dict[str, Any]) -> str:
        if self.settings.is_testing or self.settings.is_development:
            return hashlib.md5(f"mock_wechat_sign_{int(time.time())}".encode()).hexdigest().upper()

        sorted_params = sorted(params.items(), key=lambda x: x[0])
        sign_content = "&".join([f"{k}={v}" for k, v in sorted_params if v is not None and v != ""])
        sign_content += f"&key={self.config.api_key}"
        return hashlib.md5(sign_content.encode("utf-8")).hexdigest().upper()

    def _verify_sign(self, params: dict[str, Any]) -> bool:
        if self.settings.is_testing or self.settings.is_development:
            return True

        sign = params.pop("sign", None)
        if not sign:
            return False

        sorted_params = sorted(params.items(), key=lambda x: x[0])
        sign_content = "&".join([f"{k}={v}" for k, v in sorted_params if v is not None and v != ""])
        sign_content += f"&key={self.config.api_key}"
        calculated_sign = hashlib.md5(sign_content.encode("utf-8")).hexdigest().upper()
        return calculated_sign == sign.upper()

    @staticmethod
    def _dict_to_xml(data: dict[str, Any]) -> str:
        xml = ["<xml>"]
        for k, v in data.items():
            if isinstance(v, str):
                xml.append(f"<{k}><![CDATA[{v}]]></{k}>")
            else:
                xml.append(f"<{k}>{v}</{k}>")
        xml.append("</xml>")
        return "".join(xml)

    @staticmethod
    def _xml_to_dict(xml_str: str) -> dict[str, Any]:
        root = ET.fromstring(xml_str)
        result: dict[str, Any] = {}
        for child in root:
            result[child.tag] = child.text
        return result

    async def _request(self, url_path: str, params: dict[str, Any]) -> dict[str, Any]:
        if self.settings.is_testing or self.settings.is_development:
            return self._mock_response(url_path, params)

        params["sign"] = self._generate_sign(params)
        xml_data = self._dict_to_xml(params)

        url = f"{self._gateway_url}{url_path}"
        cert = None
        if self.config.cert_path and self.config.key_path:
            cert = (self.config.cert_path, self.config.key_path)

        async with httpx.AsyncClient(timeout=30.0, cert=cert) as client:
            response = await client.post(url, content=xml_data.encode("utf-8"))
            response.raise_for_status()
            return self._xml_to_dict(response.text)

    def _mock_response(self, url_path: str, params: dict[str, Any]) -> dict[str, Any]:
        short_id = uuid.uuid4().hex[:12]
        response = {
            "return_code": "SUCCESS",
            "return_msg": "OK",
            "appid": self.config.app_id or "MOCK_APP_ID",
            "mch_id": self.config.mch_id or "MOCK_MCH_ID",
            "nonce_str": hashlib.md5(short_id.encode()).hexdigest(),
            "result_code": "SUCCESS",
            "prepay_id": f"wx{short_id}",
            "code_url": f"weixin://wxpay/bizpayurl?pr={short_id}",
            "trade_type": "NATIVE",
            "out_trade_no": params.get("out_trade_no"),
            "transaction_id": f"WX{short_id}",
        }
        response["sign"] = self._generate_sign(response)
        return response

    async def create_payment(self, order: Order) -> ChannelResult:
        try:
            params = {
                "appid": self.config.app_id or "MOCK_APP_ID",
                "mch_id": self.config.mch_id or "MOCK_MCH_ID",
                "nonce_str": hashlib.md5(str(time.time()).encode()).hexdigest(),
                "body": order.subject,
                "detail": order.description or "",
                "out_trade_no": order.order_no,
                "total_fee": int(order.amount * 100),
                "spbill_create_ip": "127.0.0.1",
                "notify_url": self.config.notify_url,
                "trade_type": "NATIVE",
                "product_id": order.order_no,
                "time_start": datetime.now().strftime("%Y%m%d%H%M%S"),
                "time_expire": datetime.fromtimestamp(
                    time.time() + self.settings.app.payment_timeout_minutes * 60
                ).strftime("%Y%m%d%H%M%S"),
            }

            logger.info(f"Creating WeChat payment for order: {order.order_no}")
            response = await self._retry_request(self._request, "/pay/unifiedorder", params)

            if response.get("return_code") == "SUCCESS" and response.get("result_code") == "SUCCESS":
                return ChannelResult(
                    success=True,
                    channel_order_no=response.get("prepay_id"),
                    qr_code_content=response.get("code_url"),
                    qr_code=response.get("code_url"),
                    raw_response=response,
                )
            else:
                return ChannelResult(
                    success=False,
                    error_code=response.get("err_code"),
                    error_message=response.get("err_code_des") or response.get("return_msg"),
                    raw_response=response,
                )
        except Exception as e:
            logger.error(f"WeChat create payment failed: {str(e)}")
            raise ChannelError("wechat", f"Create payment failed: {str(e)}") from e

    async def query_payment(self, order: Order) -> ChannelResult:
        try:
            params = {
                "appid": self.config.app_id or "MOCK_APP_ID",
                "mch_id": self.config.mch_id or "MOCK_MCH_ID",
                "nonce_str": hashlib.md5(str(time.time()).encode()).hexdigest(),
                "out_trade_no": order.order_no,
                "transaction_id": order.channel_order_no,
            }

            response = await self._retry_request(self._request, "/pay/orderquery", params)

            if response.get("return_code") == "SUCCESS" and response.get("result_code") == "SUCCESS":
                return ChannelResult(
                    success=True,
                    channel_order_no=response.get("transaction_id"),
                    raw_response=response,
                )
            else:
                return ChannelResult(
                    success=False,
                    error_code=response.get("err_code"),
                    error_message=response.get("err_code_des") or response.get("return_msg"),
                    raw_response=response,
                )
        except Exception as e:
            logger.error(f"WeChat query payment failed: {str(e)}")
            raise ChannelError("wechat", f"Query payment failed: {str(e)}") from e

    async def verify_callback(self, data: Union[dict[str, Any], str]) -> bool:
        try:
            if isinstance(data, str):
                data = self._xml_to_dict(data)

            if not self._verify_sign(data.copy()):
                raise ChannelSignatureError("wechat")
            return True
        except ChannelSignatureError:
            raise
        except Exception as e:
            logger.error(f"WeChat callback verification failed: {str(e)}")
            raise ChannelSignatureError("wechat") from e

    def parse_callback_data(self, data: Union[dict[str, Any], str]) -> CallbackData:
        if isinstance(data, str):
            data = self._xml_to_dict(data)

        is_success = data.get("return_code") == "SUCCESS" and data.get("result_code") == "SUCCESS"

        paid_at_str = data.get("time_end")
        paid_at = None
        if paid_at_str:
            try:
                paid_at = datetime.strptime(paid_at_str, "%Y%m%d%H%M%S").isoformat()
            except ValueError:
                paid_at = paid_at_str

        return CallbackData(
            order_no=data.get("out_trade_no"),
            channel_order_no=data.get("transaction_id"),
            transaction_id=data.get("transaction_id"),
            amount=float(data.get("total_fee", 0)) / 100,
            payer_id=data.get("openid"),
            paid_at=paid_at,
            status="success" if is_success else "failed",
            raw_data=data,
        )

    def get_success_response(self) -> str:
        return self._dict_to_xml({
            "return_code": "SUCCESS",
            "return_msg": "OK",
        })

    def get_fail_response(self, message: str) -> str:
        return self._dict_to_xml({
            "return_code": "FAIL",
            "return_msg": message,
        })

    async def download_bill(self, bill_date: str) -> list[BillRecord]:
        try:
            params = {
                "appid": self.config.app_id or "MOCK_APP_ID",
                "mch_id": self.config.mch_id or "MOCK_MCH_ID",
                "nonce_str": hashlib.md5(f"{bill_date}{time.time()}".encode()).hexdigest(),
                "bill_date": bill_date.replace("-", ""),
                "bill_type": "ALL",
            }

            response = await self._retry_request(self._request, "/pay/downloadbill", params)

            if response.get("return_code") == "FAIL" and "No Bill Exist" in response.get("return_msg", ""):
                logger.info(f"WeChat no bill for date {bill_date}")
                return []

            if self.settings.is_testing or self.settings.is_development:
                return self._mock_bill_records(bill_date)

            return self._parse_wechat_bill_response(response)

        except Exception as e:
            if self.settings.is_testing or self.settings.is_development:
                return self._mock_bill_records(bill_date)
            logger.error(f"WeChat download bill failed: {str(e)}")
            raise ChannelError("wechat", f"Download bill failed: {str(e)}") from e

    def _parse_wechat_bill_response(self, data: dict[str, Any]) -> list[BillRecord]:
        records: list[BillRecord] = []
        raw_content = data.get("data", "")
        if not raw_content:
            return records

        lines = raw_content.strip().split("\n")
        for line in lines[1:]:
            fields = line.strip().split(",")
            if len(fields) < 15:
                continue
            trade_state = fields[9].strip()
            if trade_state != "SUCCESS":
                continue
            records.append(BillRecord(
                channel_order_no=fields[6].strip(),
                order_no=fields[10].strip(),
                amount=float(fields[12].strip()) / 100,
                status="success",
                paid_at=fields[4].strip() if len(fields) > 4 else None,
                payer_id=fields[7].strip() if len(fields) > 7 else None,
                raw_data={"source": "wechat_bill", "trade_state": trade_state},
            ))
        return records

    def _mock_bill_records(self, bill_date: str) -> list[BillRecord]:
        short_id = uuid.uuid4().hex[:8]
        return [
            BillRecord(
                channel_order_no=f"WX_BILL_{short_id}",
                order_no="",
                amount=50.00,
                status="success",
                paid_at=f"{bill_date} 10:30:00",
                raw_data={"source": "wechat_mock_bill"},
            ),
        ]
