-- GIKI Marketplace database schema (SQLite).
-- All timestamps are UTC ISO-8601 strings: YYYY-MM-DDTHH:MM:SSZ
-- Changing an existing table? Also add a migration in db.py: live databases are upgraded, not recreated.
-- "FR-…", "BR-…", "NFR-…" and "SAF-…" refer to the requirements in the project's SRS.

CREATE TABLE IF NOT EXISTS users (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT,
  email               TEXT    NOT NULL UNIQUE COLLATE NOCASE,
  name                TEXT    NOT NULL,
  dept                TEXT    NOT NULL,
  year                INTEGER CHECK (year BETWEEN 1 AND 4),   -- NULL only once the account is deleted
  bio                 TEXT    NOT NULL DEFAULT '',
  phone               TEXT,                                   -- optional (FR-27)
  phone_visible       INTEGER NOT NULL DEFAULT 0 CHECK (phone_visible IN (0, 1)),
  password_hash       TEXT    NOT NULL,
  role                TEXT    NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'moderator', 'admin')),
  -- 'deleted': an administrator completed the deletion request; the row holds no personal data (FR-29)
  status              TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'deleted')),
  is_demo             INTEGER NOT NULL DEFAULT 0,             -- seeded account: never gets real email
  created_at          TEXT    NOT NULL,
  last_login_at       TEXT,
  privacy_accepted_at TEXT,                                   -- privacy notice + rules (FR-43)
  prohibited_ack_at   TEXT,                                   -- saw the prohibited-items list (SAF-01)
  failed_logins       INTEGER NOT NULL DEFAULT 0,             -- consecutive wrong passwords (FR-05)
  locked_until        TEXT                                    -- password sign-in refused until then
);

