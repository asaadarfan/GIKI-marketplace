"""SQLite connection handling, schema creation, upgrades and seeding."""
import os
import re
import sqlite3

from flask import current_app, g

from .config import DEFAULT_CATEGORIES

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
# Stored in the database file (PRAGMA user_version). Raise it and add a step to _migrate()
# whenever an existing table in schema.sql changes.
SCHEMA_VERSION = 3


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
    """Create or upgrade the schema (and seed an empty database)."""
    path = app.config["DB_PATH"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if reset and os.path.exists(path):
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(path + suffix):
                os.remove(path + suffix)
    with open(SCHEMA_PATH, encoding="utf-8") as fh:
        schema = fh.read()
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        has_tables = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'users'").fetchone()
        if has_tables and version < SCHEMA_VERSION:
            _migrate(app, conn, path, schema, version)
        conn.executescript(schema)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
            conn.executemany("INSERT INTO categories (name, icon) VALUES (?, ?)", DEFAULT_CATEGORIES)
        conn.commit()
        empty = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        if empty and app.config.get("SEED_ON_EMPTY", True):
            _seed_empty_database(app, conn)
            conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------------ upgrades

def _create_sql(schema, table, name):
    """The CREATE TABLE statement of `table` from schema.sql, for a table called `name`."""
    body = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \(\n(.*?)\n\);", schema, re.S).group(1)
    return f"CREATE TABLE {name} (\n{body}\n)"


def _rebuild(conn, schema, table, select=None):
    """Give `table` its current definition, keeping its rows (SQLite can't alter a CHECK).

    `select` maps new column names to SQL expressions over the old row; columns that exist
    in both versions are copied as they are, and other new columns get their default.
    """
    select = select or {}
    sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()
    old = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    conn.execute(_create_sql(schema, table, f"{table}_new"))
    new = [r["name"] for r in conn.execute(f"PRAGMA table_info({table}_new)")]
    columns = [c for c in new if c in old or c in select]
    conn.execute(f"INSERT INTO {table}_new ({', '.join(columns)}) "
                 f"SELECT {', '.join(select.get(c, c) for c in columns)} FROM {table}")
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {table}_new RENAME TO {table}")
    if sequence:  # never hand out the id of a deleted row again
        conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (table,))
        conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (table, sequence["seq"]))


def _add_column(conn, table, column, definition):
    if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migrate(app, conn, path, schema, version):
    """Upgrade an older database in place, all or nothing, after saving a copy of it."""
    backup_path = f"{path}.before-v{SCHEMA_VERSION}"
    if not os.path.exists(backup_path):
        backup = sqlite3.connect(backup_path)
        try:
            conn.backup(backup)
        finally:
            backup.close()
    app.logger.warning("Upgrading the database to version %s (copy saved as %s)", SCHEMA_VERSION, backup_path)

    isolation, conn.isolation_level = conn.isolation_level, None
    conn.execute("PRAGMA foreign_keys = OFF")  # otherwise dropping a table deletes what refers to it
    try:
        conn.execute("BEGIN IMMEDIATE")
        if version < 2:
            _to_v2(app, conn, schema)
        _to_v3(conn, schema)
        broken = conn.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise RuntimeError(f"Database upgrade failed: {len(broken)} broken references.")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.isolation_level = isolation


def _to_v2(app, conn, schema):
    """Version 2: categories, clear-out sales, wanted posts, moderators, email notices."""
    for table in ("categories", "clear_out_sales", "wanted_posts"):
        conn.execute(_create_sql(schema, table, table))
    conn.executemany("INSERT INTO categories (name, icon) VALUES (?, ?)", DEFAULT_CATEGORIES)
    conn.execute("INSERT OR IGNORE INTO categories (name) SELECT DISTINCT category FROM listings")

    _rebuild(conn, schema, "users")
    # Read the listing a report is about before `listings` itself is rebuilt.
    _rebuild(conn, schema, "reports", {
        "listing_title": "(SELECT l.title FROM listings l WHERE l.id = listing_id)",
        "subject_user_id": "(SELECT l.seller_id FROM listings l WHERE l.id = listing_id)",
        "status": "CASE status WHEN 'resolved' THEN 'upheld' ELSE status END",
    })
    _rebuild(conn, schema, "listings")
    conn.execute("ALTER TABLE sessions ADD COLUMN last_seen_at TEXT")
    conn.execute("ALTER TABLE conversations ADD COLUMN buyer_notified INTEGER NOT NULL DEFAULT 0")
    conn.execute("ALTER TABLE conversations ADD COLUMN seller_notified INTEGER NOT NULL DEFAULT 0")
    conn.execute("ALTER TABLE conversations ADD COLUMN wanted_id INTEGER "
                 "REFERENCES wanted_posts(id) ON DELETE SET NULL")
    if app.config["SEED_DEMO"]:
        from .seed import LEGACY_DEMO_EMAILS
        conn.executemany("UPDATE users SET is_demo = 1 WHERE email = ?", [(e,) for e in LEGACY_DEMO_EMAILS])


def _to_v3(conn, schema):
    """Version 3: account lock, reset codes, negotiable prices, two-way ratings, fewer demo emails."""
    _add_column(conn, "users", "failed_logins", "INTEGER NOT NULL DEFAULT 0")
    _add_column(conn, "users", "locked_until", "TEXT")
    _add_column(conn, "listings", "negotiable", "INTEGER NOT NULL DEFAULT 0 CHECK (negotiable IN (0, 1))")
    conn.execute("UPDATE listings SET duration_days = 30")
    # Reset links become reset codes; a link that was still open simply stops working.
    conn.execute("DROP TABLE password_resets")
    conn.execute(_create_sql(schema, "password_resets", "password_resets"))

    # Reviews become ratings. If someone reviewed the same listing twice, the newest review is kept.
    conn.execute(_create_sql(schema, "ratings", "ratings"))
    conn.execute("CREATE UNIQUE INDEX ux_ratings_listing_rater ON ratings(listing_id, rater_id)")
    conn.execute(
        """INSERT OR IGNORE INTO ratings (id, listing_id, listing_title, rater_id, rater_name, rater_dept, ratee_id,
                                         ratee_role, score, comment, created_at)
           SELECT id, listing_id, product, reviewer_id, reviewer_name, reviewer_dept, seller_id, 'seller', stars,
                  comment, created_at FROM reviews ORDER BY updated_at DESC, id DESC""")
    conn.execute("DROP TABLE reviews")

    # Only one demo account keeps a real-looking address. The others move to a domain that can't
    # exist, so their owners can sign up, and nobody can sign in to them any more.
    from .seed import DEMO_DOMAIN, KEEP_DEMO_EMAILS
    rows = conn.execute("SELECT id, email FROM users WHERE is_demo = 1 AND role <> 'admin'").fetchall()
    for row in rows:
        email = row["email"].lower()
        if email in KEEP_DEMO_EMAILS or email.endswith("@" + DEMO_DOMAIN):
            continue
        new = f"{email.split('@')[0]}@{DEMO_DOMAIN}"
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (new,)).fetchone():
            new = f"{email.split('@')[0]}.{row['id']}@{DEMO_DOMAIN}"
        conn.execute("UPDATE users SET email = ?, password_hash = '!', role = 'user' WHERE id = ?", (new, row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))


# ------------------------------------------------------------------ first start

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
