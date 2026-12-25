import re

from database.db import get_db, get_user_by_email
from database.queries import get_category_breakdown


def demo_id():
    return get_user_by_email("demo@spendly.com")["id"]


def add_user(expenses=()):
    """Insert a user with the given (amount, category) expenses, return the id."""
    conn = get_db()
    try:
        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Asha Rao", "asha@example.com", "unused"),
        ).lastrowid
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
            [(user_id, amount, category, "2025-01-01") for amount, category in expenses],
        )
        conn.commit()
        return user_id
    finally:
        conn.close()


def test_seeded_user_order_and_percentages(app):
    with app.app_context():
        rows = get_category_breakdown(demo_id())
    assert [(r["name"], r["amount"]) for r in rows] == [
        ("Shopping", 2200),
        ("Bills", 1800),
        ("Food", 725.5),
        ("Health", 650),
        ("Entertainment", 499),
        ("Other", 300),
        ("Transport", 120),
    ]
    assert all(set(r) == {"name", "amount", "pct"} for r in rows)
    assert all(type(r["pct"]) is int for r in rows)
    assert sum(r["pct"] for r in rows) == 100


def test_first_category_absorbs_rounding_remainder(app):
    with app.app_context():
        rows = get_category_breakdown(add_user([(50, "Health"), (50, "Food"), (50, "Bills")]))
    assert [(r["name"], r["pct"]) for r in rows] == [("Bills", 34), ("Food", 33), ("Health", 33)]


def test_no_expenses_gives_empty_list(app):
    with app.app_context():
        assert get_category_breakdown(add_user()) == []


def test_zero_total_does_not_divide_by_zero(app):
    with app.app_context():
        assert get_category_breakdown(add_user([(0, "Food")])) == [
            {"name": "Food", "amount": 0, "pct": 0}
        ]


def test_only_own_expenses_included(app):
    with app.app_context():
        assert get_category_breakdown(add_user([(10, "Food"), (15, "Food")])) == [
            {"name": "Food", "amount": 25, "pct": 100}
        ]


def test_profile_shows_all_categories(app, client):
    with app.app_context():
        user_id = demo_id()
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
    resp = client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    names = re.findall(r'<li class="category-row [^"]*">\s*<span>(.*?)</span>', html)
    assert names == ["Shopping", "Bills", "Food", "Health", "Entertainment", "Other", "Transport"]
    pcts = [int(p) for p in re.findall(r'category-pct">(\d+)%</span>', html)]
    assert len(pcts) == 7
    assert sum(pcts) == 100
    assert [int(w) for w in re.findall(r'category-bar" width="(\d+)%"', html)] == pcts
    assert "style=" not in html
