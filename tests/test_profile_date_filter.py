import re
from datetime import date

import pytest

from app import _date_presets, _parse_date_range
from database.db import get_db, get_user_by_email
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
)

MONTH = date.today().strftime("%Y-%m")  # seed_db() uses the current month
INVALID = "Please enter valid dates."
REVERSED = "Start date must be on or before end date."


@pytest.fixture
def demo_id(app):
    with app.app_context():
        return get_user_by_email("demo@spendly.com")["id"]


@pytest.fixture
def logged_in(client, demo_id):
    with client.session_transaction() as sess:
        sess["user_id"] = demo_id
    return client


def add_user(app, expenses=()):
    with app.app_context():
        conn = get_db()
        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Asha Rao", "asha@example.com", "unused"),
        ).lastrowid
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
            [(user_id, *expense) for expense in expenses],
        )
        conn.commit()
        conn.close()
    return user_id


def get_html(client, **params):
    resp = client.get("/profile", query_string=params)
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def stat_values(html):
    return re.findall(r'<dd class="profile-stat-value">(.*?)</dd>', html)


def descriptions(html):
    return re.findall(r'<td role="cell" class="expense-description">(.*?)</td>', html)


def active_presets(html):
    return re.findall(r'aria-current="true">(.*?)</a>', html)


def input_values(html):
    return re.findall(r'<input type="date"[^>]*value="(.*?)"', html)


# --- Query helpers ---

@pytest.mark.parametrize("date_from, date_to, amounts", [
    ("2026-01-10", "2026-01-20", [40, 20, 10]),
    ("2026-01-15", None, [80, 40, 20]),
    (None, "2026-01-15", [20, 10, 5]),
    ("2026-01-15", "2026-01-15", [20]),
    ("2025-01-01", "2025-12-31", []),
    (None, None, [80, 40, 20, 10, 5]),
])
def test_helpers_filter_inclusively(app, date_from, date_to, amounts):
    user_id = add_user(app, [
        (5, "Food", "2026-01-09"),
        (10, "Food", "2026-01-10"),
        (20, "Bills", "2026-01-15"),
        (40, "Health", "2026-01-20"),
        (80, "Other", "2026-01-21"),
    ])
    period = {"date_from": date_from, "date_to": date_to}
    with app.app_context():
        transactions = get_recent_transactions(user_id, **period)
        stats = get_summary_stats(user_id, **period)
        categories = get_category_breakdown(user_id, **period)
    assert [t["amount"] for t in transactions] == amounts
    assert stats["total_spent"] == sum(amounts)
    assert stats["transaction_count"] == len(amounts)
    assert sum(c["amount"] for c in categories) == sum(amounts)
    assert sum(c["pct"] for c in categories) == (100 if amounts else 0)
    assert stats["top_category"] == (categories[0]["name"] if amounts else "—")


def test_stats_count_matches_beyond_list_limit(app):
    user_id = add_user(app, [(1, "Food", "2026-01-10")] * 12)
    with app.app_context():
        assert len(get_recent_transactions(user_id, date_from="2026-01-10")) == 10
        assert get_summary_stats(user_id, date_from="2026-01-10")["transaction_count"] == 12


# --- Parsing and presets ---

@pytest.mark.parametrize("values, expected", [
    (("", ""), (None, None, None)),
    ((" ", "2026-01-31"), (None, "2026-01-31", None)),
    (("2026-1-5", ""), ("2026-01-05", None, None)),
    (("2026-01-05", "2026-01-05"), ("2026-01-05", "2026-01-05", None)),
    (("abc", ""), (None, None, INVALID)),
    (("2026-01-01", "2026-02-30"), (None, None, INVALID)),
    (("2026-01-02", "2026-01-01"), (None, None, REVERSED)),
])
def test_parse_date_range(values, expected):
    assert _parse_date_range(*values) == expected


@pytest.mark.parametrize("today, starts, end", [
    (date(2026, 1, 31), ["2026-01-01", "2025-11-01", "2025-08-01"], "2026-01-31"),
    (date(2028, 2, 10), ["2028-02-01", "2027-12-01", "2027-09-01"], "2028-02-29"),
    (date(2026, 12, 27), ["2026-12-01", "2026-10-01", "2026-07-01"], "2026-12-31"),
])
def test_presets_cover_whole_months(today, starts, end):
    *months, all_time = _date_presets(today)
    assert [p["date_from"] for p in months] == starts
    assert {p["date_to"] for p in months} == {end}
    assert (all_time["date_from"], all_time["date_to"]) == (None, None)


# --- Page ---

@pytest.mark.parametrize("params", [{}, {"from": "", "to": ""}])
def test_no_dates_shows_all_time(logged_in, params):
    html = get_html(logged_in, **params)
    assert stat_values(html) == ["₹6,294.50", "8", "Shopping"]
    assert active_presets(html) == ["All time"]


def test_custom_range(logged_in):
    first, fifth = f"{MONTH}-01", f"{MONTH}-05"
    html = get_html(logged_in, **{"from": first, "to": fifth})
    assert stat_values(html) == ["₹2,370.00", "3", "Bills"]
    assert descriptions(html) == ["Electricity bill", "Metro card top-up", "Groceries"]
    assert html.count('<li class="category-row') == 3
    assert input_values(html) == [first, fifth]
    assert active_presets(html) == []


def test_preset_links_filter_and_highlight(logged_in):
    html = get_html(logged_in)
    links = re.findall(r'<a href="([^"]*)" class="filter-preset"[^>]*>(.*?)</a>', html)
    assert [label for _, label in links] == [
        "This month", "Last 3 months", "Last 6 months", "All time",
    ]
    assert links[-1][0] == "/profile"
    for href, label in links:
        resp = logged_in.get(href.replace("&amp;", "&"))
        assert active_presets(resp.get_data(as_text=True)) == [label]


@pytest.mark.parametrize("params, message", [
    ({"from": "abc"}, INVALID),
    ({"from": "2026-02-30"}, INVALID),
    ({"from": "2026-02-02", "to": "2026-02-01"}, REVERSED),
])
def test_bad_dates_show_message_and_all_time(logged_in, params, message):
    html = get_html(logged_in, **params)
    assert f'role="alert">{message}</p>' in html
    assert stat_values(html) == ["₹6,294.50", "8", "Shopping"]
    assert active_presets(html) == ["All time"]
    assert input_values(html) == [params["from"], params.get("to", "")]


def test_bad_date_is_escaped(logged_in):
    assert "<script>x" not in get_html(logged_in, **{"from": '"><script>x</script>'})


def test_empty_period(logged_in):
    html = get_html(logged_in, to="2000-01-01")
    assert stat_values(html) == ["₹0.00", "0", "—"]
    assert "No transactions in this period" in html
    assert "No transactions yet" not in html
    assert '<a href="/profile">view all time</a>' in html


def test_new_user_empty_state_and_isolation(app, client):
    user_id = add_user(app)
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
    assert "No transactions yet" in get_html(client)
    html = get_html(client, **{"from": f"{MONTH}-01"})
    assert stat_values(html) == ["₹0.00", "0", "—"]
    assert "Groceries" not in html


def test_guest_redirected_to_login(client):
    resp = client.get("/profile?from=2026-01-01")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
