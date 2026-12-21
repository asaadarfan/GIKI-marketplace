# GIKI Marketplace

A campus buy-and-sell marketplace for GIKI students. Students sign up with their
`@giki.edu.pk` email, post listings with photos, chat with sellers, set up meetups
on campus, rate each other after a sale and report bad listings. Moderators handle reports, and
admins manage users, categories and account deletions.

**Stack:** Python 3.10+ · Flask 3 · SQLite · Pillow · Waitress. The frontend is
plain HTML, CSS and JavaScript, served by the same Flask app.

---

## Quick start

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Then open **http://127.0.0.1:5000**.

The first run creates `instance/giki_marketplace.db` and fills it with demo data.

| Command | What it does |
|---|---|
| `python run.py` | Starts the server on 127.0.0.1:5000. It uses Waitress if installed. |
| `python run.py --port 8000 --host 0.0.0.0` | Uses a different port, or listens on the LAN. |
| `python run.py --reset-db` | Deletes the database and uploaded photos, then re-seeds the demo data. |
| `python run.py --dev` | Runs the Flask debug server with auto-reload. |

### Run with Docker

```bash
cp .env.example .env        # optional: set DOMAIN etc.
docker compose up -d --build
```

Then open **http://localhost**. The stack has two containers:
- **app**: the Flask app served by Waitress.
- **caddy**: the web server in front of it. It turns on HTTPS automatically once `DOMAIN` is set in `.env`.

The database and uploaded photos are kept in the `app_data` volume, so they survive restarts and rebuilds. To delete everything and start fresh, run `docker compose down -v`.

### Demo accounts

| Email | Password | Notes |
|---|---|---|
| `asaad.arfan@giki.edu.pk` | `GIKI@2024` | The demo student. Has chats (one unread), a sold charger to rate, and ratings. |
| `admin@giki.edu.pk` | `Admin@2024` | Administrator: can open the Admin page |

The login page has one-click buttons for both. They appear only when the server runs with
demo data (`GIKI_SEED_DEMO=true`, the default), and the admin button is hidden when
`GIKI_ADMIN_PASSWORD` is set.

The 12 sellers of the seeded listings use addresses at `demo.invalid`, a domain that can't
exist, and nobody can sign in to them. So no real student's address is taken by demo data,
and demo accounts never get email.

The seeded listings expire 30 days after the database is created, just like real
listings. Sellers can renew them, or you can run `--reset-db` to start over.

### Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `GIKI_DB_PATH` | `instance/giki_marketplace.db` | Location of the SQLite database file |
| `GIKI_UPLOAD_DIR` | `instance/uploads` | Where uploaded photos are stored |
| `GIKI_DEV_MODE` | `true` | Shows sign-up and password-reset codes on screen, so the app can be tried without email. Set to `false` in production. |
| `GIKI_SMTP_HOST` | *(empty)* | Mail server. While it is empty, emails are written to the app log instead of being sent. |
| `GIKI_SMTP_PORT` | `587` | Mail server port |
| `GIKI_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (usually port 465) or `none` |
| `GIKI_SMTP_USER` / `GIKI_SMTP_PASSWORD` | *(empty)* | Mail server sign-in |
| `GIKI_MAIL_FROM` | `GIKI_SMTP_USER` | Sender address |
| `GIKI_PUBLIC_URL` | *(empty)* | The site's address, for links in emails. Required with `GIKI_SMTP_HOST`. |
| `GIKI_COOKIE_SECURE` | `false` | Set to `true` when serving over HTTPS |
| `GIKI_SEED_DEMO` | `true` | What an empty database starts with. `true`: the demo data above. `false`: only the admin account (use this in production). |
| `GIKI_ADMIN_EMAIL` | `admin@giki.edu.pk` | The admin account created on first start |
| `GIKI_ADMIN_PASSWORD` | *(empty)* | That admin's password. Required when `GIKI_SEED_DEMO=false`. With demo data it defaults to `Admin@2024`. |
| `GIKI_TRUST_PROXY` | `false` | Set to `true` behind exactly one reverse proxy, as in Docker Compose, so the app sees each visitor's real IP address and https |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Defaults for `run.py` |

The first-start settings take effect only when the database is empty.

---

## Features

**Accounts**
- Sign-up is limited to `@giki.edu.pk` emails and requires accepting the privacy notice and marketplace rules.
- The account is created only after the 6-digit code emailed to that address is entered. A code works once, for 15 minutes and 5 attempts; a new one can be requested after 60 seconds.
- Passwords must be 8–128 characters and contain at least one letter and one digit.
- Sign-in has "Remember me": a 30-day session when checked, otherwise 24 hours, ending when the browser closes.
- After 5 wrong passwords in a row, password sign-in to that account is locked for 15 minutes, even with the right password. The message says how long, and offers a password reset, which ends the lock. An email without an account gets the same answer.
- Forgot password: we email a 6-digit code. It works once, for 15 minutes and 5 attempts, and only the newest code works. Using it signs out every session for that account.
- Account Settings:
  - edit name, department, year, bio and phone number
  - choose whether other students can see the phone number (off by default)
  - change password (this signs out your other devices)
  - "Sign out other devices"
  - request account deletion. You get a reference, and an admin completes the request within 30 days: profile, contact details, listings and photos are removed, your messages and the ratings you gave stay as "Deleted user", and the ratings you received are deleted.

**Listings**
- Browse with:
  - search (multi-word, over title and description)
  - category pills
  - sort: newest, price low→high, price high→low
  - an "Available only" toggle
  - condition, a price range (min–max, inclusive) and a pickup spot
  - "Load more" paging

  The filters are kept in the URL, so you can bookmark or share a search.
- Create a listing in a 3-step wizard:
  - up to 5 JPEG or PNG photos, compressed in the browser and checked again on the server
  - category, condition, price and whether it's negotiable, and a description (required)
  - meetup spots, including custom ones
  - a live preview

  The wizard auto-saves a draft in the browser.
- Edit a listing: keep, remove or add photos, and change any field.
- A listing is available, reserved, sold or expired, and a moderator can hide it.
  - Available ↔ Reserved, and either one → Sold. Sold is final.
  - A listing stays up for 30 days. Renewing gives another 30 days from that day: after it expires, or in its last week.
  - Expired listings are hidden from browsing until the owner renews them.
  - The seller gets one email 3 days before a listing expires.
- Clear-out sales (`clear-outs.html`): group your own listings under one tag and pickup period.
- Wanted posts (`wanted.html`): ask for an item, with an optional highest price. Anyone who has it can message you. An empty search suggests posting one.
- Each listing shows its unique-viewer count, and the owner sees how many people have asked about it.
- Save (♥) listings to a Saved tab. Sold, expired and hidden ones stay there, marked as no longer available, until you remove them.
- Report a listing or a user. You get a reference, and can't report the same one twice while your report is open.

**Safety**
- The list of prohibited items is shown before your first listing and on `help.html` and `rules.html`, which work without signing in.
- Listing and wanted titles that name a prohibited item are refused.
- Every listing and every chat shows a tip with public meeting points on campus.
- The listing form warns against sharing a hostel room number or phone number.

**Messaging and meetups**
- One conversation per listing per buyer. The seller sees it only after the first message.
- Each conversation shows an unread count, and the nav bar shows a total unread badge.
- The open chat checks for new messages every 4 seconds; the conversation list every 15 seconds.
- Quick-reply chips help you start a chat.
- If the other person hasn't had the app open in the last 5 minutes, they get one email about the new message, without its text. The next one is sent only after they have read the chat.
- Either side can propose a meetup with a spot, date and time. The other side accepts or declines, and the proposer can withdraw. A new proposal replaces a pending one. Meetup changes appear in the chat as system messages.
- Works on phones: the list and the open chat are separate screens, with a back button.

**Ratings and profiles**
- Once a listing is sold, its buyer and seller can rate each other, 1–5 stars and an optional comment, from their chat. Both must have written in it. Each of them rates the sale once, and a rating can't be changed. An admin can delete an abusive one.
- Your own profile has three tabs:
  - My Listings, filterable by state
  - Saved
  - Ratings
- Public profiles (`profile.html?id=N`) show a user's active listings and the ratings they've received, as a buyer or a seller.
- The seller's star rating appears on listing cards and detail pages.

**Moderation and administration (`admin.html`)**

Moderators and admins:
- Reports queue, with "Prohibited item" and "Unsafe item" first. Each report is upheld or dismissed once, with a reason. Upholding can also hide the listing.
- Reports about your own listing or account are not shown to you, and the server refuses a decision on them.
- Hide a listing with a reason (the owner sees it), or restore it to the state it had.
- Suspend an account with 3 upheld reports within 180 days.
- The dashboard shows totals and this week's figures (new users, new listings, sales since Monday 00:00 Pakistan time).

Admins only:
- Users: search, suspend or reactivate, and set the role (user, moderator, admin). Admins can't change their own role or status.
- Categories: add, rename, activate or deactivate. A deactivated category can't be chosen for new listings.
- Deletion requests: complete them, with the due date shown. Another admin has to complete an admin's own request.
- Audit trail: failed sign-ins, locks, refused access, and every moderation and administration action. Entries can't be changed and are kept for 12 months.

Private chats are shown only to the two people in them.

---

## Project structure

```
run.py                    Entry point (Waitress, or Flask in --dev)
requirements.txt          Runtime dependencies
requirements-dev.txt      Test dependencies (pytest, pytest-cov, pyflakes, playwright)
backend/
  __init__.py             App factory, /api/meta, CSRF check, security headers,
                          error handlers, static file serving
  config.py               Settings, limits and vocabularies (categories, spots, …)
  schema.sql              Database schema
  db.py                   SQLite connection per request, init, upgrades + seeding
  seed.py                 Demo users, listings, ratings, chats, a report, …
  auth.py                 Password hashing, sessions, login/staff/admin_required,
                          sign-in lock
  mailer.py               Outgoing email (outbox, SMTP, retries)
  jobs.py                 Background thread: sends email, expiry reminders, clean-up
  moderation.py           Repeat offenders, suspension, erasing an account
  audit.py                Writes the audit trail
  images.py               Photo validation and re-encoding (Pillow)
  queries.py              Shared listing/user SQL and JSON shaping
  utils.py                Errors, input validation, time helpers
  routes/
    auth.py               /api/auth/*
    users.py              /api/users/*, /api/me/*
    listings.py           /api/listings/*
    clearouts.py          /api/clear-outs/*
    wanted.py             /api/wanted/*
    messages.py           /api/conversations/*, /api/meetups/*
    ratings.py            /api/ratings/*
    admin.py              /api/admin/*
frontend/
  index.html  login.html  listing-detail.html  create-listing.html
  messages.html  profile.html  settings.html  admin.html
  clear-outs.html  wanted.html  help.html  rules.html
  reset-password.html  404.html
  css/styles.css          Shared styles (the original design, plus new components)
  css/login.css           Sign-in page styles
  js/common.js            The GIKI namespace: API client, escaping, nav, toasts,
                          modals, listing cards, rating and report dialogs
  js/listing-actions.js   Reserve / sold / renew / delete, shared by several pages
  js/pages/*.js           One script per page (info.js serves help and rules)
  images/                 Logo and seed listing photos
tests/                    pytest suite + browser end-to-end test
instance/                 (created at runtime, git-ignored) database + uploads
Dockerfile                Production image (Python 3.13 slim, non-root, health check)
docker-compose.yml        app + Caddy (HTTPS), used locally and on the server
docker-compose.override.yml  Local only: builds the image from this folder
Caddyfile                 Reverse proxy / automatic HTTPS settings
.env.example              Template for the .env settings file
.github/workflows/ci-cd.yml  CI/CD: test, build, push to ECR, deploy to EC2
deploy/
  AWS_SETUP.md            Step-by-step AWS setup guide
  ec2-user-data.sh        First-boot script for the EC2 server (installs Docker)
  ci-deploy.sh            Runs in GitHub Actions: sends the deploy to the server
  remote-deploy.sh        Runs on the server: pulls the new image and restarts
  aws/*.json              IAM policy + OIDC trust policy for GitHub deploys
```

---

## How it works

**Sessions.**
- Signing in sets an `HttpOnly`, `SameSite=Lax` cookie (`giki_session`) that holds a random token.
- The database stores only the SHA-256 hash of the token, so a leaked database can't be used to sign in as anyone.
- Signing out, changing your password, resetting your password, or being suspended deletes the relevant session rows.

**CSRF.** Every `POST`/`PUT`/`PATCH`/`DELETE` to `/api` must include the header
`X-Requested-With: fetch`. The frontend's `GIKI.api()` adds it automatically.
Cross-site forms can't set custom headers, so they are rejected.

**XSS.** All user-supplied text is escaped with `GIKI.esc()` before it goes into HTML.

**Passwords.**
- Hashed with Werkzeug's scrypt.
- Signing in with an email that doesn't exist takes as long as a wrong password, so attackers can't tell which emails have accounts.

**Photos.**
- Every upload is opened with Pillow.
- Files that aren't images, or are larger than 40 megapixels, are rejected.
- The photo is rotated upright, stripped of EXIF data (such as GPS location), resized to at most 1200 px and saved as JPEG under a random name in `instance/uploads/`.

**Email.**
- Routes put emails in the `outbox` table, in the same transaction as the change they belong to. A background thread sends them and retries failures, so a slow mail server never delays a request.
- Without `GIKI_SMTP_HOST`, each email is written to the app log as `EMAIL NOT SENT …`. An admin with access to the server can read a sign-up or reset code there.
- The answer to "Forgot password" is the same whether or not the email has an account.

**Database upgrades.** On start, a database from an older version is upgraded in one
transaction. A copy of the old one is saved next to it as `giki_marketplace.db.before-v3`
(`before-v2` from the previous upgrade). Delete those copies once everything works, because
they contain personal data. Upgrading to version 3:
- turns reviews into ratings (the newest one if someone reviewed the same sale twice)
- moves the old demo people, except `asaad.arfan@giki.edu.pk` and the admin, to `@demo.invalid` addresses that can't sign in, so their real owners can sign up
- ends open reset links (codes are used now), and sets every listing's term to 30 days, keeping its current end date

**Sign-in lock.** For an existing account, failed sign-ins and the lock are stored on the
account. For an email without an account, the same limit is kept in memory, per server
process; if you run several processes, use a shared store such as Redis for that part.

---

## API reference

All endpoints return JSON. Errors look like this:

```json
{ "error": "message", "fields": { "field": "message" } }
```

The `fields` object is present only for validation errors. Status codes:
- `401`: not signed in
- `403`: not allowed
- `404`: not found
- `409`: conflict
- `413`: upload too large
- `429`: too many sign-in attempts

| Method & path | Auth | Description |
|---|---|---|
| `GET /api/meta` | – | Categories, conditions, spots, prohibited items, departments, limits, … |
| `GET /api/health` | – | Health check |
| `POST /api/auth/register` | – | `{name, email, password, dept, year, accept_terms}` → emails a code, returns `verification_id` |
| `POST /api/auth/verify` | – | `{verification_id, code}` → creates the account (doesn't sign in) |
| `POST /api/auth/resend` | – | `{verification_id}` → emails a new code |
| `POST /api/auth/login` | – | `{email, password, remember}`. `403` with a `verification_id` if the email isn't verified yet. |
| `POST /api/auth/logout` | – | Ends the current session |
| `GET /api/auth/me` | – | The current user, or `{user: null}` |
| `POST /api/auth/forgot` | – | `{email}` → emails a 6-digit code, returns a `reset_id` (see above) |
| `POST /api/auth/reset` | – | `{reset_id, code, password, confirm_password?}` |
| `GET /api/users/<id>` | – | Public profile and stats |
| `GET /api/users/<id>/listings` | – | Public listings. The owner sees all states. |
| `GET /api/users/<id>/ratings` | – | Ratings the user has received, and the average |
| `POST /api/users/<id>/report` | user | `{reason, details}` → `reference` |
| `PATCH /api/me` | user | Update `name`, `dept`, `year`, `bio`, `phone`, `phone_visible` |
| `POST /api/me/password` | user | `{current_password, new_password}` |
| `POST /api/me/logout-others` | user | Signs out your other sessions |
| `POST /api/me/deletion-request` | user | `{password}` → `reference` |
| `GET /api/me/saved` | user | Saved listings, with those no longer available marked |
| `GET /api/me/unread` | user | Unread message count |
| `GET /api/listings` | – | `q, category, available, condition, min_price, max_price, spot, sort, page, per_page` |
| `GET /api/listings/<id>` | – | Listing detail (records a view) |
| `POST /api/listings` | user | multipart: fields + `images`; `prohibited_ack=true` for a first listing |
| `PUT /api/listings/<id>` | owner | multipart: fields + `keep_images` + new `images` |
| `POST /api/listings/<id>/reserve`, `/release`, `/sold` | owner | Change the availability |
| `POST /api/listings/<id>/renew` | owner | Another 30 days from now (available or expired listings) |
| `DELETE /api/listings/<id>` | owner | Delete the listing (moderators hide listings instead) |
| `POST` / `DELETE /api/listings/<id>/save` | user | Save or unsave |
| `POST /api/listings/<id>/report` | user | `{reason, details}` → `reference` |
| `GET /api/clear-outs` | user | Current sales, and your own |
| `POST /api/clear-outs` | user | `{tag, pickup_start, pickup_end, listing_ids}` |
| `GET` / `PUT` / `DELETE /api/clear-outs/<id>` | user / owner | One sale with its listings |
| `GET /api/wanted` | user | Open wanted posts, and your own |
| `POST /api/wanted` | user | `{title, max_price?}` |
| `POST /api/wanted/<id>/close` | author/moderator | Close a post |
| `GET /api/conversations` | user | Your conversations, with unread counts |
| `POST /api/conversations` | user | `{listing_id}` or `{wanted_id}`: starts or reuses a conversation |
| `GET /api/conversations/<id>` | participant | Messages, meetups and whether you can rate (marks them read) |
| `POST /api/conversations/<id>/messages` | participant | `{body}` |
| `POST /api/conversations/<id>/meetups` | participant | `{spot, meet_at}` (ISO time with timezone) |
| `POST /api/meetups/<id>/respond` | participant | `{action: accept, decline or cancel}` |
| `POST /api/ratings` | participant | `{conversation_id, score, comment?}`: rate the other person of a sold listing, once |
| `DELETE /api/ratings/<id>` | admin | Delete an abusive rating |
| `GET /api/admin/stats` | moderator | Dashboard numbers, totals and this week's |
| `GET /api/admin/reports?status=` | moderator | Reports queue (`open`, `upheld`, `dismissed`, `all`) |
| `POST /api/admin/reports/<id>` | moderator | `{action: uphold or dismiss, note, hide_listing?}` |
| `GET /api/admin/listings?q=&state=` | moderator | All listings |
| `POST /api/admin/listings/<id>/remove` | moderator | `{reason}`: hide a listing |
| `POST /api/admin/listings/<id>/restore` | moderator | Restore a hidden listing |
| `POST /api/admin/users/<id>/suspend` | moderator | Suspend a repeat offender |
| `GET /api/admin/users?q=` | admin | Search users |
| `PATCH /api/admin/users/<id>` | admin | `{status?, role?}` |
| `GET` / `POST /api/admin/categories` | admin | List, or add `{name, icon?}` |
| `PATCH /api/admin/categories/<id>` | admin | `{name?, icon?, active?}` |
| `GET /api/admin/deletion-requests` | admin | Deletion queue |
| `POST /api/admin/deletion-requests/<id>/complete` | admin | Erase the account |
| `GET /api/admin/audit?area=&outcome=&before=` | admin | Audit trail, 50 per page |

"moderator" means moderators and admins.

## Database

SQLite tables, defined in `backend/schema.sql`:

| Table | Holds |
|---|---|
| `users` | Accounts: name, email, password hash, department, year, bio, phone and its visibility, role (`user`/`moderator`/`admin`), status (`active`/`suspended`/`deleted`), failed sign-ins and lock |
| `pending_registrations` | Sign-ups waiting for their code (deleted after a day) |
| `sessions` | Hashed session tokens and their expiry |
| `password_resets` | Hashed single-use reset codes, with expiry and attempts |
| `categories` | Name, icon, active or not |
| `clear_out_sales` | Tag and pickup period of a clear-out sale |
| `wanted_posts` | Wanted requests, open or closed |
| `listings` | Title, category, condition, price, negotiable, description, meetup spots, status, expiry, view count, removal reason |
| `listing_images` | Photos of each listing, in order |
| `listing_views` | Unique viewers per listing |
| `saved_listings` | Users' saved listings |
| `conversations` | One per listing and buyer (or wanted post and seller), with read markers for each side |
| `messages` | Text, meetup and system messages |
| `meetups` | Proposed, accepted, declined and cancelled meetups |
| `ratings` | Buyer and seller ratings of a sold listing, one per person per listing (the rater's name is kept if the account is deleted) |
| `reports` | Listing and user reports and how they were decided. Kept when the listing is deleted. |
| `deletion_requests` | Account deletion requests and who completed them |
| `audit_events` | The audit trail. Triggers block changes, and deletion before 12 months. |
| `outbox` | Emails waiting to be sent |

Foreign keys are enforced. Deleting a listing cascades to the rows that depend on it.
A deleted account keeps an anonymous `users` row, so chats and reports stay readable.

When you change an existing table in `schema.sql`, raise `SCHEMA_VERSION` in `backend/db.py`
and add the upgrade to `_migrate()`.

---

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q                 # 191 tests (API + white-box unit tests), each on a fresh copy of the seeded DB
python -m pytest --cov --cov-report=html   # same, with line + branch coverage in htmlcov/
python tests/e2e_browser.py         # drives the real UI in Chrome (46 steps)
python tests/e2e_browser.py --show  # same, with the browser window visible
```

The browser test starts its own server on port 5099 with a temporary database,
so it never touches your data. It needs Google Chrome installed.

White-box testing (basis-path tests, coverage results and screenshots) is written up in
[`docs/white-box/WHITE_BOX_TESTING.md`](docs/white-box/WHITE_BOX_TESTING.md).
The suite covers 93.6% of the backend's statements and branches.

---

## CI/CD and deployment

[`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) runs on every push and pull request:

1. **Lint and unit tests:** pyflakes, then pytest with coverage; the build fails below 90% coverage.
2. **Browser end-to-end test:** `tests/e2e_browser.py` in headless Chrome.
3. **Build and smoke-test the image:** the Docker image is started in production mode and the
   pipeline checks that it is healthy, offers no demo logins and lets the admin sign in.
4. **On `main` only:** push the image to Amazon ECR, then deploy it to the EC2 server through
   AWS Systems Manager. The server stores no AWS keys or SSH keys.

Steps 1–3 work right away. Step 4 starts once AWS is set up. To set it up, follow
[`deploy/AWS_SETUP.md`](deploy/AWS_SETUP.md).

