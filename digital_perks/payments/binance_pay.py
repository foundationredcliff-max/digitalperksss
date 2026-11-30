import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
import uuid

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from digital_perks.config import Settings

BASE_URL = "https://bpay.binanceapi.com"
logger = logging.getLogger("digital_perks.binance_pay")
_certificate_cache: dict[str, str] = {}
_certificate_cache_at = 0.0
_certificate_refresh_at = 0.0
_certificate_lock = asyncio.Lock()


class BinancePay:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def configured(self) -> bool:
        return bool(
            self.settings.binance_pay_api_secret
            and self.settings.binance_pay_certificate_sn
        )

    def _headers(self, body: str) -> dict[str, str]:
        if not self.configured:
            raise RuntimeError("Binance Pay merchant credentials are not configured")
        timestamp = str(int(time.time() * 1000))
        nonce = uuid.uuid4().hex
        payload = f"{timestamp}\n{nonce}\n{body}\n"
        signature = hmac.new(
            self.settings.binance_pay_api_secret.encode(),
            payload.encode(),
            hashlib.sha512,
        ).hexdigest().upper()
        return {
            "Content-Type": "application/json",
            "BinancePay-Timestamp": timestamp,
            "BinancePay-Nonce": nonce,
            "BinancePay-Certificate-SN": self.settings.binance_pay_certificate_sn,
            "BinancePay-Signature": signature,
        }

    async def _request(self, path: str, payload: dict) -> dict:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                f"{BASE_URL}{path}",
                content=body,
                headers=self._headers(body),
            )
            response.raise_for_status()
            result = response.json()
        if result.get("status") != "SUCCESS":
            raise RuntimeError("Binance Pay request was not successful")
        return result

    async def create_order(self, merchant_trade_no: str, amount: str, description: str) -> dict:
        clean_description = description[:256]
        result = await self._request(
            "/binancepay/openapi/v3/order",
            {
                "env": {"terminalType": "WEB"},
                "merchantTradeNo": merchant_trade_no,
                "orderAmount": amount,
                "currency": "USDT",
                "goodsDetails": [
                    {
                        "goodsType": "02",
                        "goodsCategory": "Z000",
                        "referenceGoodsId": merchant_trade_no,
                        "goodsName": clean_description[:64],
                    }
                ],
                "description": clean_description,
                "supportPayCurrency": "USDT",
                "orderExpireTime": int(time.time() * 1000) + 30 * 60 * 1000,
                "webhookUrl": self.settings.binance_pay_webhook_url,
            },
        )
        data = result.get("data", {})
        if not data.get("checkoutUrl") or not data.get("prepayId"):
            raise RuntimeError("Binance Pay did not return a checkout URL and prepay ID")
        return data

    async def query_order(self, merchant_trade_no: str) -> dict:
        result = await self._request(
            "/binancepay/openapi/v2/order/query",
            {"merchantTradeNo": merchant_trade_no},
        )
        return result.get("data", {})

    async def _refresh_certificates(self, force: bool = False) -> None:
        global _certificate_cache, _certificate_cache_at, _certificate_refresh_at
        now = time.monotonic()
        if not force and now - _certificate_cache_at < 24 * 60 * 60:
            return
        if now - _certificate_refresh_at < 60:
            return
        async with _certificate_lock:
            now = time.monotonic()
            if not force and now - _certificate_cache_at < 24 * 60 * 60:
                return
            if now - _certificate_refresh_at < 60:
                return
            _certificate_refresh_at = now
            try:
                result = await self._request("/binancepay/openapi/certificates-new", {})
                entries = result.get("data", [])
                if isinstance(entries, list):
                    _certificate_cache = {
                        str(entry.get("certSerial", "")): str(entry.get("certPublic", ""))
                        for entry in entries
                        if entry.get("certSerial") and entry.get("certPublic")
                    }
                    _certificate_cache_at = now
            except Exception:
                logger.warning("Could not refresh Binance Pay webhook certificates")

    async def verify_webhook(
        self,
        body: bytes,
        timestamp: str,
        nonce: str,
        signature: str,
        certificate_serial: str = "",
        *,
        new_signature: bool = False,
    ) -> bool:
        if not valid_webhook_timestamp(timestamp):
            return False
        payload = f"{timestamp}\n{nonce}\n{body.decode()}\n".encode()
        public_key_pem = ""
        if new_signature:
            await self._refresh_certificates()
            public_key_pem = _certificate_cache.get(certificate_serial, "")
            if not public_key_pem and time.monotonic() - _certificate_refresh_at >= 60:
                await self._refresh_certificates(force=True)
                public_key_pem = _certificate_cache.get(certificate_serial, "")
        else:
            public_key_pem = self.settings.binance_pay_public_key
        if not public_key_pem:
            return False
        try:
            public_key = serialization.load_pem_public_key(
                public_key_pem.replace("\\n", "\n").encode()
            )
            public_key.verify(
                base64.b64decode(signature, validate=True),
                payload,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            return True
        except Exception:
            return False


def valid_webhook_timestamp(timestamp: str, now_ms: int | None = None) -> bool:
    try:
        event_time = int(timestamp)
    except ValueError:
        return False
    current = now_ms if now_ms is not None else int(time.time() * 1000)
    return abs(current - event_time) <= 5 * 60 * 1000
