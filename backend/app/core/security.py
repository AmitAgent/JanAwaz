"""Hardening (Phase 7.4): startup checks, response headers, request size cap, per-address limits.

Nothing here decides who may see or send a complaint. That stays in the services.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings, get_settings

_DEV_SECRET = "dev-only-insecure-secret"


def production_problems(settings: Settings) -> list[str]:
    """Reasons this configuration is unsafe outside development. Empty means fine."""
    if settings.app_env == "development":
        return []
    problems: list[str] = []
    if settings.auth_secret == _DEV_SECRET or len(settings.auth_secret) < 32:
        problems.append("AUTH_SECRET must be a random value of 32+ characters")
    if settings.otp_sender == "console":
        problems.append("OTP_SENDER=console only works in development")
    if settings.otp_sender == "email" and not (settings.smtp_host and settings.email_from):
        problems.append("OTP_SENDER=email needs SMTP_HOST and EMAIL_FROM")
    if settings.email_sender == "console":
        problems.append("EMAIL_SENDER=console only works in development")
    if settings.ai_provider == "fake":
        problems.append("AI_PROVIDER=fake only works in development")
    if settings.speech_provider == "fake":
        problems.append("SPEECH_PROVIDER=fake only works in development")
    origins = settings.cors_origin_list
    if not origins or "*" in origins:
        problems.append("CORS_ORIGINS must list the real site address(es), not * or nothing")
    if any(o.startswith("http://") and "localhost" not in o for o in origins):
        problems.append("CORS_ORIGINS must use https outside development")
    if "postgres:postgres@" in settings.database_url or "janawaz:janawaz@" in settings.database_url:
        problems.append("DATABASE_URL still uses the example password")
    return problems


def check_startup(settings: Settings | None = None) -> None:
    """Refuse to start an unsafe production-like server. Development is never blocked."""
    problems = production_problems(settings or get_settings())
    if problems:
        raise RuntimeError("Unsafe configuration: " + "; ".join(problems))


API_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
    # This is a JSON API: it never needs to load or run anything.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class SecurityMiddleware:
    """Adds safe headers to every response and refuses oversized request bodies early."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int, hsts: bool) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None:
            try:
                too_big = int(declared) > self.max_body_bytes
            except ValueError:
                too_big = True
            if too_big:
                await self._reject(send, 413, b'{"detail":"Request body too large"}')
                return

        seen = 0
        over = False

        async def limited_receive() -> Message:
            nonlocal seen, over
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_body_bytes:
                    over = True
                    return {"type": "http.disconnect"}  # chunked upload past the cap: stop reading
            return message

        started = False
        replaced = False
        too_large = b'{"detail":"Request body too large"}'

        async def add_headers(message: Message) -> None:
            nonlocal started, replaced
            if over and message["type"] == "http.response.start":
                # The body was cut off at the cap: whatever the app made of it, the answer is 413.
                replaced = started = True
                await self._reject(send, 413, too_large)
                return
            if replaced:
                return  # drop the rest of the app's own response
            if message["type"] == "http.response.start":
                started = True
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                for name, value in API_HEADERS.items():
                    if name.lower().encode() not in present:
                        headers.append((name.lower().encode(), value.encode()))
                if self.hsts and b"strict-transport-security" not in present:
                    headers.append(
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                    )
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, limited_receive, add_headers)
        except Exception:
            if over and not started:  # the app choked on the cut-off body
                await self._reject(send, 413, too_large)
                return
            raise
        if over and not started:
            await self._reject(send, 413, too_large)

    async def _reject(self, send: Send, status: int, body: bytes) -> None:
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ]
        headers += [(k.lower().encode(), v.encode()) for k, v in API_HEADERS.items()]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})


class SlidingWindowLimiter:
    """Counts hits per key in a time window. Per process: with several workers each has its own
    count, so the real limit is (limit x workers). That is acceptable as a first line of defence
    against floods; the per-contact and per-user limits in the database still hold exactly."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, *, limit: int, window_seconds: int, now: float | None = None) -> int:
        """Record one hit. Returns 0 if allowed, else the seconds to wait."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return int(hits[0] + window_seconds - now) + 1
            hits.append(now)
            if len(self._hits) > 50_000:  # never grow without bound
                for k in [
                    k for k, v in self._hits.items() if not v or v[-1] <= now - window_seconds
                ]:
                    del self._hits[k]
            return 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


auth_limiter = SlidingWindowLimiter()


def client_ip(request: Request, settings: Settings | None = None) -> str:
    """The caller's address. X-Forwarded-For is believed only when TRUST_PROXY_HEADERS is on,
    and then only its last entry (the one our own proxy appended)."""
    settings = settings or get_settings()
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"


def limit_auth_by_address(request: Request) -> None:
    """FastAPI dependency: slow down floods of login requests from one address (SMS/email cost
    abuse and code guessing across many contacts)."""
    settings = get_settings()
    wait = auth_limiter.check(
        f"auth:{client_ip(request, settings)}",
        limit=settings.auth_ip_max_requests_per_minute,
        window_seconds=60,
    )
    if wait:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Try again later.",
            headers={"Retry-After": str(wait)},
        )
