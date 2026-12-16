"""Application configuration and the marketplace's fixed vocabularies.

Every value can be overridden with an environment variable (see README.md).
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")


def _env_bool(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    DB_PATH = os.environ.get("GIKI_DB_PATH", os.path.join(INSTANCE_DIR, "giki_marketplace.db"))
    UPLOAD_DIR = os.environ.get("GIKI_UPLOAD_DIR", os.path.join(INSTANCE_DIR, "uploads"))
    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

    # Dev mode returns the password-reset link in the API response (there is no
    # mail server). Turn it off in production and wire up real email instead.
    DEV_MODE = _env_bool("GIKI_DEV_MODE", True)
    # Set to true when serving over HTTPS so the session cookie is Secure.
    COOKIE_SECURE = _env_bool("GIKI_COOKIE_SECURE", False)
    # Set to true only when the app sits behind exactly one reverse proxy (e.g. Caddy
    # in docker-compose) so it reads the real client IP / scheme from X-Forwarded-*.
    TRUST_PROXY = _env_bool("GIKI_TRUST_PROXY", False)

    # What an empty database is filled with on first start:
    #   true  -> the demo accounts, listings, chats and reviews (passwords are public in the
    #            README) plus the "Test Accounts" buttons on the sign-in page.
    #   false -> an empty marketplace with just the admin account below.
    SEED_DEMO = _env_bool("GIKI_SEED_DEMO", True)
    # The admin account created on first start. GIKI_ADMIN_PASSWORD is required when
    # SEED_DEMO is false; with demo data it defaults to the public demo password.
    ADMIN_EMAIL = os.environ.get("GIKI_ADMIN_EMAIL", "admin@giki.edu.pk").strip().lower()
    ADMIN_PASSWORD = os.environ.get("GIKI_ADMIN_PASSWORD") or None

    SESSION_COOKIE_NAME = "giki_session"
    SESSION_HOURS = 24            # "Remember me" unchecked
    REMEMBER_DAYS = 30            # "Remember me" checked
    RESET_TOKEN_MINUTES = 60

    LOGIN_MAX_FAILURES = 10       # per email + IP ...
    LOGIN_WINDOW_SECONDS = 15 * 60  # ... within this window

    MAX_IMAGES = 5
    MAX_IMAGE_BYTES = 5 * 1024 * 1024
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024  # whole request
    IMAGE_MAX_SIDE = 1200

    SEED_ON_EMPTY = True


EMAIL_DOMAIN = "giki.edu.pk"

CATEGORIES = ["Textbooks", "Electronics", "Furniture", "Lab Components", "Sports", "Clothing", "Other"]
CATEGORY_ICONS = {
    "Textbooks": "📚", "Electronics": "💻", "Furniture": "🪑", "Lab Components": "🔬",
    "Sports": "⚽", "Clothing": "👕", "Other": "📦",
}
CONDITIONS = ["Brand New", "Like New", "Good", "Fair", "Used"]
CONDITION_HINTS = {
    "Brand New": "sealed / never used",
    "Like New": "barely used, no visible wear",
    "Good": "light wear, fully functional",
    "Fair": "noticeable wear but works fine",
    "Used": "heavy use, minor issues possible",
}
SPOTS = ["Library Entrance", "Academic Block", "Cafe", "Hostel C", "TUC", "Hostel H9", "Lab Block", "Sports Ground"]
DEPARTMENTS = ["CS", "EE", "ME", "CE", "CHE", "MGS", "SE", "Math"]
YEARS = [1, 2, 3, 4]
DURATIONS = [7, 14, 30]
SATISFACTION = ["Excellent", "Good", "Fair", "Poor", "Very Poor"]
REPORT_REASONS = ["Scam / Fake listing", "Inaccurate description", "Already sold", "Inappropriate content"]

LIMITS = {
    "name": (2, 60),
    "bio": (0, 300),
    "password": (8, 128),
    "title": (3, 80),
    "description": (0, 2000),
    "price": (1, 10_000_000),
    "spot": (2, 40),
    "max_spots": 3,
    "message": (1, 2000),
    "product": (2, 80),
    "comment": (0, 1000),
    "report_details": (0, 1000),
    "meetup_days_ahead": 60,
}
