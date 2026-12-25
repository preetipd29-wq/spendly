import re

import pytest

from database.db import get_db, get_user_by_email

DEMO = {"email": "demo@spendly.com", "password": "demo123"}


def login(client, **overrides):
    return client.post("/login", data={**DEMO, **overrides})


def register_and_login(client, name="Asha Rao"):
    client.post("/register", data={
        "name": name,
        "email": "asha@example.com",
        "password": "supersecret",
        "confirm_password": "supersecret",
    })
    login(client, email="asha@example.com", password="supersecret")


def profile_html(client):
    resp = client.get("/profile")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def cells(html, css_class):
    return re.findall(rf'<td role="cell" class="{css_class}">(.*?)</td>', html)


def test_guest_redirected_to_login(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_deleted_user_session_cleared(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 9999
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_shows_user_details_without_password_hash(app, client):
    with app.app_context():
        conn = get_db()
        conn.execute("UPDATE users SET created_at = '2025-03-09 10:00:00'")
        conn.commit()
        conn.close()
        password_hash = get_user_by_email(DEMO["email"])["password_hash"]
    login(client)
    html = profile_html(client)
    assert "Demo User" in html
    assert "demo@spendly.com" in html
    assert "Member since March 2025" in html
    assert password_hash not in html
    assert "coming in Step 4" not in html


def test_summary(client):
    login(client)
    values = re.findall(r'profile-stat-value">(.*?)</dd>', profile_html(client))
    assert values == ["₹6,294.50", "8", "Shopping"]


def test_category_breakdown_highest_first(client):
    login(client)
    rows = re.findall(
        r'<li class="category-row [^"]*">\s*<span>(.*?)</span>.*?category-amount">(.*?)</span>',
        profile_html(client), re.S,
    )
    assert rows == [
        ("Shopping", "₹2,200.00"),
        ("Bills", "₹1,800.00"),
        ("Food", "₹725.50"),
        ("Health", "₹650.00"),
        ("Entertainment", "₹499.00"),
        ("Other", "₹300.00"),
        ("Transport", "₹120.00"),
    ]


def test_initials_dates_and_category_badges(client):
    login(client)
    html = profile_html(client)
    assert re.search(r'profile-avatar"[^>]*>DU<', html)
    assert all(re.fullmatch(r"\d{2} [A-Z][a-z]{2} \d{4}", d) for d in cells(html, "expense-date"))
    assert '<span class="category-badge cat-food">Food</span>' in html


def test_single_word_name_has_one_initial(client):
    register_and_login(client, name="asha")
    assert re.search(r'profile-avatar"[^>]*>A<', profile_html(client))


def test_recent_expenses_newest_first(client):
    login(client)
    assert cells(profile_html(client), "expense-description") == [
        "Dinner out", "Gift wrap and card", "New shoes", "Movie tickets", "Pharmacy",
        "Electricity bill", "Metro card top-up", "Groceries",
    ]


@pytest.mark.parametrize("description", [None, ""])
def test_missing_description_shows_dash(app, client, description):
    with app.app_context():
        user_id = get_user_by_email(DEMO["email"])["id"]
        conn = get_db()
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, 10, "Food", "2999-01-01", description),
        )
        conn.commit()
        conn.close()
    login(client)
    assert cells(profile_html(client), "expense-description")[0] == "—"


def test_only_ten_newest_on_same_date(app, client):
    with app.app_context():
        user_id = get_user_by_email(DEMO["email"])["id"]
        conn = get_db()
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(user_id, 10, "Food", "2999-01-01", f"Same day {n}") for n in range(1, 13)],
        )
        conn.commit()
        conn.close()
    login(client)
    assert cells(profile_html(client), "expense-description") == [
        f"Same day {n}" for n in range(12, 2, -1)
    ]


def test_user_id_in_query_string_is_ignored(app, client):
    register_and_login(client)
    with app.app_context():
        demo_id = get_user_by_email(DEMO["email"])["id"]
    html = client.get(f"/profile?user_id={demo_id}").get_data(as_text=True)
    assert "Asha Rao" in html
    assert "Demo User" not in html


def test_new_user_sees_empty_state_and_no_demo_data(client):
    register_and_login(client)
    html = profile_html(client)
    assert "Asha Rao" in html
    assert re.findall(r'profile-stat-value">(.*?)</dd>', html) == ["₹0.00", "0", "—"]
    assert "No transactions yet" in html
    assert "expense-table" not in html
    assert "category-row" not in html
    assert "Demo User" not in html
    assert "Dinner out" not in html


def test_user_name_is_escaped(client):
    register_and_login(client, name="<script>alert(1)</script>")
    html = profile_html(client)
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html


def test_navbar_profile_link(client):
    assert 'href="/profile"' not in client.get("/").get_data(as_text=True)
    login(client)
    assert 'href="/profile"' in client.get("/").get_data(as_text=True)
