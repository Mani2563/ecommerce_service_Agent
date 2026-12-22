import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer_scheme = HTTPBearer(auto_error=False)
_TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 hours


def _signing_secret() -> bytes:
    raw = os.getenv("API_SECRET_KEY") or os.getenv("ADMIN_PASSWORD", "shopease-dev-secret")
    return hashlib.sha256(f"shopease-token:{raw}".encode("utf-8")).digest()


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(f"{data}{padding}".encode("ascii"))


def create_access_token(payload: dict[str, Any], ttl_seconds: int = _TOKEN_TTL_SECONDS) -> str:
    """Create a signed stateless bearer token (HMAC-SHA256)."""
    body = {
        **payload,
        "iat": int(time.time()),
        "exp": int(time.time()) + ttl_seconds,
    }
    encoded_body = _b64encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(_signing_secret(), encoded_body.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded_body}.{_b64encode(signature)}"


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify signature and expiry of a signed bearer token."""
    try:
        encoded_body, encoded_sig = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc

    expected_sig = hmac.new(_signing_secret(), encoded_body.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(_b64encode(expected_sig), encoded_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication signature.",
        )

    try:
        payload = json.loads(_b64decode(encoded_body).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
        ) from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )
    return payload


def get_token_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return decode_access_token(credentials.credentials)


def get_current_customer(payload: dict[str, Any] = Depends(get_token_payload)) -> dict[str, Any]:
    if payload.get("role") != "customer" or not payload.get("customer_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer authentication required.",
        )
    return {
        "customer_id": payload["customer_id"],
        "name": payload.get("name", "Customer"),
        "username": payload.get("username"),
        "email": payload.get("email"),
        "phone": payload.get("phone"),
        "default_address": payload.get("default_address"),
    }


def require_admin(payload: dict[str, Any] = Depends(get_token_payload)) -> dict[str, Any]:
    if payload.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin privileges required.",
        )
    return payload
