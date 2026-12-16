"""SQLite connection handling, schema creation and seeding."""
import os
import sqlite3

from flask import current_app, g

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


def connect(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DB_PATH"])
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        # Anything not explicitly committed by a route is rolled back here.
        conn.close()


def init_db(app, reset=False):
    """Create the schema (and seed demo data into an empty database)."""
    path = app.config["DB_PATH"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if reset and os.path.exists(path):
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(path + suffix):
                os.remove(path + suffix)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            conn.executescript(fh.read())
        conn.commit()
        empty = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        if empty and app.config.get("SEED_ON_EMPTY", True):
            _seed_empty_database(app, conn)
            conn.commit()
    finally:
        conn.close()


def _seed_empty_database(app, conn):
    from .seed import ADMIN_PASSWORD as DEMO_ADMIN_PASSWORD
    from .seed import seed, seed_admin_only

    email = app.config["ADMIN_EMAIL"]
    password = app.config["ADMIN_PASSWORD"]
    if password is not None:
        # Same policy as sign-up (8+ characters, a letter and a digit).
        if not (8 <= len(password) <= 128 and any(c.isalpha() for c in password)
                and any(c.isdigit() for c in password)):
            raise RuntimeError("GIKI_ADMIN_PASSWORD must be 8-128 characters with at least one letter and one digit.")
    if "@" not in email:
        raise RuntimeError("GIKI_ADMIN_EMAIL must be an email address.")
    if app.config["SEED_DEMO"]:
        seed(conn, admin_email=email, admin_password=password or DEMO_ADMIN_PASSWORD)
    elif password is None:
        raise RuntimeError("GIKI_SEED_DEMO is false, so set GIKI_ADMIN_PASSWORD: it is the password of the "
                           "first admin account (" + email + ").")
    else:
        seed_admin_only(conn, email, password)


def init_app(app):
    app.teardown_appcontext(close_db)
