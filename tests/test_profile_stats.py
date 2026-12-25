import re

from database.db import get_db, get_user_by_email
from database.queries import get_summary_stats


def demo_id():
    return get_user_by_email("demo@spendly.com")["id"]


def add_user(expenses=()):
    """Insert a user with (amount, category) expenses and return the new id."""
    conn = get_db()
    try:
        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Asha Rao", "asha@example.com", "unused"),
        ).lastrowid
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
            [(user_id, amount, category, "2025-01-15") for amount, category in expenses],
        )
        conn.commit()
        return user_id
    finally:
        conn.close()


def test_seeded_demo_user(app):
    with app.app_context():
        assert get_summary_stats(demo_id()) == {
            "total_spent": 6294.50,
            "transaction_count": 8,
            "top_category": "Shopping",
        }


def test_user_with_no_expenses(app):
    with app.app_context():
        assert get_summary_stats(add_user()) == {
            "total_spent": 0,
            "transaction_count": 0,
            "top_category": "—",
        }


def test_top_category_tie_broken_by_name(app):
    with app.app_context():
        # Transport ties with Food only once its two expenses are summed.
        user_id = add_user([(60, "Transport"), (40, "Transport"), (100, "Food"), (70, "Bills")])
        assert get_summary_stats(user_id)["top_category"] == "Food"


def test_only_counts_own_expenses(app):
    with app.app_context():
        user_id = add_user([(5000, "Health")])
        assert get_summary_stats(user_id) == {
            "total_spent": 5000,
            "transaction_count": 1,
            "top_category": "Health",
        }
        assert get_summary_stats(demo_id())["total_spent"] == 6294.50


def test_profile_shows_stats(app, client):
    with app.app_context():
        user_id = demo_id()
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
    resp = client.get("/profile")
    assert resp.status_code == 200
    values = re.findall(r'profile-stat-value">(.*?)</dd>', resp.get_data(as_text=True))
    assert values == ["₹6,294.50", "8", "Shopping"]
