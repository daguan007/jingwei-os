"""密码哈希与 JWT 签发/解析。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# HttpOnly Cookie 名称：浏览器用它承载令牌，避免 JS 可读取
ACCESS_COOKIE = "jingwei_access"


def sign_resource(*, theme: str, name: str, expires_at: int, secret: str) -> str:
    """为附件生成短时效 HMAC 签名。"""
    import hashlib
    import hmac

    message = f"{theme}\x1f{name}\x1f{expires_at}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_resource(
    *, theme: str, name: str, expires_at: int, signature: str, secret: str
) -> bool:
    import hmac
    import time

    if expires_at < int(time.time()):
        return False
    expected = sign_resource(
        theme=theme, name=name, expires_at=expires_at, secret=secret
    )
    return hmac.compare_digest(expected, signature)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except Exception:
        return False


def create_access_token(
    *,
    subject: str,
    role: str,
    username: str = "",
    token_version: int = 0,
    expires_delta: timedelta | None = None,
) -> tuple[str, str, int]:
    """返回 (token, jti, 有效期秒数)。jti 用于登出黑名单。

    ``username`` 仅用于访问日志展示，不参与鉴权；角色仍以数据库为准。
    """
    settings = get_settings()
    ttl = expires_delta or timedelta(minutes=settings.jwt_ttl_minutes)
    now = datetime.now(timezone.utc)
    jti = uuid.uuid4().hex
    payload = {
        "sub": subject,
        "role": role,
        "username": username,
        "jti": jti,
        "ver": token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, jti, int(ttl.total_seconds())


def decode_access_token(token: str) -> dict | None:
    settings = get_settings()
    try:
        return jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except JWTError:
        return None
