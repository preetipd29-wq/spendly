import pytest

from database.db import get_user_by_email

DEMO = {"email": "demo@spendly.com", "password": "demo123"}


def login(client, **overrides):
    return client.post("/login", data={**DEMO, **overrides})


def session_user_id(client):
    with client.session_transaction() as sess:
        return sess.get("user_id")


def test_get_login_renders_form(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b'name="email"' in resp.data
    assert b'name="password"' in resp.data
    assert b"auth-error" not in resp.data


def test_valid_login_sets_session_and_redirects(app, client):
    resp = login(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")

    with app.app_context():
        user = get_user_by_email(DEMO["email"])
    user_id = session_user_id(client)
    assert isinstance(user_id, int)
    assert user_id == user["id"]


def test_newly_registered_user_can_log_in(client):
    client.post("/register", data={
        "name": "Asha Rao",
        "email": "asha@example.com",
        "password": "supersecret",
        "confirm_password": "supersecret",
    })
    resp = login(client, email="asha@example.com", password="supersecret")
    assert resp.status_code == 302
    assert session_user_id(client) is not None


def test_email_case_and_spaces_ignored(client):
    assert login(client, email="  Demo@Spendly.COM ").status_code == 302
    assert session_user_id(client) is not None


@pytest.mark.parametrize("overrides", [
    {"password": "wrong-password"},
    {"email": "nobody@example.com"},
    {"email": ""},
    {"password": ""},
])
def test_failed_login_shows_generic_error(client, overrides):
    resp = login(client, **overrides)
    assert resp.status_code == 200
    assert b"Welcome back" in resp.data
    assert b"Invalid email or password." in resp.data
    assert session_user_id(client) is None


def test_failed_login_keeps_email_not_password(client):
    resp = login(client, password="wrong-password")
    assert b'value="demo@spendly.com"' in resp.data
    assert b"wrong-password" not in resp.data


def test_logout_clears_session_and_redirects(client):
    login(client)
    assert session_user_id(client) is not None

    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")
    assert b"coming in Step 3" not in resp.data
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_logout_when_signed_out(client):
    assert client.get("/logout").status_code == 302


def test_navbar_reflects_login_state(client):
    signed_out = client.get("/").data
    assert b"Sign in</a>" in signed_out
    assert b"Sign out</a>" not in signed_out

    login(client)
    signed_in = client.get("/").data
    assert b'href="/logout"' in signed_in
    assert b"Sign out</a>" in signed_in
    assert b"Sign in</a>" not in signed_in
    assert b"Get started</a>" not in signed_in

    client.get("/logout")
    assert b"Sign in</a>" in client.get("/").data


@pytest.mark.parametrize("path", ["/login", "/register"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_signed_in_user_redirected_to_profile(client, path, method):
    login(client)
    user_id = session_user_id(client)

    resp = getattr(client, method)(path)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
    assert session_user_id(client) == user_id


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_auth_pages_available_again_after_logout(client, path):
    login(client)
    client.get("/logout")
    assert client.get(path).status_code == 200
