"""Small helpers shared by all routes: time, errors, request parsing, validation."""
import re
from datetime import datetime, timedelta, timezone

from flask import request

from .config import PROHIBITED_TERMS

ISO_FMT = "%Y-%m-%dT%H:%M:%SZ"
PAKISTAN = timezone(timedelta(hours=5))


def utcnow():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime(ISO_FMT)


def now_iso():
    return iso(utcnow())


def parse_iso(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def iso_in(**delta):
    return iso(utcnow() + timedelta(**delta))


def pk_date(value=None):
    """The calendar date in Pakistan (YYYY-MM-DD) of an ISO timestamp, or today's."""
    dt = utcnow() if value is None else datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(PAKISTAN).strftime("%Y-%m-%d")


def parse_client_datetime(value):
    """Parse an ISO-8601 datetime sent by the browser (e.g. Date.toISOString()).

    Returns an aware UTC datetime, or None when the value is not a valid
    datetime that carries a timezone.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0)


class ApiError(Exception):
    """Raised anywhere in a request; rendered as {"error": ..., "fields": {...}, **extra}."""

    def __init__(self, status, message, fields=None, extra=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.fields = fields or {}
        self.extra = extra or {}


def json_body():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ApiError(400, "Request body must be a JSON object.")
    return data


class Validator:
    """Collects per-field errors so the client can highlight every bad field at once."""

    def __init__(self, data):
        self.data = data
        self.errors = {}
        self.clean = {}

    def _raw(self, field):
        return self.data.get(field)

    def error(self, field, message):
        self.errors.setdefault(field, message)

    def string(self, field, label, min_len=0, max_len=1000, required=True, multiline=False):
        raw = self._raw(field)
        if raw is None:
            raw = ""
        if not isinstance(raw, str):
            self.error(field, f"{label} must be text.")
            return None
        value = raw.strip()
        if not multiline:
            value = re.sub(r"\s+", " ", value)
        # Drop control characters except newlines/tabs in multiline text.
        value = "".join(ch for ch in value if ch >= " " or (multiline and ch in "\n\t"))
        if not value:
            if required:
                self.error(field, f"{label} is required.")
                return None
            self.clean[field] = ""
            return ""
        if len(value) < min_len:
            self.error(field, f"{label} must be at least {min_len} characters.")
            return None
        if len(value) > max_len:
            self.error(field, f"{label} must be at most {max_len} characters.")
            return None
        self.clean[field] = value
        return value

    def integer(self, field, label, min_value=None, max_value=None, required=True):
        raw = self._raw(field)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if required:
                self.error(field, f"{label} is required.")
            return None
        if isinstance(raw, bool):
            self.error(field, f"{label} must be a whole number.")
            return None
        try:
            if isinstance(raw, float):
                if not raw.is_integer():
                    raise ValueError
                value = int(raw)
            else:
                value = int(str(raw).strip())
        except (TypeError, ValueError):
            self.error(field, f"{label} must be a whole number.")
            return None
        if min_value is not None and value < min_value:
            self.error(field, f"{label} must be at least {min_value:,}.")
            return None
        if max_value is not None and value > max_value:
            self.error(field, f"{label} must be at most {max_value:,}.")
            return None
        self.clean[field] = value
        return value

    def choice(self, field, label, options, required=True):
        raw = self._raw(field)
        if raw is None or raw == "":
            if required:
                self.error(field, f"Please select a {label.lower()}.")
                return None
            self.clean[field] = ""
            return ""
        # Accept "3" for 3 when options are ints.
        for option in options:
            if raw == option or (isinstance(option, int) and str(raw).strip() == str(option)):
                self.clean[field] = option
                return option
        self.error(field, f"Invalid {label.lower()}.")
        return None

    def check(self, message="Please fix the highlighted fields."):
        if self.errors:
            raise ApiError(400, next(iter(self.errors.values())) if len(self.errors) == 1 else message,
                           self.errors)
        return self.clean


def check_not_prohibited(v, field):
    """Refuse an obviously prohibited item by its title (BR-06)."""
    title = v.clean.get(field)
    if not title:
        return
    for term in PROHIBITED_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", title, re.IGNORECASE):
            v.error(field, f"\u201c{term}\u201d looks like a prohibited item, which can't be traded here. "
                           "See the list on the Help & Safety page.")
            return


def like_pattern(text):
    """Escape a user string for use inside LIKE ... ESCAPE '\\'."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def initials(name):
    parts = [p for p in re.split(r"\s+", name or "") if p]
    letters = "".join(p[0] for p in parts if p[0].isalpha())
    return (letters[:2] or "?").upper()
