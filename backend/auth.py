"""Session-cookie authentication, password hashing and login throttling.

A session is a random 256-bit token stored in an HttpOnly cookie. Only its
SHA-256 hash is stored in the database, so a leaked database cannot be used to
hijack sessions. Sessions are revocable (logout, password change, suspension).
"""
import hashlib
import secrets
import threading
import time
from datetime import timedelta
from functools import wraps

from flask import current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import audit
from .db import get_db
from .utils import ApiError, iso, now_iso, utcnow

# A valid hash used when the email is unknown, so failed logins take the same
# time whether or not the account exists (no user enumeration via timing).
_DUMMY_HASH = generate_password_hash("not-a-real-password-dummy")


def hash_password(password):
    return generate_password_hash(password)


def verify_password(password_hash, password):
    return check_password_hash(password_hash or _DUMMY_HASH, password)


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token():
    return secrets.token_urlsafe(32)


# ---------------------------------------------------------------- sessions

def create_session(db, user_id, remember):
    token = new_token()
    cfg = current_app.config
    lifetime = timedelta(days=cfg["REMEMBER_DAYS"]) if remember else timedelta(hours=cfg["SESSION_HOURS"])
    db.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, user_agent, last_seen_at) "
        "VALUES (?,?,?,?,?,?)",
        (token_hash(token), user_id, now_iso(), iso(utcnow() + lifetime),
         (request.headers.get("User-Agent") or "")[:200], now_iso()),
    )
    # Opportunistic cleanup of expired sessions.
    db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),))
    return token, lifetime


def set_session_cookie(response, token, lifetime, remember):
    cfg = current_app.config
    response.set_cookie(
        cfg["SESSION_COOKIE_NAME"], token,
        max_age=int(lifetime.total_seconds()) if remember else None,
        httponly=True, samesite="Lax", secure=cfg["COOKIE_SECURE"], path="/",
    )


def clear_session_cookie(response):
    cfg = current_app.config
    response.delete_cookie(cfg["SESSION_COOKIE_NAME"], path="/", samesite="Lax",
                           secure=cfg["COOKIE_SECURE"], httponly=True)


def current_token():
    return request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])


def load_current_user():
    """before_request hook: put the signed-in user (a dict) or None in g.user."""
    g.user = None
    g.session_hash = None
    token = current_token()
    if not token or len(token) > 200:
        return
    th = token_hash(token)
    db = get_db()
    row = db.execute(
        """SELECT u.*, s.last_seen_at FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = ? AND s.expires_at > ? AND u.status = 'active'""",
        (th, now_iso()),
    ).fetchone()
    if row:
        g.user = dict(row)
        g.session_hash = th
        last_seen = g.user.pop("last_seen_at")
        if last_seen is None or last_seen <= iso(utcnow() - timedelta(seconds=60)):
            db.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now_iso(), th))
            db.commit()


def is_online(db, user_id):
    """True while the user has the app open (its pages call the API every 30 seconds)."""
    cutoff = iso(utcnow() - timedelta(minutes=current_app.config["ONLINE_MINUTES"]))
    return db.execute("SELECT 1 FROM sessions WHERE user_id = ? AND expires_at > ? AND last_seen_at > ?",
                      (user_id, now_iso(), cutoff)).fetchone() is not None


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("user") is None:
            raise ApiError(401, "Please sign in to continue.")
        return view(*args, **kwargs)
    return wrapper


def _role_required(roles, message):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.get("user") is None:
                raise ApiError(401, "Please sign in to continue.")
            if g.user["role"] not in roles:
                db = get_db()
                audit.record(db, "access.denied", outcome="refused", details=request.endpoint or "")
                db.commit()
                raise ApiError(403, message)
            return view(*args, **kwargs)
        return wrapper
    return decorator


admin_required = _role_required(("admin",), "Admins only.")
staff_required = _role_required(("moderator", "admin"), "Moderators only.")


def is_staff():
    return g.user["role"] in ("moderator", "admin")


# ---------------------------------------------------------- login throttle

def locked_error(seconds_left):
    minutes = max(1, int(seconds_left + 59) // 60)
    return ApiError(429, f"Too many failed sign-in attempts. Password sign-in is locked for {minutes} more "
                         f"minute{'s' if minutes != 1 else ''}. You can also reset your password.",
                    extra={"locked": True})


class LoginThrottle:
    """Failed sign-ins for emails that have no account, kept in memory.

    Accounts are locked in the database (FR-05). Unknown emails get the same treatment here, so
    the lock message doesn't tell an attacker which emails have accounts.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._failures = {}

    def _key(self, email):
        return (email or "").lower()

    def _recent(self, key, window):
        cutoff = time.monotonic() - window
        stamps = [t for t in self._failures.get(key, []) if t > cutoff]
        if stamps:
            self._failures[key] = stamps
        else:
            self._failures.pop(key, None)
        return stamps

    def check(self, email):
        cfg = current_app.config
        window = cfg["LOGIN_LOCK_MINUTES"] * 60
        with self._lock:
            stamps = self._recent(self._key(email), window)
            if len(stamps) >= cfg["LOGIN_MAX_FAILURES"]:
                raise locked_error(stamps[-1] + window - time.monotonic())

    def fail(self, email):
        """Count a failure. Returns True if it is the one that locks sign-in."""
        with self._lock:
            if len(self._failures) > 10_000:  # forget stale entries rather than grow without limit
                window = current_app.config["LOGIN_LOCK_MINUTES"] * 60
                for key in list(self._failures):
                    self._recent(key, window)
            stamps = self._failures.setdefault(self._key(email), [])
            stamps.append(time.monotonic())
            return len(stamps) == current_app.config["LOGIN_MAX_FAILURES"]

    def reset(self, email):
        with self._lock:
            self._failures.pop(self._key(email), None)
