"""Bounded, opt-in authorization for a single-instance educational archive."""
from __future__ import annotations

from collections import deque
import hashlib
import hmac
import re
import secrets
from threading import Lock
import time

from starlette.types import Scope

_TOKEN = re.compile(r"[0-9]{1,12}\.[A-Za-z0-9_-]{22}\.[0-9a-f]{64}\Z")


class SubmissionAccess:
    """Shared contributor code exchanged for a short-lived in-memory session token.

    Tokens are invalidated by process restart; no credential is stored in data files.
    Public reads bypass this guard. Rate limits are global per serving process.
    """

    def __init__(self, code: str, origin: str, *, ttl: int = 1800, clock=time.time):
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", code):
            raise ValueError("Submission code must be a random URL-safe secret, 32–128 characters")
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?", origin):
            raise ValueError("Submission origin must be the exact HTTPS origin")
        self._code_digest = hashlib.sha256(code.encode("ascii")).digest()
        self._signing_key = secrets.token_bytes(32)
        self.origin = origin
        self.ttl = ttl
        self.clock = clock
        self._lock = Lock()
        self._failures = deque()
        self._writes = deque()

    @staticmethod
    def _header(scope: Scope, name: bytes) -> bytes | None:
        values = [v for k, v in scope.get("headers", []) if k.lower() == name]
        return values[0] if len(values) == 1 else None

    def origin_allowed(self, scope: Scope) -> bool:
        values = [v for k, v in scope.get("headers", []) if k.lower() == b"origin"]
        return not values or values == [self.origin.encode("ascii")]

    def _sign(self, value: str) -> str:
        return hmac.new(self._signing_key, value.encode("ascii"), hashlib.sha256).hexdigest()

    def unlock(self, scope: Scope) -> tuple[int, dict]:
        if not self.origin_allowed(scope):
            return 403, {}
        raw = self._header(scope, b"x-submission-code") or b""
        correct = len(raw) <= 128 and hmac.compare_digest(
            hashlib.sha256(raw).digest(), self._code_digest)
        if not correct:
            with self._lock:
                now = self.clock()
                while self._failures and self._failures[0] <= now - 60:
                    self._failures.popleft()
                if len(self._failures) >= 10:
                    return 429, {}
                self._failures.append(now)
            return 403, {}
        # A correct high-entropy code is not locked out by anonymous attempts.
        payload = f"{int(self.clock()) + self.ttl}.{secrets.token_urlsafe(16)}"
        return 200, {"token": payload + "." + self._sign(payload), "expires_in": self.ttl}

    def authorized(self, scope: Scope) -> bool:
        if not self.origin_allowed(scope):
            return False
        raw = self._header(scope, b"authorization") or b""
        if len(raw) > 256 or not raw.startswith(b"Bearer "):
            return False
        try:
            token = raw[7:].decode("ascii")
        except UnicodeDecodeError:
            return False
        if not _TOKEN.fullmatch(token):
            return False
        expiry, nonce, signature = token.split(".")
        return (int(expiry) > self.clock()
                and hmac.compare_digest(signature, self._sign(expiry + "." + nonce)))

    def allow_write(self) -> bool:
        with self._lock:
            now = self.clock()
            while self._writes and self._writes[0] <= now - 60:
                self._writes.popleft()
            if len(self._writes) >= 12:
                return False
            self._writes.append(now)
            return True
