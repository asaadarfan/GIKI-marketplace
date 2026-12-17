# GIKI Marketplace

A campus buy-and-sell marketplace for GIKI students. Students sign up with their
`@giki.edu.pk` email, post listings with photos, chat with sellers, set up meetups
on campus, review sellers and report bad listings. Admins moderate users,
listings and reports.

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
| `admin@giki.edu.pk` | `Admin@2024` | Administrator: can open the Admin page |
| `asaad.arfan@giki.edu.pk` | `GIKI@2024` | Has chats, including an unread one |
| `ajwa.aamir@giki.edu.pk` | `GIKI@2024` | Has a chat and has filed a report |
| `asfar.javed@giki.edu.pk`, `yousaf.rehman@giki.edu.pk` | `GIKI@2024` | Team accounts |
| `usman.tariq@giki.edu.pk`, `ali.rehman@giki.edu.pk`, … | `GIKI@2024` | The 12 sellers of the 12 seeded listings |

The login page has one-click demo buttons for Asaad, Ajwa and Admin. They appear only
when the server runs with demo data (`GIKI_SEED_DEMO=true`, the default). The Admin
button is hidden when `GIKI_ADMIN_PASSWORD` is set.

The seeded listings expire 30 days after the database is created, just like real
listings. Sellers can relist them, or you can run `--reset-db` to start over.

### Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `GIKI_DB_PATH` | `instance/giki_marketplace.db` | Location of the SQLite database file |
| `GIKI_UPLOAD_DIR` | `instance/uploads` | Where uploaded photos are stored |
| `GIKI_DEV_MODE` | `true` | Returns the password-reset link in the API response, because there is no mail server (see below) |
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
- Sign-up is limited to `@giki.edu.pk` emails. It asks for name, department and year.
- Passwords must be 8–128 characters and contain at least one letter and one digit.
- Sign-in has "Remember me": a 30-day session when checked, otherwise 24 hours, ending when the browser closes.
- After 10 failed sign-ins for the same email and IP, sign-in is blocked for 15 minutes.
- Forgot password: you get a reset link that works once and lasts 60 minutes. Using it signs out every session for that account.
- Account Settings:
  - edit name, department, year and bio
  - change password (this signs out your other devices)
  - "Sign out other devices"
  - delete account (asks for your password; your listings, photos, chats and the reviews you received are deleted; reviews you wrote for others stay, still showing your name)

**Listings**
- Browse with:
  - search (multi-word, over title and description)
  - category pills
  - sort: newest, price low→high, price high→low
  - an "Available only" toggle
  - "Load more" paging

  The filters are kept in the URL, so you can bookmark or share a search.
- Create a listing in a 3-step wizard:
  - up to 5 photos, compressed in the browser and checked again on the server
  - category, condition, price, description
  - meetup spots, including custom ones
  - how long it stays up: 7, 14 or 30 days
  - a live preview

  The wizard auto-saves a draft in the browser.
- Edit a listing: keep, remove or add photos, and change any field.
- Listings can be active, sold, expired or removed by an admin.
  - Owners can mark a listing sold, relist it (also for sold or expired ones), or delete it.
  - Expired and sold listings are hidden from the public.
- Each listing shows its unique-viewer count, and the owner sees how many people have asked about it.
- Save (♥) listings to a Saved tab.
- Report a listing as Scam / fraud, Prohibited item, Misleading, or Other. You can't report the same listing twice while your report is open.

**Messaging and meetups**
- One conversation per listing per buyer. The seller sees it only after the first message.
- Each conversation shows an unread count, and the nav bar shows a total unread badge.
- The open chat checks for new messages every 4 seconds; the conversation list every 15 seconds.
- Quick-reply chips help you start a chat.
- Either side can propose a meetup with a spot, date and time. The other side accepts or declines, and the proposer can withdraw. A new proposal replaces a pending one. Meetup changes appear in the chat as system messages.
- Works on phones: the list and the open chat are separate screens, with a back button.

