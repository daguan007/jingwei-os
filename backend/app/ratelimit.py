"""slowapi 限流器：按 IP 计数，端点分别声明阈值。"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
