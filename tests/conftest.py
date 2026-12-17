import io
import os
import shutil
import sqlite3
import sys

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import create_app, init_db  # noqa: E402

PASSWORD = "GIKI@2024"
ADMIN_PASSWORD = "Admin@2024"
ASAAD = "asaad.arfan@giki.edu.pk"
AJWA = "ajwa.aamir@giki.edu.pk"
ADMIN = "admin@giki.edu.pk"
USMAN = "usman.tariq@giki.edu.pk"     # seller of listing 1 (Calculus)
ALI = "ali.rehman@giki.edu.pk"        # seller of listing 2 (Calculator)
HAMZA = "hamza.iqbal@giki.edu.pk"     # seller of listing 5 (sold charger)


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    """Seed one database per test session; every test gets a fresh copy."""
    d = tmp_path_factory.mktemp("template")
    app = create_app({"DB_PATH": str(d / "seed.db"), "UPLOAD_DIR": str(d / "up")}, init_database=False)
    init_db(app)
    return str(d / "seed.db")


@pytest.fixture
def app(template_db, tmp_path):
    db_path = tmp_path / "test.db"
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(template_db + suffix):
            shutil.copy(template_db + suffix, str(db_path) + suffix)
    application = create_app({
        "DB_PATH": str(db_path),
        "UPLOAD_DIR": str(tmp_path / "uploads"),
        "TESTING": True,
        "LOGIN_MAX_FAILURES": 3,
    }, init_database=False)
    return application


class Client:
    """Test client that sends the CSRF header and JSON by default."""

    def __init__(self, app):
        self.c = app.test_client()

    def _do(self, method, path, json=None, data=None, headers=None):
        h = {"X-Requested-With": "fetch"}
        h.update(headers or {})
        kwargs = {"headers": h}
        if data is not None:
            kwargs["data"] = data
            kwargs["content_type"] = "multipart/form-data"
        elif json is not None:
            kwargs["json"] = json
        return self.c.open(path, method=method, **kwargs)

    def get(self, path, **kw):
        return self._do("GET", path, **kw)

    def post(self, path, json=None, **kw):
        return self._do("POST", path, json=json if json is not None or "data" in kw else {}, **kw)

    def put(self, path, **kw):
        return self._do("PUT", path, **kw)

    def patch(self, path, json=None, **kw):
        return self._do("PATCH", path, json=json, **kw)

    def delete(self, path, json=None, **kw):
        return self._do("DELETE", path, json=json, **kw)

    def login(self, email, password=PASSWORD, remember=True):
        r = self.post("/api/auth/login", {"email": email, "password": password, "remember": remember})
        assert r.status_code == 200, r.get_json()
        return r.get_json()["user"]


def sql(app, query, params=()):
    """Run one statement on the app's database, e.g. to move a date into the past."""
    db = sqlite3.connect(app.config["DB_PATH"])
    try:
        rows = db.execute(query, params).fetchall()
        db.commit()
        return rows
    finally:
        db.close()


@pytest.fixture
def client(app):
    return Client(app)


@pytest.fixture
def login_as(app):
    def make(email, password=None):
        c = Client(app)
        c.login(email, password or (ADMIN_PASSWORD if email == ADMIN else PASSWORD))
        return c
    return make


def png_bytes(color=(200, 30, 30), size=(64, 48), fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()


def listing_form(**overrides):
    form = {
        "category": "Electronics",
        "title": "Test Headphones",
        "description": "Barely used.",
        "condition": "Good",
        "price": "1500",
        "spots": '["Cafe", "TUC"]',
        "duration": "14",
        "prohibited_ack": "true",
    }
    form.update(overrides)
    return form


def with_images(form, *images):
    form = dict(form)
    form["images"] = [(io.BytesIO(b), f"img{i}.png") for i, b in enumerate(images)]
    return form
