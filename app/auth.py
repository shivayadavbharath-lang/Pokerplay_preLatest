"""Server-side authentication primitives for POKERPLAY PREMIUM.

Tokens are HMAC-SHA256 signed and must only be issued after a trusted
server-side identity check. Never accept role claims from browser input.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Callable, Iterable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

ISSUER = "pokerplay-premium"
ALLOWED_ROLES = frozenset({"master_owner", "owner", "player"})
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str
    issued_at: int
    expires_at: int


def _secret() -> bytes:
    value = os.getenv("POKERPLAY_AUTH_SECRET", "")
    if len(value.encode("utf-8")) < 32:
        raise RuntimeError("POKERPLAY_AUTH_SECRET must contain at least 32 bytes")
    return value.encode("utf-8")


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_access_token(
    user_id: str,
    role: str,
    *,
    expires_in: int = 3600,
    now: int | None = None,
) -> str:
    """Issue a signed token after caller has authenticated the account."""
    subject = str(user_id).strip()
    if not subject or len(subject) > 128:
        raise ValueError("user_id must contain 1 to 128 characters")
    if role not in ALLOWED_ROLES:
        raise ValueError("unsupported role")
    if not 60 <= expires_in <= 86400:
        raise ValueError("expires_in must be between 60 and 86400 seconds")
    issued = int(time.time()) if now is None else int(now)
    payload = {
        "iss": ISSUER,
        "sub": subject,
        "role": role,
        "iat": issued,
        "exp": issued + expires_in,
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = _b64encode(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return body + "." + signature


def verify_access_token(token: str, *, now: int | None = None) -> Principal:
    try:
        body, supplied_signature = token.split(".", 1)
        expected = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64decode(supplied_signature)):
            raise ValueError("bad signature")
        payload = json.loads(_b64decode(body))
        issued = int(payload["iat"])
        expires = int(payload["exp"])
        current = int(time.time()) if now is None else int(now)
        if payload.get("iss") != ISSUER:
            raise ValueError("bad issuer")
        if payload.get("role") not in ALLOWED_ROLES:
            raise ValueError("bad role")
        if not isinstance(payload.get("sub"), str) or not payload["sub"]:
            raise ValueError("bad subject")
        if issued > current + 60 or expires <= current or expires <= issued:
            raise ValueError("expired or invalid time")
        return Principal(payload["sub"], payload["role"], issued, expires)
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_access_token(credentials.credentials)


def require_roles(*roles: str) -> Callable:
    allowed = frozenset(roles)
    if not allowed or not allowed.issubset(ALLOWED_ROLES):
        raise ValueError("require_roles needs one or more supported roles")

    async def dependency(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account does not have permission for this action",
            )
        return principal

    return dependency
