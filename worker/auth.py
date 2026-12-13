"""JWT verification for the worker.

The worker trusts nothing: every request must carry a Bearer token issued by
Django, signed with the shared secret, unexpired, and carrying the scope the
endpoint requires. Each failure mode gets its own status code so it can be
tested precisely.
"""

import os

import jwt
from fastapi import Header, HTTPException


def _config():
    return {
        "secret": os.environ.get("JWT_SECRET", ""),
        "algorithm": os.environ.get("JWT_ALGORITHM", "HS256"),
        "issuer": os.environ.get("JWT_ISSUER", "approvaldesk-django"),
        "audience": os.environ.get("JWT_AUDIENCE", "approvaldesk-worker"),
    }


def decode_token(token):
    cfg = _config()
    if not cfg["secret"]:
        raise HTTPException(status_code=500, detail="worker JWT_SECRET is not configured")
    try:
        return jwt.decode(
            token,
            cfg["secret"],
            algorithms=[cfg["algorithm"]],
            audience=cfg["audience"],
            issuer=cfg["issuer"],
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="invalid token") from exc


def require_scope(scope):
    """Return a FastAPI dependency that enforces a single scope claim."""

    def dependency(authorization: str | None = Header(default=None)):
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="missing bearer token")
        token = authorization.split(" ", 1)[1].strip()
        payload = decode_token(token)
        scopes = set((payload.get("scope") or "").split())
        if scope not in scopes:
            raise HTTPException(status_code=403, detail=f"missing required scope: {scope}")
        return payload

    return dependency
