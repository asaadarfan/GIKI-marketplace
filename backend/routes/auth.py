"""/api/auth — registration, sign in/out, current user, password reset."""
import re
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, make_response, request

from ..auth import (clear_session_cookie, create_session, hash_password, login_required, new_token,
                    set_session_cookie, token_hash, verify_password)
from ..config import DEPARTMENTS, EMAIL_DOMAIN, LIMITS, YEARS
from ..db import get_db
from ..queries import user_json, user_stats
from ..utils import ApiError, Validator, iso, json_body, now_iso, utcnow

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
    return data


def _signed_in_response(db, user_row, remember, status=200):
    token, lifetime = create_session(db, user_row["id"], remember)
    db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_iso(), user_row["id"]))
    db.commit()
    resp = make_response(jsonify({"user": me_payload(db, user_row)}), status)
    set_session_cookie(resp, token, lifetime, remember)
    return resp


@bp.post("/register")
def register():
    data = json_body()
    v = Validator(data)
    v.string("name", "Full name", *LIMITS["name"])
    email = validate_email(v)
    v.choice("dept", "Department", DEPARTMENTS)
    v.choice("year", "Year", YEARS)
    validate_new_password(v, "password", "confirm_password" if "confirm_password" in data else None)
    clean = v.check()
    if clean.get("name") and not re.search(r"[A-Za-z]", clean["name"]):
        raise ApiError(400, "Please enter your real name.", {"name": "Please enter your real name."})

    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ApiError(409, "An account with this email already exists. Try signing in.",
                       {"email": "Already registered."})
    now = now_iso()
    cur = db.execute(
        "INSERT INTO users (email, name, dept, year, password_hash, created_at) VALUES (?,?,?,?,?,?)",
        (email, clean["name"], clean["dept"], clean["year"], hash_password(clean["password"]), now),
    )
    user = db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _signed_in_response(db, user, remember=True, status=201)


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
    throttle.check(email)
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not verify_password(user["password_hash"] if user else None, password) or user is None:
        throttle.fail(email)
        raise ApiError(401, "Incorrect email or password.")
    if user["status"] != "active":
        raise ApiError(403, "This account has been suspended. Contact the marketplace admins.")
    throttle.reset(email)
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


@bp.post("/forgot")
def forgot():
    data = json_body()
    email = normalize_email(data.get("email"))
    if not email:
        raise ApiError(400, "Please enter your GIKI email.", {"email": "Email is required."})
    db = get_db()
    user = db.execute("SELECT id, status FROM users WHERE email = ?", (email,)).fetchone()
    payload = {"ok": True,
               "message": "If an account exists for that email, a password reset link has been sent."}
    if user and user["status"] == "active":
        token = new_token()
        minutes = current_app.config["RESET_TOKEN_MINUTES"]
        # Only the newest link stays valid.
        db.execute("DELETE FROM password_resets WHERE user_id = ?", (user["id"],))
        db.execute("INSERT INTO password_resets (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                   (token_hash(token), user["id"], now_iso(), iso(utcnow() + timedelta(minutes=minutes))))
        db.commit()
        link = f"{request.host_url.rstrip('/')}/reset-password.html?token={token}"
        current_app.logger.warning("Password reset link for %s: %s", email, link)
        if current_app.config["DEV_MODE"]:
            # No mail server in development: hand the link back so it can be used.
            payload["dev_reset_url"] = link
    return jsonify(payload)


def _reset_row(db, token):
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    return db.execute(
        """SELECT r.user_id, u.email, u.name FROM password_resets r JOIN users u ON u.id = r.user_id
           WHERE r.token_hash = ? AND r.used_at IS NULL AND r.expires_at > ? AND u.status = 'active'""",
        (token_hash(token), now_iso())).fetchone()


@bp.get("/reset")
def reset_check():
    row = _reset_row(get_db(), request.args.get("token"))
    if not row:
        raise ApiError(400, "This reset link is invalid or has expired. Please request a new one.")
    return jsonify({"valid": True, "email": row["email"], "name": row["name"]})


@bp.post("/reset")
def reset_password():
    data = json_body()
    db = get_db()
    row = _reset_row(db, data.get("token"))
    if not row:
        raise ApiError(400, "This reset link is invalid or has expired. Please request a new one.")
    v = Validator(data)
    validate_new_password(v, "password", "confirm_password" if "confirm_password" in data else None)
    clean = v.check()
    db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(clean["password"]), row["user_id"]))
    db.execute("UPDATE password_resets SET used_at = ? WHERE token_hash = ?", (now_iso(), token_hash(data["token"])))
    db.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))  # sign out everywhere
    db.commit()
    return jsonify({"ok": True, "email": row["email"]})
