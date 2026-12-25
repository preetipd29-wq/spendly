"""User details and the complete /profile page.

The other sections' queries are covered in test_profile_transactions.py,
test_profile_stats.py and test_profile_categories.py.
"""
import re

from database import queries
from database.db import create_user, get_db, get_user_by_email


def sign_in(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def demo_id():
    return get_user_by_email("demo@spendly.com")["id"]


def stat_values(html):
    return re.findall(r'profile-stat-value">(.*?)</dd>', html)


def test_get_user_by_id(app):
    with app.app_context():
        user_id = demo_id()
        conn = get_db()
        conn.execute("UPDATE users SET created_at = '2026-01-15 10:00:00'")
        conn.commit()
        conn.close()
        assert queries.get_user_by_id(user_id) == {
            "name": "Demo User",
            "email": "demo@spendly.com",
            "member_since": "January 2026",
        }


def test_get_user_by_id_unknown(app):
    with app.app_context():
        assert queries.get_user_by_id(9999) is None


def test_guest_redirected_to_login(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_profile_shows_all_sections_for_demo_user(app, client):
    with app.app_context():
        sign_in(client, demo_id())
    resp = client.get("/profile")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Demo User" in html
    assert "demo@spendly.com" in html
    assert stat_values(html) == ["₹6,294.50", "8", "Shopping"]
    assert html.count('class="expense-date"') == 8
    assert html.count('class="category-row ') == 7


def test_users_only_see_their_own_data(app, client):
    with app.app_context():
        user_id = create_user("Asha Rao", "asha@example.com", "supersecret")
        conn = get_db()
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, 99, "Food", "2026-01-02", "Masala dosa"),
        )
        conn.commit()
        conn.close()
        demo = demo_id()

    sign_in(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert stat_values(html) == ["₹99.00", "1", "Food"]
    assert "Masala dosa" in html
    assert "Dinner out" not in html

    sign_in(client, demo)
    assert "Masala dosa" not in client.get("/profile").get_data(as_text=True)