**Reviews and profiles**
- You can review a seller only after you have messaged them as a buyer. Each review has 1–5 stars, a satisfaction level and a comment.
- You can leave one review per seller per product. Writing it again updates it.
- Your own profile has three tabs:
  - My Listings, filterable by state
  - Saved
  - Reviews
- Public profiles (`profile.html?id=N`) show a user's active listings and the reviews they've received.
- The seller's star rating appears on listing cards and detail pages.

**Admin (`admin.html`, admins only)**
- Dashboard statistics.
- Reports queue: resolve or dismiss a report, optionally removing the listing at the same time. Removing a listing resolves all of its open reports.
- Users:
  - search users
  - suspend or reactivate them (suspending signs them out and hides their listings)
  - promote or demote admins

  Admins can't change their own role or status, and the only admin can't delete their account.
- Listings: search and filter all listings, remove one with a reason (the owner sees the reason), or restore it.

---

## Project structure

```
run.py                    Entry point (Waitress, or Flask in --dev)
requirements.txt          Runtime dependencies
requirements-dev.txt      Test dependencies (pytest, pyflakes, playwright)
backend/
  __init__.py             App factory, /api/meta, CSRF check, security headers,
                          error handlers, static file serving
  config.py               Settings, limits and vocabularies (categories, spots, …)
  schema.sql              Database schema
  db.py                   SQLite connection per request, init + seeding
  seed.py                 Demo users, listings, reviews, chats, a report
  auth.py                 Password hashing, sessions, login_required/admin_required,
                          sign-in throttling
  images.py               Photo validation and re-encoding (Pillow)
  queries.py              Shared listing/user SQL and JSON shaping
  utils.py                Errors, input validation, time helpers
  routes/
    auth.py               /api/auth/*
    users.py              /api/users/*, /api/me/*
    listings.py           /api/listings/*
    messages.py           /api/conversations/*, /api/meetups/*
    reviews.py            /api/reviews/*
    admin.py              /api/admin/*
frontend/
  index.html  login.html  listing-detail.html  create-listing.html
  messages.html  profile.html  settings.html  admin.html
  reset-password.html  404.html
  css/styles.css          Shared styles (the original design, plus new components)
  css/login.css           Sign-in page styles
  js/common.js            The GIKI namespace: API client, escaping, nav, toasts,
                          modals, listing cards, review modal
  js/listing-actions.js   Mark sold / relist / delete, shared by several pages
  js/pages/*.js           One script per page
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

**Password reset email.** There is no mail server. While `GIKI_DEV_MODE` is on,
`POST /api/auth/forgot` returns the link as `dev_reset_url`, and the login page
shows it. For production, set `GIKI_DEV_MODE=false` and send the link by email in
`backend/routes/auth.py`. The response is the same whether or not the email has
an account.

**Sign-in throttling** is kept in memory, so it is per server process. If you run
several processes, use a shared store such as Redis.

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
| `GET /api/meta` | – | Categories, conditions, spots, departments, limits, … |
| `GET /api/health` | – | Health check |
| `POST /api/auth/register` | – | `{name, email, password, dept, year}` → signs you in |
| `POST /api/auth/login` | – | `{email, password, remember}` |
| `POST /api/auth/logout` | – | Ends the current session |
| `GET /api/auth/me` | – | The current user, or `{user: null}` |
| `POST /api/auth/forgot` | – | `{email}` → sends a reset link (see above) |
| `GET /api/auth/reset?token=` | – | Checks a reset token |
| `POST /api/auth/reset` | – | `{token, password}` |
| `GET /api/users/<id>` | – | Public profile and stats |
| `GET /api/users/<id>/listings` | – | Public listings. The owner sees all states. |
| `GET /api/users/<id>/reviews` | – | Reviews the user has received |
| `PATCH /api/me` | user | Update `name`, `dept`, `year`, `bio` |
| `POST /api/me/password` | user | `{current_password, new_password}` |
| `POST /api/me/logout-others` | user | Signs out your other sessions |
| `DELETE /api/me` | user | `{password}`: deletes your account |
| `GET /api/me/saved` | user | Saved listings |
| `GET /api/me/unread` | user | Unread message count |
| `GET /api/listings` | – | `q, category, available, min_price, max_price, sort, page, per_page` |
| `GET /api/listings/<id>` | – | Listing detail (records a view) |
| `POST /api/listings` | user | multipart: fields + `images` |
| `PUT /api/listings/<id>` | owner | multipart: fields + `keep_images` + new `images` |
| `POST /api/listings/<id>/sold` | owner | Mark as sold |
| `POST /api/listings/<id>/relist` | owner | `{duration}` |
| `DELETE /api/listings/<id>` | owner/admin | Delete the listing |
| `POST` / `DELETE /api/listings/<id>/save` | user | Save or unsave |
| `POST /api/listings/<id>/report` | user | `{reason, details}` |
| `GET /api/conversations` | user | Your conversations, with unread counts |
| `POST /api/conversations` | user | `{listing_id}`: starts or reuses a conversation |
| `GET /api/conversations/<id>` | participant | Messages and meetups (marks them read) |
| `POST /api/conversations/<id>/messages` | participant | `{body}` |
| `POST /api/conversations/<id>/meetups` | participant | `{spot, meet_at}` (ISO time with timezone) |
| `POST /api/meetups/<id>/respond` | participant | `{action: accept, decline or cancel}` |
| `POST /api/reviews` | user | `{seller_id or seller_email, product, stars, satisfaction, comment, listing_id?}` |
| `DELETE /api/reviews/<id>` | author/admin | Delete a review |
| `GET /api/admin/stats` | admin | Dashboard numbers |
| `GET /api/admin/users?q=` | admin | Search users |
| `PATCH /api/admin/users/<id>` | admin | `{status?, role?}` |
| `GET /api/admin/listings?q=&state=` | admin | All listings |
| `POST /api/admin/listings/<id>/remove` | admin | `{reason}` |
| `POST /api/admin/listings/<id>/restore` | admin | Restore a removed listing |
| `GET /api/admin/reports?status=` | admin | Reports queue |
| `POST /api/admin/reports/<id>` | admin | `{action: resolve or dismiss, remove_listing?, note?}` |

## Database

SQLite tables, defined in `backend/schema.sql`:

| Table | Holds |
|---|---|
| `users` | Accounts: name, email, password hash, department, year, bio, role (`user`/`admin`), status (`active`/`suspended`) |
| `sessions` | Hashed session tokens and their expiry |
| `password_resets` | Hashed single-use reset tokens |
| `listings` | Title, category, condition, price, description, meetup spots, status, expiry, view count, removal reason |
| `listing_images` | Photos of each listing, in order |
| `listing_views` | Unique viewers per listing |
| `saved_listings` | Users' saved listings |
| `conversations` | One per listing and buyer, with read markers for each side |
| `messages` | Text, meetup and system messages |
| `meetups` | Proposed, accepted, declined and cancelled meetups |
| `reviews` | Ratings of sellers (the reviewer's name is kept if the account is deleted) |
| `reports` | Listing reports and how they were handled |

Foreign keys are enforced. Deleting a user or listing cascades to the rows that
depend on it.

---

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q                 # 57 API tests, each on a fresh copy of the seeded DB
python tests/e2e_browser.py         # drives the real UI in Chrome (32 steps)
python tests/e2e_browser.py --show  # same, with the browser window visible
```

The browser test starts its own server on port 5099 with a temporary database,
so it never touches your data. It needs Google Chrome installed.

---

## CI/CD and deployment

[`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) runs on every push and pull request:

1. **Lint and unit tests:** pyflakes, then pytest.
2. **Browser end-to-end test:** `tests/e2e_browser.py` in headless Chrome.
3. **Build and smoke-test the image:** the Docker image is started in production mode and the
   pipeline checks that it is healthy, offers no demo logins and lets the admin sign in.
4. **On `main` only:** push the image to Amazon ECR, then deploy it to the EC2 server through
   AWS Systems Manager. Neither GitHub nor the server stores AWS keys or SSH keys.

Steps 1–3 work right away. Step 4 starts once AWS is set up. To set it up, follow
[`deploy/AWS_SETUP.md`](deploy/AWS_SETUP.md).