-- Sign-ups waiting for their emailed code. A row becomes a users row only when the code is
-- entered (FR-02), so nobody can occupy an address they don't own.
CREATE TABLE IF NOT EXISTS pending_registrations (
  token_hash          TEXT    PRIMARY KEY,     -- ties the code to the browser that signed up
  email               TEXT    NOT NULL COLLATE NOCASE,
  name                TEXT    NOT NULL,
  dept                TEXT    NOT NULL,
  year                INTEGER NOT NULL,
  password_hash       TEXT    NOT NULL,
  privacy_accepted_at TEXT    NOT NULL,
  code_hash           TEXT    NOT NULL,
  code_sent_at        TEXT    NOT NULL,
  code_expires_at     TEXT    NOT NULL,        -- 15 minutes after sending (FR-03)
  attempts            INTEGER NOT NULL DEFAULT 0,
  codes_sent          INTEGER NOT NULL DEFAULT 1,
  created_at          TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pending_email ON pending_registrations(email);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash  TEXT    PRIMARY KEY,           -- SHA-256 of the cookie value; raw token never stored
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at  TEXT    NOT NULL,
  expires_at  TEXT    NOT NULL,
  user_agent  TEXT    NOT NULL DEFAULT '',
  last_seen_at TEXT                          -- "online" = seen in the last few minutes (FR-40)
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

-- Password resets with an emailed one-time code (FR-07). Only the newest one of a user is valid.
CREATE TABLE IF NOT EXISTS password_resets (
  token_hash  TEXT    PRIMARY KEY,               -- ties the code to the browser that asked for it
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  code_hash   TEXT    NOT NULL,
  created_at  TEXT    NOT NULL,
  expires_at  TEXT    NOT NULL,                  -- 15 minutes after sending
  attempts    INTEGER NOT NULL DEFAULT 0,
  used_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_password_resets_user ON password_resets(user_id, created_at);

-- Managed by administrators; deactivated instead of deleted (FR-30).
CREATE TABLE IF NOT EXISTS categories (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  name    TEXT    NOT NULL UNIQUE COLLATE NOCASE,
  icon    TEXT    NOT NULL DEFAULT '📦',
  active  INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

-- A seller's listings grouped under one tag and pickup period (FR-22).
CREATE TABLE IF NOT EXISTS clear_out_sales (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  seller_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tag           TEXT    NOT NULL,
  pickup_start  TEXT    NOT NULL,              -- calendar dates in Pakistan time: YYYY-MM-DD
  pickup_end    TEXT    NOT NULL,
  created_at    TEXT    NOT NULL,
  CHECK (pickup_end >= pickup_start)
);
CREATE INDEX IF NOT EXISTS idx_clear_outs_seller ON clear_out_sales(seller_id);

CREATE TABLE IF NOT EXISTS listings (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  seller_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title           TEXT    NOT NULL,
  description     TEXT    NOT NULL DEFAULT '',
  price           INTEGER NOT NULL CHECK (price > 0),
  negotiable      INTEGER NOT NULL DEFAULT 0 CHECK (negotiable IN (0, 1)),   -- FR-35
  category        TEXT    NOT NULL REFERENCES categories(name) ON UPDATE CASCADE,
  condition       TEXT    NOT NULL,
  icon            TEXT    NOT NULL DEFAULT '📦',
  spots           TEXT    NOT NULL DEFAULT '[]',   -- JSON array of pickup locations (FR-35)
  -- 'active' is shown as Available. Sold is final (BR-04). 'removed' = hidden by a moderator.
  status          TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'reserved', 'sold', 'removed')),
  status_before_removal TEXT,                      -- what a restore goes back to
  duration_days   INTEGER NOT NULL DEFAULT 30,
  views           INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT    NOT NULL,
  updated_at      TEXT    NOT NULL,
  expires_at      TEXT    NOT NULL,                -- an 'active' listing past this is shown as expired
  expiry_reminder_at TEXT,                         -- when the "expires soon" email was queued (FR-39)
  sold_at         TEXT,
  removed_reason  TEXT,
  clear_out_id    INTEGER REFERENCES clear_out_sales(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_listings_seller  ON listings(seller_id);
CREATE INDEX IF NOT EXISTS idx_listings_browse  ON listings(status, created_at);
CREATE INDEX IF NOT EXISTS idx_listings_clear_out ON listings(clear_out_id);

CREATE TABLE IF NOT EXISTS listing_images (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id  INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  url         TEXT    NOT NULL,
  position    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_images_listing ON listing_images(listing_id, position);

-- One row per (listing, viewer) so the view counter counts unique viewers.
CREATE TABLE IF NOT EXISTS listing_views (
  listing_id  INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  PRIMARY KEY (listing_id, user_id)
);

CREATE TABLE IF NOT EXISTS saved_listings (
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  listing_id  INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  created_at  TEXT    NOT NULL,
  PRIMARY KEY (user_id, listing_id)
);

-- "Looking for …" posts (FR-46).
CREATE TABLE IF NOT EXISTS wanted_posts (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title       TEXT    NOT NULL,
  max_price   INTEGER CHECK (max_price IS NULL OR max_price > 0),
  status      TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
  created_at  TEXT    NOT NULL,
  closed_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_wanted_status ON wanted_posts(status, created_at);

CREATE TABLE IF NOT EXISTS conversations (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id        INTEGER REFERENCES listings(id) ON DELETE SET NULL,
  listing_title     TEXT    NOT NULL,              -- snapshot, survives listing deletion
  listing_icon      TEXT    NOT NULL DEFAULT '📦',
  buyer_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  seller_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at        TEXT    NOT NULL,
  last_message_at   TEXT,
  buyer_last_read   INTEGER NOT NULL DEFAULT 0,    -- id of the last message the buyer has seen
  seller_last_read  INTEGER NOT NULL DEFAULT 0,
  buyer_notified    INTEGER NOT NULL DEFAULT 0,    -- id of the message last announced by email (FR-40)
  seller_notified   INTEGER NOT NULL DEFAULT 0,
  wanted_id         INTEGER REFERENCES wanted_posts(id) ON DELETE SET NULL,  -- chat about a wanted post
  CHECK (buyer_id <> seller_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_conversation_listing_buyer ON conversations(listing_id, buyer_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_conversation_wanted_seller ON conversations(wanted_id, seller_id);
CREATE INDEX IF NOT EXISTS idx_conversations_buyer  ON conversations(buyer_id);
CREATE INDEX IF NOT EXISTS idx_conversations_seller ON conversations(seller_id);

CREATE TABLE IF NOT EXISTS meetups (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id  INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  proposer_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  spot             TEXT    NOT NULL,
  meet_at          TEXT    NOT NULL,
  status           TEXT    NOT NULL DEFAULT 'proposed'
                   CHECK (status IN ('proposed', 'accepted', 'declined', 'cancelled')),
  created_at       TEXT    NOT NULL,
  responded_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_meetups_conversation ON meetups(conversation_id);

CREATE TABLE IF NOT EXISTS messages (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id  INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  sender_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind             TEXT    NOT NULL DEFAULT 'text' CHECK (kind IN ('text', 'meetup', 'system')),
  body             TEXT    NOT NULL,
  meetup_id        INTEGER REFERENCES meetups(id) ON DELETE CASCADE,
  created_at       TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);

-- The buyer and the seller of a sold listing rate each other once (FR-45). Rows imported from
-- the earlier reviews feature have no listing.
CREATE TABLE IF NOT EXISTS ratings (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id     INTEGER REFERENCES listings(id) ON DELETE SET NULL,
  listing_title  TEXT    NOT NULL,                 -- snapshot, survives listing deletion
  rater_id       INTEGER REFERENCES users(id) ON DELETE SET NULL,
  rater_name     TEXT    NOT NULL,                 -- snapshot shown with the rating
  rater_dept     TEXT    NOT NULL DEFAULT '',
  ratee_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ratee_role     TEXT    NOT NULL DEFAULT 'seller' CHECK (ratee_role IN ('seller', 'buyer')),
  score          INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
  comment        TEXT    NOT NULL DEFAULT '',
  created_at     TEXT    NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ratings_listing_rater ON ratings(listing_id, rater_id);
CREATE INDEX IF NOT EXISTS idx_ratings_ratee ON ratings(ratee_id);

-- Reports outlive the listing, so deleting a reported listing doesn't erase its history (BR-07).
CREATE TABLE IF NOT EXISTS reports (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  kind             TEXT    NOT NULL DEFAULT 'listing' CHECK (kind IN ('listing', 'user')),
  listing_id       INTEGER REFERENCES listings(id) ON DELETE SET NULL,
  listing_title    TEXT    NOT NULL DEFAULT '',
  subject_user_id  INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- the listing's seller or the reported user
  reporter_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reason           TEXT    NOT NULL,
  details          TEXT    NOT NULL DEFAULT '',
  status           TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'upheld', 'dismissed')),
  created_at       TEXT    NOT NULL,
  resolved_at      TEXT,
  resolved_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
  resolution_note  TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_reports_status  ON reports(status, created_at);
CREATE INDEX IF NOT EXISTS idx_reports_subject ON reports(subject_user_id, status);

-- Account-deletion requests, completed by an administrator (FR-28, FR-29).
CREATE TABLE IF NOT EXISTS deletion_requests (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  reference     TEXT    NOT NULL UNIQUE,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  state         TEXT    NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'completed')),
  submitted_at  TEXT    NOT NULL,
  completed_at  TEXT,
  completed_by  INTEGER REFERENCES users(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_deletion_pending ON deletion_requests(user_id) WHERE state = 'pending';

-- Security, moderation and administration history (FR-32, FR-33). It stores ids, never names,
-- emails or anything typed by a user, because rows can't be anonymised later.
CREATE TABLE IF NOT EXISTS audit_events (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at   TEXT    NOT NULL,
  actor_id     INTEGER,                          -- NULL: not signed in, or the system
  action       TEXT    NOT NULL,
  target_type  TEXT    NOT NULL DEFAULT '',
  target_id    INTEGER,
  outcome      TEXT    NOT NULL CHECK (outcome IN ('success', 'failure', 'refused')),
  details      TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_events(action, id);
-- Append-only, kept for 12 months (NFR-11): the database itself refuses changes and early deletes.
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_early_delete BEFORE DELETE ON audit_events
WHEN OLD.created_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-12 months')
BEGIN SELECT RAISE(ABORT, 'audit events are kept for 12 months'); END;

-- Emails waiting to be sent by the background worker (mailer.py); deleted once sent.
CREATE TABLE IF NOT EXISTS outbox (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  recipient        TEXT    NOT NULL,
  subject          TEXT    NOT NULL,
  body             TEXT    NOT NULL,
  created_at       TEXT    NOT NULL,
  next_attempt_at  TEXT    NOT NULL,
  expires_at       TEXT,                         -- pointless after this (e.g. an expired code)
  attempts         INTEGER NOT NULL DEFAULT 0
);
