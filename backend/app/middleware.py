"""纯 ASGI 中间件：功能开关网关 + 资料访问日志。

采用 ASGI 而非 BaseHTTPMiddleware，原因是前者直接在同一 ``scope`` 上写入
``state``，下游的 FastAPI 依赖一定可读到 ``module_public``；后者会复制
scope 且响应处理在独立任务中，状态透传在不同 Starlette 版本下并不稳定。
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from typing import Any, Awaitable, Callable, MutableMapping

from starlette.requests import Request
from starlette.responses import JSONResponse

from .security import ACCESS_COOKIE
from .services.features import (
    FeatureService,
    decode_identity,
    extract_target,
)
from .services.security_config import SecurityConfigService

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]


class FeatureGateMiddleware:
    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]):
        self.app = app
        self.service = FeatureService.instance()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))

        # Cookie 鉴权下的基础 CSRF 防护：跨域写操作必须带同源 Origin
        method = str(scope.get("method", ""))
        request_obj = Request(scope)
        if (
            method in ("POST", "PUT", "PATCH", "DELETE")
            and ACCESS_COOKIE in request_obj.cookies
            and "authorization" not in request_obj.headers
        ):
            from urllib.parse import urlparse

            origin = request_obj.headers.get("origin")
            host = request_obj.headers.get("host")
            # 浏览器同源写操作通常带 Origin；缺少时回退到 Referer，
            # 避免部分客户端省略 Origin 导致 CSRF 校验被整体跳过。
            source = origin or request_obj.headers.get("referer") or ""
            if source and host and urlparse(source).netloc != host:
                response = JSONResponse({"error": "CSRF 校验失败"}, status_code=403)
                await response(scope, receive, send)
                return

        module_key = self.service.resolve(path)
        flag = self.service.get(module_key) if module_key else None
        state = scope.setdefault("state", {})
        state["module_key"] = module_key or ""
        state["module_public"] = bool(flag["public"]) if flag else False

        if flag is not None and not flag["visible"]:
            response = JSONResponse(
                {"error": "该功能模块当前未开放，请联系管理员"}, status_code=404
            )
            await response(scope, receive, send)
            return

        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", status_code))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if self.service.should_log(path, flag):
                try:
                    request = Request(scope)
                    user_id, username, is_anonymous = decode_identity(request)
                    client = scope.get("client") or ("", 0)
                    await asyncio.to_thread(
                        self.service.log_access,
                        module_key=module_key or "",
                        path=path[:500],
                        method=str(scope.get("method", "")),
                        status_code=status_code,
                        ip=str(client[0]) if client else "",
                        user_agent=request.headers.get("user-agent", ""),
                        target=extract_target(path, module_key or ""),
                        user_id=user_id,
                        username=username,
                        is_anonymous=is_anonymous,
                    )
                except Exception:
                    # 访问日志失败不得影响资料请求本身
                    pass


class RateLimitMiddleware:
    """按路径分桶的轻量限流（单进程内存计数）。

    对 slowapi 的补充：覆盖未单独装饰的 v1 读端点。
    分桶阈值与窗口由 security_settings 运行时配置，保存即生效。
    """

    RULES = (
        ("/file/", "rate_file"),
        ("/api/search", "rate_search"),
        ("/api/article", "rate_article"),
        ("/api/v1/graph", "rate_graph"),
        ("/api/v1/events", "rate_events"),
        ("/api/v1/persons", "rate_persons"),
        ("/api/v1/roster", "rate_roster"),
        ("/api/v1/review", "rate_review"),
        ("/api/v1/features", "rate_features"),
    )

    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]):
        self.app = app
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        config = SecurityConfigService.instance()
        bucket = next((name for name, _ in self.RULES if path.startswith(name)), None)
        if bucket is None:
            await self.app(scope, receive, send)
            return

        limit_key = next(value for name, value in self.RULES if name == bucket)
        limit = config.get_int(limit_key)
        window = float(config.get_int("rate_window_seconds"))
        client = scope.get("client") or ("", 0)
        key = (str(client[0]), bucket)
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            response = JSONResponse(
                {"code": 429, "message": "请求过于频繁，请稍后再试"}, status_code=429
            )
            await response(scope, receive, send)
            return
        hits.append(now)
        await self.app(scope, receive, send)


class SecurityMiddleware:
    """网络边界 + 下载熔断 + 反爬响应头。

    - IP 白名单（支持 CIDR）；仅在配置了 trusted_proxy_ips 时才采信 XFF；
    - 单 IP 一小时内的附件下载量超过阈值后临时封禁；
    - 全部响应加 X-Robots-Tag，阻止搜索引擎收录资料接口。
    """

    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]):
        self.app = app

    @staticmethod
    def _ip_allowed(ip: str, networks: list) -> bool:
        import ipaddress

        try:
            address = ipaddress.ip_address(ip)
            return any(address in net for net in networks)
        except ValueError:
            return False

    def _resolve_ip(self, scope: Scope) -> str:
        config = SecurityConfigService.instance()
        peer = str((scope.get("client") or ("", 0))[0])
        trusted = [
            ipaddress_network(x)
            for x in config.get_str("trusted_proxy_ips").split(",") if x.strip()
        ]
        if trusted and self._ip_allowed(peer, trusted):
            forwarded = Request(scope).headers.get("x-forwarded-for", "")
            first = forwarded.split(",")[0].strip()
            if first:
                return first
        return peer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        config = SecurityConfigService.instance()
        ip = self._resolve_ip(scope)
        now = time.monotonic()

        blocked_until = security_state.blocked.get(ip, 0)
        if blocked_until > now:
            response = JSONResponse(
                {"code": 403, "message": "请求过于频繁，已临时限制访问"}, status_code=403,
                headers={"X-Robots-Tag": "noindex, nofollow, noarchive"},
            )
            await response(scope, receive, send)
            return
        if blocked_until and blocked_until <= now:
            security_state.blocked.pop(ip, None)

        allow = [
            ipaddress_network(x)
            for x in config.get_str("allowed_client_ips").split(",") if x.strip()
        ]
        if allow and not self._ip_allowed(ip, allow):
            response = JSONResponse(
                {"code": 403, "message": "来源 IP 未授权"}, status_code=403,
                headers={"X-Robots-Tag": "noindex, nofollow, noarchive"},
            )
            await response(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        if path.startswith("/file/"):
            hits = security_state.downloads[ip]
            window = float(config.get_int("download_window_seconds"))
            while hits and now - hits[0] > window:
                hits.popleft()
            threshold = config.get_int("download_alert_threshold")
            if len(hits) >= threshold:
                security_state.blocked[ip] = now + config.get_int("download_block_minutes") * 60
                response = JSONResponse(
                    {"code": 429, "message": "附件下载过于频繁，已临时限制"}, status_code=429,
                    headers={"X-Robots-Tag": "noindex, nofollow, noarchive"},
                )
                await response(scope, receive, send)
                return
            hits.append(now)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                headers.append((b"x-robots-tag", b"noindex, nofollow, noarchive"))
            await send(message)

        await self.app(scope, receive, send_wrapper)


class SecurityState:
    def __init__(self) -> None:
        self.downloads: dict[str, deque[float]] = defaultdict(deque)
        self.blocked: dict[str, float] = {}


security_state = SecurityState()


def ipaddress_network(value: str):
    import ipaddress

    value = value.strip()
    return ipaddress.ip_network(value, strict=False)
