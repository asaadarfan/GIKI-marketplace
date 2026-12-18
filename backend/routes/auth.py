"""/api/auth — sign-up with email verification, sign in/out, current user, password reset."""
import re
import secrets
import sqlite3
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, make_response

from .. import audit, mailer
from ..auth import (clear_session_cookie, create_session, hash_password, locked_error, login_required, new_token,
                    set_session_cookie, token_hash, verify_password)
from ..config import DEPARTMENTS, EMAIL_DOMAIN, LIMITS, YEARS
from ..db import get_db
from ..queries import user_json, user_stats
from ..utils import ApiError, Validator, iso, json_body, now_iso, parse_iso, utcnow

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?@" + re.escape(EMAIL_DOMAIN) + r"$")


def normalize_email(value):
    return value.strip().lower() if isinstance(value, str) else ""


def validate_email(v, field="email"):
    email = normalize_email(v.data.get(field))
    if not email:
        v.error(field, "Email is required.")
    elif not email.endswith("@" + EMAIL_DOMAIN):
        v.error(field, f"Please use your GIKI email (@{EMAIL_DOMAIN}).")
    elif not EMAIL_RE.match(email) or ".." in email:
        v.error(field, "Please enter a valid email address.")
    else:
        v.clean[field] = email
    return email


def validate_new_password(v, field="password", confirm_field=None):
    pw = v.data.get(field)
    lo, hi = LIMITS["password"]
    if not isinstance(pw, str) or not pw:
        v.error(field, "Password is required.")
        return None
    if len(pw) < lo:
        v.error(field, f"Password must be at least {lo} characters.")
        return None
    if len(pw) > hi:
        v.error(field, f"Password must be at most {hi} characters.")
        return None
    if not (re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw)):
        v.error(field, "Password must contain at least one letter and one number.")
        return None
    if confirm_field is not None and v.data.get(confirm_field) != pw:
        v.error(confirm_field, "Passwords do not match.")
        return None
    v.clean[field] = pw
    return pw


def me_payload(db, row):
    data = user_json(row, private=True)
    data.update(user_stats(db, row["id"], now_iso()))
    data["phone"] = row["phone"] or ""
    data["phone_visible"] = bool(row["phone_visible"])
    data["prohibited_ack"] = row["prohibited_ack_at"] is not None
    request_row = db.execute("SELECT reference, submitted_at FROM deletion_requests WHERE user_id = ? "
                             "AND state = 'pending'", (row["id"],)).fetchone()
    data["deletion_request"] = dict(request_row) if request_row else None
    return data


def _signed_in_response(db, user_row, remember, status=200):
    token, lifetime = create_session(db, user_row["id"], remember)
    db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_iso(), user_row["id"]))
    db.commit()
    resp = make_response(jsonify({"user": me_payload(db, user_row)}), status)
    set_session_cookie(resp, token, lifetime, remember)
    return resp


# ------------------------------------------------------------------ sign-up with email verification

def _throttle_codes(db, email):
    """One code per minute and a daily cap per address, however many sign-ups ask for it."""
    cfg, now = current_app.config, utcnow()
    last, total = db.execute(
        "SELECT MAX(code_sent_at), COALESCE(SUM(codes_sent), 0) FROM pending_registrations "
        "WHERE email = ? AND created_at > ?", (email, iso(now - timedelta(days=1)))).fetchone()
    if last and last > iso(now - timedelta(seconds=cfg["CODE_RESEND_SECONDS"])):
        raise ApiError(429, "A code was sent to this email less than a minute ago. Please wait a moment and try again.")
    if total >= cfg["CODES_PER_DAY"]:
        raise ApiError(429, "Too many codes were requested for this email. Please try again tomorrow.")


def _new_code(minutes=None):
    """(code, (code hash, sent at, expires at))"""
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = utcnow()
    return code, (hash_password(code), iso(now),
                  iso(now + timedelta(minutes=minutes or current_app.config["CODE_MINUTES"])))


