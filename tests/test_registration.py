from database.db import get_db, get_user_by_email

VALID = {"name": "Asha Rao", "email": "asha@example.com", "password": "supersecret"}


def register(client, **overrides):
    return client.post("/register", data={**VALID, **overrides})


def test_get_register_renders_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    assert b"Create your account" in resp.data
    assert b"auth-error" not in resp.data


def test_successful_registration(app, client):
    resp = register(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")

    with app.app_context():
        user = get_user_by_email("asha@example.com")
    assert user is not None
    assert user["name"] == "Asha Rao"
    assert user["password_hash"] != "supersecret"

    with client.session_transaction() as sess:
        assert sess["user_id"] == user["id"]


def test_email_is_stored_lowercase(app, client):
    register(client, email="  Asha@Example.COM ")
    with app.app_context():
        assert get_user_by_email("asha@example.com") is not None


def test_missing_field(client):
    resp = register(client, name="   ")
    assert resp.status_code == 200
    assert b"All fields are required." in resp.data


def test_invalid_email(client):
    resp = register(client, email="not-an-email")
    assert b"Please enter a valid email address." in resp.data


def test_short_password(client):
    resp = register(client, password="short")
    assert b"Password must be at least 8 characters." in resp.data


def test_duplicate_email_case_insensitive(app, client):
    resp = register(client, email="DEMO@spendly.com")
    assert b"An account with that email already exists." in resp.data
    with app.app_context():
        conn = get_db()
        count = conn.execute(
            "SELECT COUNT(*) FROM users WHERE email = ?", ("demo@spendly.com",)
        ).fetchone()[0]
        conn.close()
    assert count == 1


def test_values_kept_after_error_password_not(client):
    resp = register(client, password="short")
    assert b'value="Asha Rao"' in resp.data
    assert b'value="asha@example.com"' in resp.data
    assert b"short" not in resp.data


def test_logged_in_user_redirected_from_register(client):
    register(client)
    resp = client.get("/register")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
