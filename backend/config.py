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

    # Dev mode shows sign-up codes and password-reset links on screen, so the app can be
    # tried without a mail server. Turn it off in production.
    DEV_MODE = _env_bool("GIKI_DEV_MODE", True)
    # Set to true when serving over HTTPS so the session cookie is Secure.
    COOKIE_SECURE = _env_bool("GIKI_COOKIE_SECURE", False)
    # Set to true only when the app sits behind exactly one reverse proxy (e.g. Caddy
    # in docker-compose) so it reads the real client IP / scheme from X-Forwarded-*.
    TRUST_PROXY = _env_bool("GIKI_TRUST_PROXY", False)

    # What an empty database is filled with on first start:
    #   true  -> the demo accounts, listings, chats and ratings (passwords are public in the
    #            README) plus the "Test Accounts" buttons on the sign-in page.
    #   false -> an empty marketplace with just the admin account below.
    SEED_DEMO = _env_bool("GIKI_SEED_DEMO", True)
    # The admin account created on first start. GIKI_ADMIN_PASSWORD is required when
    # SEED_DEMO is false; with demo data it defaults to the public demo password.
    ADMIN_EMAIL = os.environ.get("GIKI_ADMIN_EMAIL", "admin@giki.edu.pk").strip().lower()
    ADMIN_PASSWORD = os.environ.get("GIKI_ADMIN_PASSWORD") or None

    # Outgoing email (sign-up codes, password resets, reminders, new-message notices).
    # Without SMTP_HOST nothing is sent: each email is written to the app log instead.
    SMTP_HOST = os.environ.get("GIKI_SMTP_HOST", "").strip()
    SMTP_PORT = int(os.environ.get("GIKI_SMTP_PORT") or 587)
    SMTP_SECURITY = (os.environ.get("GIKI_SMTP_SECURITY") or "starttls").strip().lower()  # starttls | ssl | none
    SMTP_USER = os.environ.get("GIKI_SMTP_USER", "").strip()
    SMTP_PASSWORD = os.environ.get("GIKI_SMTP_PASSWORD", "")
    MAIL_FROM = os.environ.get("GIKI_MAIL_FROM", "").strip()      # defaults to SMTP_USER
    # The site's address, used for links in emails, e.g. https://market.example.com.
    # Required with SMTP_HOST: a link built from the request could be forged by the sender.
    PUBLIC_URL = os.environ.get("GIKI_PUBLIC_URL", "").strip().rstrip("/")

    CODE_MINUTES = 15             # sign-up code lifetime (FR-03)
    CODE_MAX_ATTEMPTS = 5
    CODE_RESEND_SECONDS = 60
    CODES_PER_DAY = 20            # per email address; limits guessing and inbox flooding

    ONLINE_MINUTES = 5            # seen this recently = has the app open, so no email (FR-40)
    EXPIRY_REMINDER_DAYS = 3      # FR-39
    REPEAT_OFFENDER_REPORTS = 3   # BR-07: this many upheld reports ...
    REPEAT_OFFENDER_DAYS = 180    # ... within this period
    DELETION_DUE_DAYS = 30        # NFR-25

    SESSION_COOKIE_NAME = "giki_session"
    SESSION_HOURS = 24            # "Remember me" unchecked
    REMEMBER_DAYS = 30            # "Remember me" checked
    RESET_CODE_MINUTES = 15       # password-reset code lifetime (FR-07)

    LOGIN_MAX_FAILURES = 5        # consecutive failed sign-ins that lock an account ... (FR-05)
    LOGIN_LOCK_MINUTES = 15       # ... for this long

    LISTING_DAYS = 30             # a listing expires this long after publication or renewal (BR-05)

    MAX_IMAGES = 5
    MAX_IMAGE_BYTES = 5 * 1024 * 1024
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024  # whole request
    IMAGE_MAX_SIDE = 1200

    SEED_ON_EMPTY = True


EMAIL_DOMAIN = "giki.edu.pk"

# The categories a new database starts with. After that, admins manage them (table `categories`).
DEFAULT_CATEGORIES = [
    ("Textbooks", "📚"), ("Electronics", "💻"), ("Furniture", "🪑"), ("Lab Components", "🔬"),
    ("Sports", "⚽"), ("Clothing", "👕"), ("Other", "📦"),
]
CONDITIONS = ["Brand New", "Like New", "Good", "Fair", "Used"]
CONDITION_HINTS = {
    "Brand New": "sealed / never used",
    "Like New": "barely used, no visible wear",
    "Good": "light wear, fully functional",
    "Fair": "noticeable wear but works fine",
    "Used": "heavy use, minor issues possible",
}
SPOTS = ["Library Entrance", "Academic Block", "Cafe", "Hostel C", "TUC", "Hostel H9", "Lab Block", "Sports Ground"]
# Public places suggested in the safety tip on listings and chats (SAF-02).
MEETING_POINTS = ["Library Entrance", "Academic Block", "Cafe", "TUC", "Sports Ground"]
DEPARTMENTS = ["CS", "EE", "ME", "CE", "CHE", "MGS", "SE", "Math"]
YEARS = [1, 2, 3, 4]
# The first two go to the top of the moderators' queue (SAF-03).
PRIORITY_REASONS = ["Prohibited item", "Unsafe item"]
REPORT_REASONS = PRIORITY_REASONS + ["Scam / Fake listing", "Inaccurate description", "Already sold",
                                     "Inappropriate content"]
USER_REPORT_REASONS = PRIORITY_REASONS + ["Abusive messages", "Scam or fraud", "Didn't show up", "Fake profile"]

# SAF-01, shown before a first listing, in the rules and on the help page.
PROHIBITED_ITEMS = ["Alcohol", "Drugs", "Weapons", "Stolen goods", "Counterfeit goods", "Pirated software",
                    "Exam papers", "Graded work", "Copied course material"]
# Titles of listings and wanted posts containing one of these are refused (BR-06). Deliberately
# short and specific: it stops the obvious cases and reports catch the rest. Think of campus
# titles before adding a word: "Beer & Johnston" is a mechanics textbook, "hash" a data structure.
PROHIBITED_TERMS = [
    "alcohol", "liquor", "whisky", "whiskey", "vodka",
    "drugs", "hashish", "charas", "marijuana", "cannabis", "weed", "cocaine", "heroin",
    "weapon", "weapons", "pistol", "revolver", "rifle", "handgun", "ammunition",
    "stolen", "counterfeit", "fake currency", "first copy", "pirated", "cracked software",
    "exam paper", "exam papers", "leaked paper", "leaked papers", "leaked exam",
    "graded work", "graded assignment", "graded assignments", "solved assignment", "solved assignments",
]

LIMITS = {
    "name": (2, 60),
    "bio": (0, 300),
    "password": (8, 128),
    "title": (3, 80),
    "description": (10, 2000),
    "price": (1, 10_000_000),
    "spot": (2, 40),
    "max_spots": 3,
    "message": (1, 2000),
    "comment": (0, 1000),
    "report_details": (0, 1000),
    "decision_note": (3, 300),
    "category": (2, 30),
    "clear_out_tag": (3, 40),
    "clear_out_days": 60,
    "wanted_title": (3, 80),
    "meetup_days_ahead": 60,
}
