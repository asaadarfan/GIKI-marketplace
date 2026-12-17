-- GIKI Marketplace database schema (SQLite).
-- All timestamps are UTC ISO-8601 strings: YYYY-MM-DDTHH:MM:SSZ

CREATE TABLE IF NOT EXISTS users (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  email          TEXT    NOT NULL UNIQUE COLLATE NOCASE,
  name           TEXT    NOT NULL,
  dept           TEXT    NOT NULL,
  year           INTEGER NOT NULL CHECK (year BETWEEN 1 AND 4),
  bio            TEXT    NOT NULL DEFAULT '',
  password_hash  TEXT    NOT NULL,
  role           TEXT    NOT NULL DEFAULT 'user'   CHECK (role IN ('user', 'admin')),
  status         TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
  created_at     TEXT    NOT NULL,
  last_login_at  TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash  TEXT    PRIMARY KEY,           -- SHA-256 of the cookie value; raw token never stored
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at  TEXT    NOT NULL,
  expires_at  TEXT    NOT NULL,
  user_agent  TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS password_resets (
  token_hash  TEXT    PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at  TEXT    NOT NULL,
  expires_at  TEXT    NOT NULL,
  used_at     TEXT
);

CREATE TABLE IF NOT EXISTS listings (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  seller_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title           TEXT    NOT NULL,
  description     TEXT    NOT NULL DEFAULT '',
  price           INTEGER NOT NULL CHECK (price > 0),
  category        TEXT    NOT NULL,
  condition       TEXT    NOT NULL,
  icon            TEXT    NOT NULL DEFAULT '📦',
  spots           TEXT    NOT NULL DEFAULT '[]',   -- JSON array of meetup spot names
  status          TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'sold', 'removed')),
  duration_days   INTEGER NOT NULL DEFAULT 14,
  views           INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT    NOT NULL,
  updated_at      TEXT    NOT NULL,
  expires_at      TEXT    NOT NULL,                -- an 'active' listing past this is shown as expired
  sold_at         TEXT,
  removed_reason  TEXT
);
CREATE INDEX IF NOT EXISTS idx_listings_seller  ON listings(seller_id);
CREATE INDEX IF NOT EXISTS idx_listings_browse  ON listings(status, created_at);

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
  CHECK (buyer_id <> seller_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_conversation_listing_buyer ON conversations(listing_id, buyer_id);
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

CREATE TABLE IF NOT EXISTS reviews (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  seller_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  reviewer_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reviewer_name  TEXT    NOT NULL,                 -- snapshot shown on the review
  reviewer_dept  TEXT    NOT NULL,
  listing_id     INTEGER REFERENCES listings(id) ON DELETE SET NULL,
  product        TEXT    NOT NULL,
  stars          INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
  satisfaction   TEXT    NOT NULL DEFAULT '',
  comment        TEXT    NOT NULL DEFAULT '',
  created_at     TEXT    NOT NULL,
  updated_at     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_seller   ON reviews(seller_id);
CREATE INDEX IF NOT EXISTS idx_reviews_reviewer ON reviews(reviewer_id);

CREATE TABLE IF NOT EXISTS reports (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id       INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  reporter_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reason           TEXT    NOT NULL,
  details          TEXT    NOT NULL DEFAULT '',
  status           TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
  created_at       TEXT    NOT NULL,
  resolved_at      TEXT,
  resolved_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
  resolution_note  TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status, created_at);
