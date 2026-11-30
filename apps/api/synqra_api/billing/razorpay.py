"""Razorpay Orders API + webhook signature verification. A mock provider is used when keys are absent."""

import hashlib
import hmac
import secrets
from typing import Any

import httpx

from ..config import get_settings
from ..errors import APIError


def provider_name() -> str:
    s = get_settings()
    return "razorpay" if s.razorpay_key_id and s.razorpay_key_secret else "mock"


async def create_order(amount: int, currency: str, receipt: str, notes: dict[str, str]) -> str:
    s = get_settings()
    if provider_name() == "mock":
        return f"order_mock_{secrets.token_hex(8)}"
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(
                "https://api.razorpay.com/v1/orders",
                auth=(s.razorpay_key_id or "", s.razorpay_key_secret or ""),
                json={"amount": amount, "currency": currency, "receipt": receipt[:40], "notes": notes},
            )
    except httpx.HTTPError as exc:
        raise APIError(502, "payment_provider_error", "Payment provider unreachable") from exc
    if r.status_code >= 400:
        raise APIError(502, "payment_provider_error", "Payment provider rejected the order")
    return str(r.json()["id"])


def verify_webhook(body: bytes, signature: str | None) -> bool:
    secret = get_settings().razorpay_webhook_secret
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def extract_payment(event: dict[str, Any]) -> tuple[str, str, str] | None:
    """(event_type, order_id, payment_id) for successful payments, else None."""
    etype = str(event.get("event", ""))
    if etype not in ("payment.captured", "order.paid"):
        return None
    pay = event.get("payload", {}).get("payment", {}).get("entity", {})
    order_id, payment_id = pay.get("order_id"), pay.get("id")
    if not order_id or not payment_id:
        return None
    return etype, str(order_id), str(payment_id)
