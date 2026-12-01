"""Encryption for integration tokens (Fernet: AES-128-CBC + HMAC). The key comes from Secrets Manager in AWS."""

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings


def _fernet() -> Fernet:
    s = get_settings()
    key = s.integrations_encryption_key
    if not key:
        if s.is_production:
            raise RuntimeError("INTEGRATIONS_ENCRYPTION_KEY is required in production")
        # Dev/test only: derive a stable key from the JWT secret.
        key = base64.urlsafe_b64encode(hashlib.sha256(b"integrations:" + s.jwt_secret.encode()).digest()).decode()
    return Fernet(key.encode())


def seal(data: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def unseal(token: str) -> dict[str, Any]:
    try:
        out: dict[str, Any] = json.loads(_fernet().decrypt(token.encode()))
        return out
    except InvalidToken as exc:
        raise ValueError("integration credentials cannot be decrypted") from exc