def _code_response(db, token, email, code, status):
    minutes = current_app.config["CODE_MINUTES"]
    mailer.queue(db, email, "Your GIKI Marketplace verification code", [
        f"Your verification code is {code}",
        f"It works once and expires in {minutes} minutes. If you didn't sign up, you can ignore this email."],
        expires_minutes=minutes)
    db.commit()
    payload = {"verification_id": token, "email": email, "email_sent": mailer.can_send(),
               "expires_minutes": minutes, "resend_seconds": current_app.config["CODE_RESEND_SECONDS"]}
    if current_app.config["DEV_MODE"]:
        payload["dev_code"] = code  # lets the app be tried without a mail server
    return jsonify(payload), status


def _pending(db, token):
    row = None
    if isinstance(token, str) and 0 < len(token) <= 200:
        row = db.execute("SELECT * FROM pending_registrations WHERE token_hash = ?", (token_hash(token),)).fetchone()
    if row is None:
        raise ApiError(400, "This sign-up is no longer open. If you already verified it, sign in; "
                            "otherwise please sign up again.", extra={"restart": True})
    return row


@bp.post("/register")
def register():
    """Step 1: store the sign-up and email a one-time code. No account exists yet (FR-02)."""
    data = json_body()
    v = Validator(data)
    v.string("name", "Full name", *LIMITS["name"])
    email = validate_email(v)
    v.choice("dept", "Department", DEPARTMENTS)
    v.choice("year", "Year", YEARS)
    validate_new_password(v, "password", "confirm_password" if "confirm_password" in data else None)
    if data.get("accept_terms") is not True:
        v.error("accept_terms", "Please accept the privacy notice and marketplace rules to continue.")
    clean = v.check()
    if clean.get("name") and not re.search(r"[A-Za-z]", clean["name"]):
        raise ApiError(400, "Please enter your real name.", {"name": "Please enter your real name."})

    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ApiError(409, "An account with this email already exists. Try signing in.",
                       {"email": "Already registered."})
    _throttle_codes(db, email)
    token, now = new_token(), now_iso()
    code, code_columns = _new_code()
    db.execute(
        """INSERT INTO pending_registrations (token_hash, email, name, dept, year, password_hash, privacy_accepted_at,
                                              created_at, code_hash, code_sent_at, code_expires_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (token_hash(token), email, clean["name"], clean["dept"], clean["year"], hash_password(clean["password"]),
         now, now, *code_columns))
    return _code_response(db, token, email, code, 201)


@bp.post("/verify")
def verify():
    """Step 2: the right code turns the sign-up into an active account."""
    data = json_body()
    db = get_db()
    row = _pending(db, data.get("verification_id"))
    code = re.sub(r"\s", "", str(data.get("code") or ""))
    if not re.fullmatch(r"\d{6}", code):
        raise ApiError(400, "Enter the 6-digit code from the email.", {"code": "Enter the 6-digit code from the email."})

    def refuse(message):
        raise ApiError(400, message, {"code": message})

    if row["code_expires_at"] <= now_iso():
        refuse("This code has expired. Please request a new one.")
    # Count the attempt before checking it, so parallel guesses can't get past the limit.
    limit = current_app.config["CODE_MAX_ATTEMPTS"]
    counted = db.execute("UPDATE pending_registrations SET attempts = attempts + 1 WHERE token_hash = ? "
                         "AND attempts < ?", (row["token_hash"], limit)).rowcount
    db.commit()
    if not counted:
        refuse("Too many wrong codes. Please request a new one.")
    if not verify_password(row["code_hash"], code):
        left = limit - row["attempts"] - 1
        refuse(f"That code isn't right. {left} attempt{'s' if left != 1 else ''} left." if left > 0 else
               "Too many wrong codes. Please request a new one.")
    try:
        db.execute("INSERT INTO users (email, name, dept, year, password_hash, privacy_accepted_at, created_at) "
                   "VALUES (?,?,?,?,?,?,?)", (row["email"], row["name"], row["dept"], row["year"],
                                              row["password_hash"], row["privacy_accepted_at"], now_iso()))
    except sqlite3.IntegrityError:
        raise ApiError(409, "This email is already verified. Please sign in.", extra={"restart": True})
    db.execute("DELETE FROM pending_registrations WHERE email = ?", (row["email"],))  # a code works only once
    db.commit()
    return jsonify({"ok": True, "email": row["email"]}), 201


@bp.post("/resend")
def resend():
    db = get_db()
    token = json_body().get("verification_id")
    row = _pending(db, token)
    _throttle_codes(db, row["email"])
    code, code_columns = _new_code()
    db.execute("UPDATE pending_registrations SET code_hash = ?, code_sent_at = ?, code_expires_at = ?, attempts = 0, "
               "codes_sent = codes_sent + 1 WHERE token_hash = ?", (*code_columns, row["token_hash"]))
    return _code_response(db, token, row["email"], code, 200)


def _unverified_signup(db, email, password):
    """A new verification id if these are the credentials of a sign-up still waiting for its code."""
    row = db.execute("SELECT * FROM pending_registrations WHERE email = ? ORDER BY created_at DESC, rowid DESC "
                     "LIMIT 1", (email,)).fetchone()
    if row is None or not verify_password(row["password_hash"], password):
        return None
    token = new_token()
    db.execute("UPDATE pending_registrations SET token_hash = ? WHERE token_hash = ?",
               (token_hash(token), row["token_hash"]))
    return token


# ------------------------------------------------------------------ sign-in

@bp.post("/login")
def login():
    data = json_body()
    email = normalize_email(data.get("email"))
    password = data.get("password")
    fields = {}
    if not email:
        fields["email"] = "Email is required."
    if not isinstance(password, str) or not password:
        fields["password"] = "Password is required."
    if fields:
        raise ApiError(400, "Please enter your email and password.", fields)

    throttle = current_app.extensions["login_throttle"]
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    def audit_failure(action, reason):
        # The typed email is not stored: it may be a mistyped password (FR-33).
        audit.record(db, action, "user", user["id"] if user else None, outcome="failure",
                     details=reason if user else f"{reason}, unknown account")
        db.commit()

    cfg, now = current_app.config, utcnow()
    # A locked account refuses even the right password until the lock ends (FR-05).
    try:
        if user is None:
            throttle.check(email)
        elif user["locked_until"] and user["locked_until"] > iso(now):
            raise locked_error((parse_iso(user["locked_until"]) - now).total_seconds())
    except ApiError:
        audit_failure("auth.login", "locked")
        raise
    # Always check a hash, so an unknown email takes as long as a wrong password.
    password_ok = verify_password(user["password_hash"] if user else None, password)
    if user is None or not password_ok:
        if user is None:
            token = _unverified_signup(db, email, password)
            if token:
                audit_failure("auth.login", "email not verified")
                raise ApiError(403, "Please verify your email first. Enter the code we sent you.",
                               extra={"verification_id": token, "email": email})
        audit_failure("auth.login", "wrong password")
        if user is None:
            locked = throttle.fail(email)
        else:
            failures = user["failed_logins"] + 1
            locked = failures >= cfg["LOGIN_MAX_FAILURES"]
            # The counter starts again after a lock, so the next lock needs five new failures.
            db.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?",
                       (0 if locked else failures,
                        iso(now + timedelta(minutes=cfg["LOGIN_LOCK_MINUTES"])) if locked else user["locked_until"],
                        user["id"]))
            db.commit()
        if locked:
            audit_failure("auth.lock", "too many failures")
            raise locked_error(cfg["LOGIN_LOCK_MINUTES"] * 60)  # tell them now, not on the next try
        raise ApiError(401, "Incorrect email or password.")
    if user["status"] != "active":
        audit_failure("auth.login", "account suspended")
        raise ApiError(403, "This account has been suspended. Contact the marketplace admins.")
    db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", (user["id"],))
    return _signed_in_response(db, user, remember=bool(data.get("remember", True)))


@bp.post("/logout")
def logout():
    if g.get("session_hash"):
        db = get_db()
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (g.session_hash,))
        db.commit()
    resp = make_response(jsonify({"ok": True}))
    clear_session_cookie(resp)
    return resp


@bp.get("/me")
@login_required
def me():
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()
    return jsonify({"user": me_payload(db, row)})


# ------------------------------------------------------------------ password reset with an emailed code (FR-07)

def _throttle_resets(db, user_id):
    cfg, now = current_app.config, utcnow()
    last, total = db.execute("SELECT MAX(created_at), COUNT(*) FROM password_resets WHERE user_id = ? AND created_at > ?",
                             (user_id, iso(now - timedelta(days=1)))).fetchone()
    if last and last > iso(now - timedelta(seconds=cfg["CODE_RESEND_SECONDS"])):
        raise ApiError(429, "A code was sent to this email less than a minute ago. Please wait a moment and try again.")
    if total >= cfg["CODES_PER_DAY"]:
        raise ApiError(429, "Too many codes were requested for this email. Please try again tomorrow.")


@bp.post("/forgot")
def forgot():
    """Email a 6-digit code. The answer looks the same whether or not the email has an account."""
    data = json_body()
    email = normalize_email(data.get("email"))
    if not email:
        raise ApiError(400, "Please enter your GIKI email.", {"email": "Email is required."})
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    minutes = current_app.config["RESET_CODE_MINUTES"]
    token = new_token()
    payload = {"ok": True, "reset_id": token, "email": email, "expires_minutes": minutes,
               "resend_seconds": current_app.config["CODE_RESEND_SECONDS"], "email_sent": mailer.can_send(),
               "message": "If an account exists for that email, we have sent it a 6-digit code."}
    if user and user["status"] == "active":
        _throttle_resets(db, user["id"])
        code, (code_hash, sent_at, expires_at) = _new_code(minutes)
        # Only the newest code works.
        db.execute("UPDATE password_resets SET expires_at = ? WHERE user_id = ? AND expires_at > ?",
                   (sent_at, user["id"], sent_at))
        db.execute("INSERT INTO password_resets (token_hash, user_id, code_hash, created_at, expires_at) "
                   "VALUES (?,?,?,?,?)", (token_hash(token), user["id"], code_hash, sent_at, expires_at))
        mailer.queue(db, user, "Your GIKI Marketplace password reset code", [
            f"Hi {user['name']},", f"Your password reset code is {code}",
            f"It works once and expires in {minutes} minutes. If you didn't ask for it, you can ignore this email: "
            "your password stays the same."], expires_minutes=minutes)
        db.commit()
        if current_app.config["DEV_MODE"]:
            payload["dev_code"] = code  # lets the app be tried without a mail server
    return jsonify(payload)


@bp.post("/reset")
def reset_password():
    """Body: reset_id, code, password, confirm_password?"""
    data = json_body()
    db = get_db()
    token = data.get("reset_id")
    row = None
    if isinstance(token, str) and 0 < len(token) <= 200:
        row = db.execute(
            """SELECT r.*, u.email, u.status FROM password_resets r JOIN users u ON u.id = r.user_id
               WHERE r.token_hash = ?""", (token_hash(token),)).fetchone()
    code = re.sub(r"\s", "", str(data.get("code") or ""))
    if not re.fullmatch(r"\d{6}", code):
        raise ApiError(400, "Enter the 6-digit code from the email.", {"code": "Enter the 6-digit code from the email."})
    v = Validator(data)
    validate_new_password(v, "password", "confirm_password" if "confirm_password" in data else None)
    clean = v.check()

    # One message for every kind of bad code, so it doesn't reveal whether the email has an account.
    wrong = ApiError(400, "That code is wrong or has expired. Check the newest email, or ask for a new code.",
                     {"code": "Wrong or expired code."})
    if row is None or row["used_at"] or row["expires_at"] <= now_iso() or row["status"] != "active":
        raise wrong
    counted = db.execute("UPDATE password_resets SET attempts = attempts + 1 WHERE token_hash = ? AND attempts < ?",
                         (row["token_hash"], current_app.config["CODE_MAX_ATTEMPTS"])).rowcount
    db.commit()
    if not counted or not verify_password(row["code_hash"], code):
        raise wrong
    used = db.execute("UPDATE password_resets SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                      (now_iso(), row["token_hash"])).rowcount
    if not used:
        raise wrong
    db.execute("UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE id = ?",
               (hash_password(clean["password"]), row["user_id"]))
    db.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))  # sign out everywhere
    audit.record(db, "auth.password_reset", "user", row["user_id"])
    db.commit()
    return jsonify({"ok": True, "email": row["email"]})
