import re
from datetime import date, timedelta

import pytest

from database.db import CATEGORIES, get_db, get_user_by_email

DEMO = {"email": "demo@spendly.com", "password": "demo123"}


def login(client):
    client.post("/login", data=DEMO)


def register_and_login(client):
    client.post("/register", data={
        "name": "Asha Rao",
        "email": "asha@example.com",
        "password": "supersecret",
        "confirm_password": "supersecret",
    })
    client.post("/login", data={"email": "asha@example.com", "password": "supersecret"})


def form(**overrides):
    return {
        "amount": "250.00",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "Team lunch",
        **overrides,
    }


def expenses(app):
    """Every saved expense, oldest id first."""
    with app.app_context():
        conn = get_db()
        try:
            return [dict(row) for row in conn.execute("SELECT * FROM expenses ORDER BY id")]
        finally:
            conn.close()


# --- Access ---

@pytest.mark.parametrize("method", ["get", "post"])
def test_guest_redirected_to_login(app, client, method):
    resp = getattr(client, method)("/expenses/add", data=form())
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    assert len(expenses(app)) == 8


@pytest.mark.parametrize("method", ["get", "post"])
def test_deleted_user_session_cleared(app, client, method):
    with client.session_transaction() as sess:
        sess["user_id"] = 9999
    resp = getattr(client, method)("/expenses/add", data=form())
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    with client.session_transaction() as sess:
        assert "user_id" not in sess
    assert len(expenses(app)) == 8


def test_forged_user_id_is_ignored(app, client):
    register_and_login(client)
    with app.app_context():
        demo_id = get_user_by_email(DEMO["email"])["id"]
        asha_id = get_user_by_email("asha@example.com")["id"]
    client.post(f"/expenses/add?user_id={demo_id}", data=form(user_id=demo_id))
    assert expenses(app)[-1]["user_id"] == asha_id


# --- Form ---

def test_form_defaults(client):
    login(client)
    resp = client.get("/expenses/add")
    html = resp.get_data(as_text=True)
    today = date.today().isoformat()
    assert resp.status_code == 200
    assert "coming in Step 7" not in html
    assert re.findall(r'<option value="(.*?)"', html) == ["", *CATEGORIES]
    assert " selected" not in html
    assert f'value="{today}" max="{today}"' in html
    assert re.search(r'<a href="/profile">Cancel</a>', html)


# --- Saving ---

def test_valid_expense_updates_profile(app, client):
    login(client)
    resp = client.post("/expenses/add", data=form())
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")

    html = client.get("/profile").get_data(as_text=True)
    assert "Expense added." in html
    assert re.findall(r'profile-stat-value">(.*?)</dd>', html) == ["₹6,544.50", "9", "Shopping"]
    assert "₹975.50" in html
    assert "Team lunch" in html

    assert "Expense added." not in client.get("/profile").get_data(as_text=True)
    assert len(expenses(app)) == 9


def test_values_are_trimmed_and_normalised(app, client):
    login(client)
    client.post("/expenses/add", data=form(
        amount=" 99.5 ", category=" Bills ", date=" 2025-1-5 ", description="  Water  ",
    ))
    saved = expenses(app)[-1]
    assert (saved["amount"], saved["category"], saved["date"], saved["description"]) == (
        99.5, "Bills", "2025-01-05", "Water",
    )


def test_blank_description_saved_as_null(app, client):
    register_and_login(client)
    client.post("/expenses/add", data=form(description="   "))
    assert expenses(app)[-1]["description"] is None
    assert 'class="expense-description">—</td>' in client.get("/profile").get_data(as_text=True)


@pytest.mark.parametrize("overrides", [
    {"amount": "0.01"},
    {"amount": "10000000"},
    {"description": "x" * 200},
])
def test_limits_are_accepted(app, client, overrides):
    login(client)
    assert client.post("/expenses/add", data=form(**overrides)).status_code == 302
    assert len(expenses(app)) == 9


def test_description_is_escaped_on_profile(client):
    login(client)
    client.post("/expenses/add", data=form(description="<script>alert(1)</script>"))
    html = client.get("/profile").get_data(as_text=True)
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html


def test_new_user_adds_first_expense(client):
    register_and_login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert re.search(r'<a href="/expenses/add"[^>]*>Add your first expense</a>', html)
    client.post("/expenses/add", data=form())
    html = client.get("/profile").get_data(as_text=True)
    assert "Team lunch" in html
    assert "Add your first expense" not in html


# --- Validation ---

REQUIRED = "Amount, category and date are required."
BAD_AMOUNT = "Please enter a valid amount."
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


@pytest.mark.parametrize("overrides, message", [
    ({"amount": ""}, REQUIRED),
    ({"category": "  "}, REQUIRED),
    ({"date": ""}, REQUIRED),
    ({"amount": "abc"}, BAD_AMOUNT),
    ({"amount": "nan"}, BAD_AMOUNT),
    ({"amount": "sNaN"}, BAD_AMOUNT),
    ({"amount": "inf"}, BAD_AMOUNT),
    ({"amount": "0"}, "Amount must be greater than zero."),
    ({"amount": "-5"}, "Amount must be greater than zero."),
    ({"amount": "1.234"}, "Amount can have at most 2 decimal places."),
    ({"amount": "10000000.01"}, "Amount must be ₹1,00,00,000 or less."),
    ({"category": "Travel"}, "Please choose a valid category."),
    ({"date": "abc"}, "Please enter a valid date."),
    ({"date": "2025-02-30"}, "Please enter a valid date."),
    ({"date": TOMORROW}, "Date cannot be in the future."),
    ({"description": "x" * 201}, "Description must be 200 characters or fewer."),
    # The first failing rule wins.
    ({"amount": "abc", "category": "Travel"}, BAD_AMOUNT),
])
def test_invalid_input_rejected(app, client, overrides, message):
    login(client)
    data = form(**overrides)
    resp = client.post("/expenses/add", data=data)
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert re.findall(r'role="alert">(.*?)</div>', html) == [message]
    for field in ("amount", "date", "description"):
        assert f'value="{data[field]}"' in html
    if data["category"] in CATEGORIES:
        assert f'<option value="{data["category"]}" selected>' in html
    assert len(expenses(app)) == 8
