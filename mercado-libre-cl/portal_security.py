"""Sesiones privadas firmadas. No contiene credenciales del motor."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

COOKIE = "__Host-radar_session"
LIFETIME = 8 * 3600


def configured():
    return len(os.getenv("WEB_ACCESS_PASSWORD", "")) >= 16 and len(os.getenv("WEB_SESSION_SECRET", "")) >= 32


def password_ok(value):
    if not configured() or not isinstance(value, str) or len(value) > 512:
        return False
    digest = lambda s: hashlib.sha256(s.encode()).digest()
    return hmac.compare_digest(digest(value), digest(os.environ["WEB_ACCESS_PASSWORD"]))


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def signature(payload):
    return encode(hmac.new(os.environ["WEB_SESSION_SECRET"].encode(), payload.encode(), hashlib.sha256).digest())


def session(now=None):
    if not configured():
        raise ValueError("auth_not_configured")
    payload = encode(json.dumps({"exp": int(now if now is not None else time.time()) + LIFETIME,
                                 "nonce": secrets.token_urlsafe(16)}, separators=(",", ":")).encode())
    return payload + "." + signature(payload)


def valid_session(cookie_header, now=None):
    if not configured():
        return False
    try:
        cookies = SimpleCookie()
        cookies.load(cookie_header or "")
        payload, sig = cookies[COOKIE].value.split(".", 1)
        if not hmac.compare_digest(signature(payload), sig):
            return False
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return int(data["exp"]) > int(now if now is not None else time.time())
    except (KeyError, ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        return False


def cookie_value(token="", clear=False):
    return f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={0 if clear else LIFETIME}"


def same_origin(origin, host):
    if not origin or not host or any(c in host for c in "/\\@, "):
        return False
    try:
        u = urlsplit(origin)
        return u.scheme == "https" and u.netloc.lower() == host.lower() and not u.path and not u.query and not u.fragment
    except ValueError:
        return False
