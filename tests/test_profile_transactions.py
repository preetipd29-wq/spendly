import re

import pytest

from database.db import get_db, get_user_by_email
from database.queries import get_recent_transactions

SEEDED_NEWEST_FIRST = [
    "Dinner out", "Gift wrap and card", "New shoes", "Movie tickets",
    "Pharmacy", "Electricity bill", "Metro card top-up", "Groceries",
]


@pytest.fixture
def other_user_id(app):
    """A second user with no expenses. Inserted directly to skip slow hashing."""
    with app.app_context():
        conn = get_db()
        try:
            cur = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                ("Asha Rao", "asha@example.com", "unused"),
            )
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()


def add_expenses(user_id, rows):
    conn = get_db()
    try:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, 10, 'Food', ?, ?)",
            [(user_id, day, description) for day, description in rows],
        )
        conn.commit()
    finally:
        conn.close()


def descriptions(transactions):
    return [t["description"] for t in transactions]


def test_no_expenses_returns_empty_list(app, other_user_id):
    with app.app_context():
        assert get_recent_transactions(other_user_id) == []


def test_newest_first_with_ties_by_newest_id_and_only_own_rows(app, other_user_id):
    with app.app_context():
        add_expenses(other_user_id, [
            ("2025-01-02", "tie older id"),
            ("2025-01-03", "newest"),
            ("2025-01-01", "oldest"),
            ("2025-01-02", "tie newer id"),
        ])
        # The demo user's seeded rows must not appear here.
        assert descriptions(get_recent_transactions(other_user_id)) == [
            "newest", "tie newer id", "tie older id", "oldest",
        ]


def test_plain_dicts_with_raw_iso_date(app, other_user_id):
    with app.app_context():
        add_expenses(other_user_id, [("2025-01-02", "Lunch")])
        transactions = get_recent_transactions(other_user_id)
    assert type(transactions[0]) is dict
    assert transactions == [
        {"date": "2025-01-02", "description": "Lunch", "category": "Food", "amount": 10},
    ]


def test_limit_defaults_to_ten(app, other_user_id):
    with app.app_context():
        add_expenses(other_user_id, [(f"2025-01-{n:02}", f"Day {n}") for n in range(1, 13)])
        assert descriptions(get_recent_transactions(other_user_id)) == [
            f"Day {n}" for n in range(12, 2, -1)
        ]
        assert descriptions(get_recent_transactions(other_user_id, limit=2)) == ["Day 12", "Day 11"]


def test_profile_shows_all_seeded_transactions_newest_first(app, client):
    with app.app_context():
        demo_id = get_user_by_email("demo@spendly.com")["id"]
    with client.session_transaction() as session:
        session["user_id"] = demo_id
    resp = client.get("/profile")
    assert resp.status_code == 200
    shown = re.findall(
        r'<td role="cell" class="expense-description">(.*?)</td>', resp.get_data(as_text=True)
    )
    assert shown == SEEDED_NEWEST_FIRST
