from database.db import get_db, get_user_by_email

VALID = {
    "name": "Asha Rao",
    "email": "asha@example.com",
    "password": "supersecret",
    "confirm_password": "supersecret",
}


def register(client, **overrides):
    return client.post("/register", data={**VALID, **overrides})


def count_users(app, email):
    with app.app_context():
        conn = get_db()
        try:
            return conn.execute(
                "SELECT COUNT(*) FROM users WHERE email = ?", (email,)
            ).fetchone()[0]
        finally:
            conn.close()


def test_get_register_renders_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    assert b"Create your account" in resp.data
    assert b'name="confirm_password"' in resp.data
    assert b"auth-error" not in resp.data


def test_successful_registration_redirects_to_login(app, client):
    resp = register(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    with app.app_context():
        user = get_user_by_email("asha@example.com")
    assert user is not None
    assert user["name"] == "Asha Rao"
    assert user["password_hash"] != "supersecret"
    assert user["password_hash"].startswith("pbkdf2:sha256")


def test_success_message_shown_on_login(client):
    register(client)
    resp = client.get("/login")
    assert b"Account created. Please sign in." in resp.data
    assert b"auth-success" in resp.data


def test_email_is_stored_lowercase(app, client):
    register(client, email="  Asha@Example.COM ")
    assert count_users(app, "asha@example.com") == 1


def test_mismatched_passwords(app, client):
    resp = register(client, confirm_password="different1")
    assert resp.status_code == 200
    assert b"Passwords do not match." in resp.data
    assert count_users(app, "asha@example.com") == 0


def test_missing_field(app, client):
    for field in ("name", "email", "password", "confirm_password"):
        resp = register(client, **{field: "   "})
        assert resp.status_code == 200
        assert b"All fields are required." in resp.data
    assert count_users(app, "asha@example.com") == 0


def test_invalid_email(client):
    resp = register(client, email="not-an-email")
    assert b"Please enter a valid email address." in resp.data


def test_short_password(client):
    resp = register(client, password="short", confirm_password="short")
    assert b"Password must be at least 8 characters." in resp.data


def test_duplicate_email_case_insensitive(app, client):
    resp = register(client, email="DEMO@spendly.com")
    assert resp.status_code == 200
    assert b"Email already registered" in resp.data
    assert count_users(app, "demo@spendly.com") == 1


def test_repeated_valid_submissions_create_one_user(app, client):
    register(client)
    resp = register(client)
    assert b"Email already registered" in resp.data
    assert count_users(app, "asha@example.com") == 1


def test_values_kept_after_error_password_not(client):
    resp = register(client, confirm_password="different1")
    assert b'value="Asha Rao"' in resp.data
    assert b'value="asha@example.com"' in resp.data
    assert b"supersecret" not in resp.data
    assert b"different1" not in resp.data


def test_unsupported_method_returns_405(client):
    assert client.put("/register").status_code == 405
