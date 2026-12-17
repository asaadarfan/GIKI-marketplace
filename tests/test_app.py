import pytest
from conftest import ASAAD


def test_static_pages_served(client):
    for page in ("/", "/index.html", "/login.html", "/listing-detail.html", "/create-listing.html",
                 "/messages.html", "/profile.html", "/settings.html", "/admin.html", "/reset-password.html",
                 "/css/styles.css", "/js/common.js", "/images/logo.png"):
        r = client.get(page)
        assert r.status_code == 200, page
    r = client.get("/index.html")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"


def test_not_found_and_traversal(client):
    assert client.get("/nope.html").status_code == 404
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.get_json() == {"error": "Not found."}
    assert client.get("/../backend/config.py").status_code == 404
    assert client.get("/%2e%2e/backend/config.py").status_code == 404
    assert client.get("/uploads/../giki_marketplace.db").status_code == 404
    assert client.get("/api/../run.py").status_code == 404


def test_meta_matches_backend_constants(client):
    from backend import config
    m = client.get("/api/meta").get_json()
    assert m["categories"] == [name for name, _ in config.DEFAULT_CATEGORIES] and m["spots"] == config.SPOTS
    assert m["limits"]["max_images"] == 5


def test_api_responses_not_cached(login_as):
    c = login_as(ASAAD)
    assert c.get("/api/listings").headers["Cache-Control"] == "no-store"


def test_non_json_body_rejected(login_as):
    c = login_as(ASAAD)
    r = c.c.post("/api/conversations", data="[1,2]", content_type="application/json",
                 headers={"X-Requested-With": "fetch"})
    assert r.status_code == 400


# ------------------------------------------------------------ first-start settings

def _fresh_app(tmp_path, **config):
    from backend import create_app
    return create_app({"DB_PATH": str(tmp_path / "fresh.db"), "UPLOAD_DIR": str(tmp_path / "up"),
                       "TESTING": True, **config})


def _login(app, email, password):
    return app.test_client().post("/api/auth/login", json={"email": email, "password": password},
                                  headers={"X-Requested-With": "fetch"})


def test_demo_mode_shows_test_accounts(client):
    rows = client.get("/api/meta").get_json()["demo_logins"]
    assert [r["email"] for r in rows] == [ASAAD, "ajwa.aamir@giki.edu.pk", "yousaf.rehman@giki.edu.pk",
                                         "admin@giki.edu.pk"]
    assert [r["role"] for r in rows] == ["user", "user", "moderator", "admin"]


def test_demo_data_with_private_admin_password(tmp_path):
    app = _fresh_app(tmp_path, ADMIN_PASSWORD="Secret123x")
    assert _login(app, "admin@giki.edu.pk", "Admin@2024").status_code == 401
    assert _login(app, "admin@giki.edu.pk", "Secret123x").status_code == 200
    rows = app.test_client().get("/api/meta").get_json()["demo_logins"]
    assert [r["role"] for r in rows] == ["user", "user"]  # no staff account is published
    import sqlite3
    db = sqlite3.connect(app.config["DB_PATH"])
    assert db.execute("SELECT COUNT(*) FROM users WHERE role = 'moderator'").fetchone()[0] == 0
    db.close()


def test_production_first_start_creates_only_admin(tmp_path):
    app = _fresh_app(tmp_path, SEED_DEMO=False, ADMIN_EMAIL="ops@giki.edu.pk", ADMIN_PASSWORD="Secret123x")
    import sqlite3
    db = sqlite3.connect(app.config["DB_PATH"])
    assert db.execute("SELECT email, role FROM users").fetchall() == [("ops@giki.edu.pk", "admin")]
    assert db.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0
    db.close()
    assert _login(app, "ops@giki.edu.pk", "Secret123x").status_code == 200
    assert _login(app, ASAAD, "GIKI@2024").status_code == 401
    assert app.test_client().get("/api/meta").get_json()["demo_logins"] == []


def test_production_first_start_requires_good_admin_password(tmp_path):
    with pytest.raises(RuntimeError, match="GIKI_ADMIN_PASSWORD"):
        _fresh_app(tmp_path, SEED_DEMO=False)
    with pytest.raises(RuntimeError, match="GIKI_ADMIN_PASSWORD"):
        _fresh_app(tmp_path, SEED_DEMO=False, ADMIN_PASSWORD="short")


def test_trust_proxy_reads_forwarded_headers(tmp_path):
    app = _fresh_app(tmp_path, TRUST_PROXY=True, SEED_DEMO=False, ADMIN_PASSWORD="Secret123x")
    seen = {}

    @app.get("/api/_probe")
    def probe():
        from flask import request
        seen.update(ip=request.remote_addr, url=request.host_url)
        return {}

    app.test_client().get("/api/_probe", headers={"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https",
                                                 "X-Forwarded-Host": "market.example.com"},
                          environ_base={"REMOTE_ADDR": "172.18.0.3"})
    assert seen == {"ip": "203.0.113.7", "url": "https://market.example.com/"}
