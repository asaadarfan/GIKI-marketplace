"""GIKI Marketplace backend: a Flask JSON API that also serves the static frontend."""
import os

from flask import Flask, abort, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import config as cfg
from . import mailer
from .auth import LoginThrottle, load_current_user
from .config import Config
from .db import init_app as init_db_app
from .db import get_db, init_db
from .seed import demo_logins
from .utils import ApiError

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def create_app(overrides=None, init_database=True):
    app = Flask(__name__, static_folder=None)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    if app.config["TRUST_PROXY"]:
        # Behind one proxy: take client IP, scheme and host from its X-Forwarded-* headers
        # (login throttling uses the IP; password-reset links use the scheme and host).
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    mailer.check_config(app)

    init_db_app(app)
    if init_database:
        init_db(app)
    app.extensions["login_throttle"] = LoginThrottle()

    from .routes import admin, auth, clearouts, listings, messages, reviews, users, wanted
    for module in (auth, users, listings, clearouts, wanted, messages, reviews, admin):
        app.register_blueprint(module.bp)

    @app.get("/api/meta")
    def meta():
        """Vocabularies, so the frontend never hard-codes them."""
        db = get_db()
        categories = db.execute("SELECT name, icon, active FROM categories ORDER BY id").fetchall()
        return jsonify({
            "categories": [c["name"] for c in categories if c["active"]],
            "category_icons": {c["name"]: c["icon"] for c in categories},
            "conditions": cfg.CONDITIONS,
            "condition_hints": cfg.CONDITION_HINTS,
            "spots": cfg.SPOTS,
            "meeting_points": cfg.MEETING_POINTS,
            "prohibited_items": cfg.PROHIBITED_ITEMS,
            "departments": cfg.DEPARTMENTS,
            "years": cfg.YEARS,
            "durations": cfg.DURATIONS,
            "satisfaction": cfg.SATISFACTION,
            "report_reasons": cfg.REPORT_REASONS,
            "user_report_reasons": cfg.USER_REPORT_REASONS,
            "email_domain": cfg.EMAIL_DOMAIN,
            "limits": {**cfg.LIMITS, "max_images": app.config["MAX_IMAGES"]},
            # Sign-in page "Test Accounts" buttons; empty on a production site.
            "demo_logins": demo_logins(db, app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"] is not None)
            if app.config["SEED_DEMO"] else [],
        })

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True})

    # ------------------------------------------------------------ hooks

    @app.before_request
    def guard_and_authenticate():
        if request.path.startswith("/api/"):
            # CSRF defence: browsers only let same-origin JS set this header
            # (cross-site requests would need a CORS preflight we never grant).
            if request.method in MUTATING and request.headers.get("X-Requested-With") != "fetch":
                raise ApiError(403, "Missing X-Requested-With header.")
            load_current_user()

    @app.after_request
    def finish(resp):
        if g.get("mail_queued"):
            mailer.wake.set()
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        elif request.path.endswith(".html") or request.path == "/":
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    # ------------------------------------------------------------ errors

    @app.errorhandler(ApiError)
    def handle_api_error(err):
        body = {"error": err.message, **err.extra}
        if err.fields:
            body["fields"] = err.fields
        return jsonify(body), err.status

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        if request.path.startswith("/api/") or request.path.startswith("/uploads/"):
            messages = {404: "Not found.", 405: "Method not allowed.",
                        413: "Upload too large. Photos must be under 5 MB each."}
            return jsonify({"error": messages.get(err.code, err.description)}), err.code
        if err.code == 404:
            path = os.path.join(app.config["FRONTEND_DIR"], "404.html")
            if os.path.exists(path):
                return send_from_directory(app.config["FRONTEND_DIR"], "404.html"), 404
        return err

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        app.logger.exception("Unhandled error")
        return jsonify({"error": "Something went wrong on our side. Please try again."}), 500

    # ------------------------------------------------------------ static

    @app.get("/uploads/<path:name>")
    def uploads(name):
        return send_from_directory(app.config["UPLOAD_DIR"], name, max_age=60 * 60 * 24 * 30)

    @app.get("/")
    def root():
        return send_from_directory(app.config["FRONTEND_DIR"], "index.html")

    @app.get("/<path:path>")
    def frontend(path):
        if path.startswith("api/"):
            abort(404)
        return send_from_directory(app.config["FRONTEND_DIR"], path)

    return app


__all__ = ["create_app", "init_db"]
