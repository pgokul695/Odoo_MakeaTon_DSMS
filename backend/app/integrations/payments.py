import hashlib
import hmac
from typing import Any, Protocol

import httpx

from app.core.config import settings


class PaymentGatewayError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class PaymentGateway(Protocol):
    provider_name: str
    mode: str

    def public_checkout_config(self) -> dict[str, Any]:
        ...

    def create_order(
        self,
        amount_paise: int,
        currency: str,
        receipt: str,
        notes: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        ...

    def fetch_payment(self, gateway_payment_id: str) -> dict[str, Any]:
        ...

    def verify_checkout_signature(
        self, gateway_order_id: str, gateway_payment_id: str, signature: str
    ) -> bool:
        ...

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        ...

    def create_refund(
        self, gateway_payment_id: str, amount_paise: int, notes: dict[str, str] | None = None
    ) -> dict[str, Any]:
        ...


class RazorpayGateway:
    """
    Official Razorpay REST API v1 client (Orders, Payments, Refunds, HMAC-SHA256
    Checkout & Webhook verification). Defaults to Test Mode and never exposes
    key_secret or webhook_secret to frontend clients.
    """

    provider_name = "razorpay"

    def __init__(
        self,
        key_id: str | None = None,
        key_secret: str | None = None,
        webhook_secret: str | None = None,
        mode: str | None = None,
        base_url: str = "https://api.razorpay.com/v1",
        client: httpx.Client | None = None,
    ) -> None:
        self.key_id = key_id if key_id is not None else settings.razorpay_key_id
        self.key_secret = (
            key_secret
            if key_secret is not None
            else settings.razorpay_key_secret.get_secret_value()
        )
        self.webhook_secret = (
            webhook_secret
            if webhook_secret is not None
            else settings.razorpay_webhook_secret.get_secret_value()
        )
        self.mode = mode or settings.razorpay_mode
        self.base_url = base_url.rstrip("/")
        self._client = client

    def public_checkout_config(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "mode": self.mode,
            "configured": bool(self.key_id and self.key_secret),
            "key_id": self.key_id if self.key_id else None,
        }

    def _require_credentials(self) -> None:
        if not self.key_id or not self.key_secret:
            raise PaymentGatewayError(
                "Razorpay credentials (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET) are not configured",
                status_code=503,
            )

    def _request(
        self, method: str, path: str, json_body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self._require_credentials()
        url = f"{self.base_url}{path}"
        auth = (self.key_id, self.key_secret)
        try:
            if self._client is not None:
                resp = self._client.request(
                    method, url, json=json_body, auth=auth, timeout=8.0
                )
            else:
                with httpx.Client(timeout=8.0) as c:
                    resp = c.request(method, url, json=json_body, auth=auth)
        except httpx.HTTPError as exc:
            raise PaymentGatewayError(f"Razorpay connection error: {exc}", 502) from exc

        if resp.status_code == 401:
            raise PaymentGatewayError(
                "Razorpay authentication failed (invalid key ID or secret)",
                status_code=401,
            )
        if resp.status_code >= 400:
            raise PaymentGatewayError(
                f"Razorpay API error ({resp.status_code}): {resp.text[:200]}",
                status_code=502,
            )
        return resp.json()

    def create_order(
        self,
        amount_paise: int,
        currency: str,
        receipt: str,
        notes: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/orders",
            {
                "amount": amount_paise,
                "currency": currency,
                "receipt": receipt[:40],
                "notes": notes or {},
            },
        )

    def fetch_payment(self, gateway_payment_id: str) -> dict[str, Any]:
        return self._request("GET", f"/payments/{gateway_payment_id}")

    def verify_checkout_signature(
        self, gateway_order_id: str, gateway_payment_id: str, signature: str
    ) -> bool:
        self._require_credentials()
        msg = f"{gateway_order_id}|{gateway_payment_id}".encode("utf-8")
        expected = hmac.new(
            self.key_secret.encode("utf-8"), msg, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        if not self.webhook_secret or not signature:
            return False
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def create_refund(
        self,
        gateway_payment_id: str,
        amount_paise: int,
        notes: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/payments/{gateway_payment_id}/refund",
            {"amount": amount_paise, "notes": notes or {}},
        )


_gateway_override: PaymentGateway | None = None


def set_payment_gateway_for_test(gw: PaymentGateway | None) -> None:
    global _gateway_override
    _gateway_override = gw


def get_payment_gateway() -> PaymentGateway:
    if _gateway_override is not None:
        return _gateway_override
    return RazorpayGateway()
