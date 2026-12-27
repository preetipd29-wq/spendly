"""Spec tests for Step 6: date filter on /profile.

Based on .claude/specs/06-date-filter-for-profile-page.md. The `app` and
`client` fixtures (temporary, seeded database per test) come from conftest.py.
Layout at 375px cannot be verified with pytest and is not covered here.
"""
import importlib
import re
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import database.db
from database import queries
from database.db import get_db

app_module = importlib.import_module("app")

ROOT = Path(__file__).resolve().parent.parent

INVALID_MSG = "Please enter valid dates."
ORDER_MSG = "Start date must be on or before end date."
PRESET_LABELS = ("This month", "Last 3 months", "Last 6 months", "All time")
DUMMY_HASH = "not-a-real-hash"

ALL_SEED = {"total": "₹6,294.50", "count": "8", "top": "Shopping"}


# ------------------------------------------------------------------ #
# HTML helpers                                                        #
# ------------------------------------------------------------------ #

class Node:
    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.parent = parent
        self.children = []

    def walk(self):
        """Yield every descendant element in document order."""
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.walk()

    def find_all(self, tag=None, cls=None):
        return [
            n for n in self.walk()
            if (tag is None or n.tag == tag)
            and (cls is None or cls in (n.attrs.get("class") or "").split())
        ]

    @property
    def text(self):
        parts = [c if isinstance(c, str) else c.text for c in self.children]
        return " ".join(" ".join(parts).split())


class TreeBuilder(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.root = Node("document")
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        node = self.current
        while node is not self.root:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


class Page:
    def __init__(self, response):
        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}"
        )
        self.html = response.get_data(as_text=True)
        builder = TreeBuilder()
        builder.feed(self.html)
        self.root = builder.root
        self.text = self.root.text

    def stat(self, label):
        for dt in self.root.find_all("dt"):
            if dt.text == label:
                return dt.parent.find_all("dd")[0].text
        raise AssertionError(f"No summary card labelled {label!r}")

    @property
    def stats(self):
        return {
            "total": self.stat("Total spent"),
            "count": self.stat("Transactions"),
            "top": self.stat("Top category"),
        }

    @property
    def transactions(self):
        """(description, amount) for each listed transaction, in page order."""
        rows = []
        for tbody in self.root.find_all("tbody"):
            for tr in tbody.find_all("tr"):
                cells = tr.find_all("td")
                rows.append((cells[1].text, cells[3].text))
        return rows

    @property
    def descriptions(self):
        return [description for description, _ in self.transactions]

    @property
    def categories(self):
        """{name: (amount, whole-number percentage)} from the breakdown."""
        result = {}
        for ul in self.root.find_all("ul", cls="category-list"):
            for li in ul.find_all("li"):
                spans = li.find_all("span")
                result[spans[0].text] = (
                    spans[1].text, int(spans[2].text.rstrip("%"))
                )
        return result

    def preset(self, label):
        matches = [a for a in self.root.find_all("a") if a.text == label]
        assert len(matches) == 1, f"Expected one {label!r} preset link"
        return matches[0]

    @property
    def highlighted(self):
        """Text of every element marked aria-current="true"."""
        return [
            n.text for n in self.root.walk()
            if n.attrs.get("aria-current") == "true"
        ]

    @property
    def alerts(self):
        return [
            n.text for n in self.root.walk() if n.attrs.get("role") == "alert"
        ]

    def date_input(self, name):
        matches = [
            i for i in self.root.find_all("input") if i.attrs.get("name") == name
        ]
        assert len(matches) == 1, f"Expected one input named {name!r}"
        return matches[0]

    def input_value(self, name):
        return self.date_input(name).attrs.get("value") or ""


# ------------------------------------------------------------------ #
# Data helpers and fixtures                                           #
# ------------------------------------------------------------------ #

@pytest.fixture(autouse=True)
def fast_seed_hash(monkeypatch):
    """Login is not under test, so skip slow hashing while seeding."""
    monkeypatch.setattr(database.db, "hash_password", lambda password: DUMMY_HASH)


def log_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


def demo_id(app):
    with app.app_context():
        conn = get_db()
        try:
            return conn.execute(
                "SELECT id FROM users WHERE email = ?", ("demo@spendly.com",)
            ).fetchone()["id"]
        finally:
            conn.close()


def make_user(app, email, expenses=()):
    """Insert a user with (amount, category, date, description) expenses."""
    with app.app_context():
        conn = get_db()
        try:
            user_id = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                ("Test User", email, DUMMY_HASH),
            ).lastrowid
            conn.executemany(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [(user_id, *expense) for expense in expenses],
            )
            conn.commit()
            return user_id
        finally:
            conn.close()


def snapshot(app):
    with app.app_context():
        conn = get_db()
        try:
            return {
                "users": [tuple(r) for r in conn.execute(
                    "SELECT * FROM users ORDER BY id")],
                "expenses": [tuple(r) for r in conn.execute(
                    "SELECT * FROM expenses ORDER BY id")],
            }
        finally:
            conn.close()


@pytest.fixture
def seed_day(app):
    """Return a function giving an ISO date within the seed data's month."""
    with app.app_context():
        conn = get_db()
        try:
            first = conn.execute("SELECT MIN(date) FROM expenses").fetchone()[0]
        finally:
            conn.close()
    return lambda day: f"{first[:7]}-{day:02d}"


@pytest.fixture
def demo_client(app, client):
    log_in(client, demo_id(app))
    return client


def get_profile(client, **params):
    """GET /profile; pass `from_` for the `from` query parameter."""
    if "from_" in params:
        params["from"] = params.pop("from_")
    return Page(client.get("/profile", query_string=params))


def freeze_today(monkeypatch, iso):
    """Make app.py see `iso` as today's date."""
    year, month, day = map(int, iso.split("-"))

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(year, month, day)

    class FrozenDateTime(datetime):
        @classmethod
        def today(cls):
            return cls(year, month, day, 12)

        @classmethod
        def now(cls, tz=None):
            return cls(year, month, day, 12, tzinfo=tz)

    monkeypatch.setattr(app_module, "date", FrozenDate, raising=False)
    monkeypatch.setattr(app_module, "datetime", FrozenDateTime, raising=False)


# Each amount is a distinct power of two, so a total identifies its rows.
BOUNDARY_EXPENSES = [
    (1.0, "Food", "2025-07-31", "jul-31"),
    (2.0, "Food", "2025-08-01", "aug-01"),
    (4.0, "Food", "2025-10-31", "oct-31"),
    (8.0, "Food", "2025-11-01", "nov-01"),
    (16.0, "Food", "2025-12-31", "dec-31"),
    (32.0, "Food", "2026-01-01", "jan-01"),
    (64.0, "Food", "2026-01-31", "jan-31"),
    (128.0, "Food", "2026-02-01", "feb-01"),
]


def assert_all_time_seed(page):
    assert page.stats == ALL_SEED, "Expected all-time summary figures"
    assert len(page.transactions) == 8, "Expected all 8 seed transactions"
    assert len(page.categories) == 7, "Expected all 7 seed categories"


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize("url", [
        "/profile?from=2026-01-01",
        "/profile?to=2026-01-31",
        "/profile?from=2026-01-01&to=2026-01-31",
        "/profile?from=abc",
        "/profile?from=2026-02-01&to=2026-01-01",
    ])
    def test_filtered_profile_logged_out_redirects_to_login(self, client, url):
        response = client.get(url)

        assert response.status_code == 302, "Expected a redirect"
        assert urlsplit(response.headers["Location"]).path == "/login"

    def test_profile_post_is_not_allowed(self, demo_client):
        response = demo_client.post("/profile", data={"from": "2026-01-01"})

        assert response.status_code == 405, "The filter is a GET on /profile"


# ------------------------------------------------------------------ #
# Filtering                                                           #
# ------------------------------------------------------------------ #

class TestFiltering:
    def test_profile_without_parameters_shows_all_time(self, demo_client):
        page = get_profile(demo_client)

        assert_all_time_seed(page)
        assert page.highlighted == ["All time"]
        assert page.alerts == [], "No error expected"

    def test_profile_with_both_blank_shows_all_time(self, demo_client):
        page = get_profile(demo_client, from_="", to="")

        assert_all_time_seed(page)
        assert page.highlighted == ["All time"]
        assert page.alerts == [], "Blank dates are not an error"

    def test_custom_range_updates_summary_cards(self, demo_client, seed_day):
        page = get_profile(demo_client, from_=seed_day(1), to=seed_day(5))

        assert page.stats == {"total": "₹2,370.00", "count": "3", "top": "Bills"}

    def test_custom_range_updates_list_and_breakdown(self, demo_client, seed_day):
        page = get_profile(demo_client, from_=seed_day(1), to=seed_day(5))

        assert page.transactions == [
            ("Electricity bill", "₹1,800.00"),
            ("Metro card top-up", "₹120.00"),
            ("Groceries", "₹450.00"),
        ], "Expected the three in-range rows, newest first"
        assert {n: a for n, (a, _) in page.categories.items()} == {
            "Bills": "₹1,800.00",
            "Food": "₹450.00",
            "Transport": "₹120.00",
        }
        assert sum(pct for _, pct in page.categories.values()) == 100

    def test_percentages_total_100_when_rounding_would_not(self, app, client):
        log_in(client, make_user(app, "thirds@example.com", [
            (10.0, "Food", "2025-03-01", "a"),
            (10.0, "Bills", "2025-03-02", "b"),
            (10.0, "Other", "2025-03-03", "c"),
            (99.0, "Health", "2025-04-01", "outside"),
        ]))

        page = get_profile(client, from_="2025-03-01", to="2025-03-31")

        assert len(page.categories) == 3, "Out-of-range category leaked in"
        assert sum(pct for _, pct in page.categories.values()) == 100

    def test_same_start_and_end_date_shows_that_day_only(
            self, demo_client, seed_day):
        page = get_profile(demo_client, from_=seed_day(5), to=seed_day(5))

        assert page.descriptions == ["Electricity bill"]
        assert page.stats == {"total": "₹1,800.00", "count": "1", "top": "Bills"}

    def test_range_includes_both_end_dates_and_nothing_outside(self, app, client):
        log_in(client, make_user(app, "edges@example.com", BOUNDARY_EXPENSES))

        page = get_profile(client, from_="2025-11-01", to="2026-01-31")

        assert page.descriptions == ["jan-31", "jan-01", "dec-31", "nov-01"]
        assert page.stat("Total spent") == "₹120.00"

    def test_only_from_includes_that_date_onwards(self, demo_client, seed_day):
        page = get_profile(demo_client, from_=seed_day(10))

        assert page.descriptions == [
            "Dinner out", "Gift wrap and card", "New shoes", "Movie tickets",
        ]
        assert page.stats == {
            "total": "₹3,274.50", "count": "4", "top": "Shopping",
        }

    def test_only_to_includes_up_to_that_date(self, demo_client, seed_day):
        page = get_profile(demo_client, to=seed_day(5))

        assert page.descriptions == [
            "Electricity bill", "Metro card top-up", "Groceries",
        ]
        assert page.stats == {"total": "₹2,370.00", "count": "3", "top": "Bills"}

    @pytest.mark.parametrize("params", [
        {"from_": "2026-1-5", "to": "2026-1-5"},
        {"from_": "2026-01-5", "to": "2026-1-05"},
    ])
    def test_unpadded_dates_are_normalised(self, app, client, params):
        log_in(client, make_user(app, "pad@example.com", [
            (1.0, "Food", "2026-01-04", "before"),
            (2.0, "Food", "2026-01-05", "on-the-day"),
            (4.0, "Food", "2026-01-06", "after"),
        ]))

        page = get_profile(client, **params)

        assert page.descriptions == ["on-the-day"]
        assert page.input_value("from") == "2026-01-05"
        assert page.input_value("to") == "2026-01-05"
        assert page.alerts == []

    def test_leap_day_is_a_valid_date(self, app, client):
        log_in(client, make_user(app, "leap@example.com", [
            (5.0, "Food", "2028-02-29", "leap"),
            (7.0, "Food", "2028-03-01", "march"),
        ]))

        page = get_profile(client, from_="2028-02-29", to="2028-02-29")

        assert page.descriptions == ["leap"]
        assert page.alerts == []

    def test_list_is_limited_to_10_but_totals_cover_whole_period(
            self, app, client):
        expenses = [
            (100.0, "Food", f"2025-05-{day:02d}", f"may-{day:02d}")
            for day in range(1, 12)
        ]
        # The oldest row is off the list but must still decide the breakdown.
        expenses.append((5000.0, "Bills", "2025-05-01", "oldest-big"))
        expenses.append((9999.0, "Other", "2025-06-01", "outside"))
        log_in(client, make_user(app, "many@example.com", expenses))

        page = get_profile(client, from_="2025-05-01", to="2025-05-31")

        assert len(page.transactions) == 10, "List keeps its limit of 10"
        assert page.descriptions[0] == "may-11", "Newest first"
        assert page.stats == {"total": "₹6,100.00", "count": "12", "top": "Bills"}
        assert {n: a for n, (a, _) in page.categories.items()} == {
            "Bills": "₹5,000.00", "Food": "₹1,100.00",
        }


# ------------------------------------------------------------------ #
# Empty states                                                        #
# ------------------------------------------------------------------ #

class TestEmptyStates:
    @pytest.mark.parametrize("params", [
        {"from_": "2001-01-01", "to": "2001-01-31"},
        {"from_": "2999-01-01"},
        {"to": "2001-01-31"},
    ])
    def test_period_with_no_matches_shows_filtered_empty_state(
            self, demo_client, params):
        page = get_profile(demo_client, **params)

        assert page.stats == {"total": "₹0.00", "count": "0", "top": "—"}
        assert page.transactions == []
        assert page.categories == {}
        assert "No transactions in this period" in page.text
        assert "No transactions yet" not in page.text

    def test_filtered_empty_state_links_back_to_all_time(self, demo_client):
        page = get_profile(demo_client, from_="2001-01-01", to="2001-01-31")
        after_message = page.html.split("No transactions in this period", 1)[1]
        builder = TreeBuilder()
        builder.feed(after_message)

        links = [a.attrs.get("href") for a in builder.root.find_all("a")]

        assert "/profile" in links, "Expected an all-time link in empty state"
        assert_all_time_seed(Page(demo_client.get("/profile")))

    def test_new_user_unfiltered_sees_no_transactions_yet(self, app, client):
        log_in(client, make_user(app, "new@example.com"))

        page = get_profile(client)

        assert "No transactions yet" in page.text
        assert "No transactions in this period" not in page.text
        assert page.stats == {"total": "₹0.00", "count": "0", "top": "—"}

    def test_new_user_filtered_sees_period_empty_state(self, app, client):
        log_in(client, make_user(app, "new@example.com"))

        page = get_profile(client, from_="2026-01-01")

        assert "No transactions in this period" in page.text
        assert "No transactions yet" not in page.text

    def test_new_user_invalid_filter_is_treated_as_unfiltered(self, app, client):
        log_in(client, make_user(app, "new@example.com"))

        page = get_profile(client, from_="abc")

        assert page.alerts == [INVALID_MSG]
        assert "No transactions yet" in page.text


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

class TestValidation:
    @pytest.mark.parametrize("bad", [
        "abc",
        "2026-02-30",
        "2026-02-29",
        "2026-13-01",
        "2026-00-10",
        "05-01-2026",
        "2026/01/05",
        "2026-01-05T10:00:00",
        "2026-01-01' OR '1'='1",
        "'; DROP TABLE expenses; --",
        "9" * 5000,
    ], ids=[
        "text", "feb-30", "feb-29-non-leap", "month-13", "month-0",
        "day-first", "slashes", "datetime", "sql-or", "sql-drop", "very-long",
    ])
    @pytest.mark.parametrize("field", ["from", "to"])
    def test_invalid_date_shows_message_and_all_time(
            self, app, demo_client, field, bad):
        before = snapshot(app)

        page = get_profile(demo_client, **{field: bad})

        assert page.alerts == [INVALID_MSG]
        assert_all_time_seed(page)
        assert snapshot(app) == before, "Bad input must not change data"

    @pytest.mark.parametrize("bad_field", ["from", "to"])
    def test_one_invalid_date_discards_the_valid_one_too(
            self, demo_client, seed_day, bad_field):
        params = {"from": seed_day(5), "to": seed_day(5)}
        params[bad_field] = "abc"

        page = get_profile(demo_client, **params)

        assert page.alerts == [INVALID_MSG]
        assert_all_time_seed(page)

    def test_start_after_end_shows_message_and_all_time(
            self, demo_client, seed_day):
        page = get_profile(demo_client, from_=seed_day(6), to=seed_day(5))

        assert page.alerts == [ORDER_MSG]
        assert_all_time_seed(page)


# ------------------------------------------------------------------ #
# Presets                                                             #
# ------------------------------------------------------------------ #

# today, last day of month, starts of: this month, last 3, last 6
PRESET_CASES = [
    ("2026-06-15", "2026-06-30", "2026-06-01", "2026-04-01", "2026-01-01"),
    ("2026-01-15", "2026-01-31", "2026-01-01", "2025-11-01", "2025-08-01"),
    ("2026-03-31", "2026-03-31", "2026-03-01", "2026-01-01", "2025-10-01"),
    ("2028-02-10", "2028-02-29", "2028-02-01", "2027-12-01", "2027-09-01"),
    ("2026-12-01", "2026-12-31", "2026-12-01", "2026-10-01", "2026-07-01"),
]


class TestPresets:
    @pytest.mark.parametrize(
        "today, end, month_start, three_start, six_start", PRESET_CASES)
    def test_preset_links_cover_whole_calendar_months(
            self, demo_client, monkeypatch,
            today, end, month_start, three_start, six_start):
        freeze_today(monkeypatch, today)

        page = get_profile(demo_client)

        expected = {
            "This month": month_start,
            "Last 3 months": three_start,
            "Last 6 months": six_start,
        }
        for label, start in expected.items():
            url = urlsplit(page.preset(label).attrs["href"])
            assert url.path == "/profile", f"{label} should link to /profile"
            assert parse_qs(url.query) == {"from": [start], "to": [end]}, label
        assert page.preset("All time").attrs["href"] == "/profile"

    @pytest.mark.parametrize("label, total, count", [
        ("This month", "₹96.00", "2"),
        ("Last 3 months", "₹120.00", "4"),
        ("Last 6 months", "₹126.00", "6"),
        ("All time", "₹255.00", "8"),
    ])
    def test_following_preset_filters_and_highlights_it(
            self, app, client, monkeypatch, label, total, count):
        freeze_today(monkeypatch, "2026-01-15")
        log_in(client, make_user(app, "preset@example.com", BOUNDARY_EXPENSES))
        href = get_profile(client).preset(label).attrs["href"]

        page = Page(client.get(href))

        assert page.stat("Total spent") == total
        assert page.stat("Transactions") == count
        assert page.highlighted == [label], "Only the clicked preset"
        assert page.preset(label).attrs.get("aria-current") == "true"

    @pytest.mark.parametrize("days", [(1, 5), (5, 5), (10, None), (None, 5)])
    def test_custom_range_highlights_no_preset(
            self, demo_client, seed_day, days):
        params = {
            key: seed_day(day)
            for key, day in zip(("from", "to"), days) if day is not None
        }

        page = get_profile(demo_client, **params)

        assert page.highlighted == []


# ------------------------------------------------------------------ #
# Filter bar markup                                                   #
# ------------------------------------------------------------------ #

class TestFilterBar:
    def test_filter_bar_sits_between_header_and_summary_cards(
            self, demo_client):
        html = get_profile(demo_client).html

        header = html.index("demo@spendly.com")
        cards = html.index("Total spent")
        for marker in ("This month", 'name="from"', 'name="to"'):
            assert header < html.index(marker) < cards, marker

    def test_custom_range_is_a_labelled_get_form(self, demo_client):
        page = get_profile(demo_client)
        forms = [
            f for f in page.root.find_all("form")
            if any(i.attrs.get("name") == "from" for i in f.find_all("input"))
        ]

        assert len(forms) == 1, "Expected one date filter form"
        form = forms[0]
        assert form.attrs.get("method", "get").lower() == "get"
        assert urlsplit(form.attrs.get("action", "")).path == "/profile"
        for name in ("from", "to"):
            field = page.date_input(name)
            assert field.attrs.get("type") == "date"
            wrapped = field.parent.tag == "label" and field.parent.text
            referenced = any(
                label.attrs.get("for") == field.attrs.get("id") and label.text
                for label in form.find_all("label") if field.attrs.get("id")
            )
            assert wrapped or referenced, f"Input {name!r} needs a label"
        assert any(b.text == "Apply" for b in form.find_all("button")) or any(
            i.attrs.get("value") == "Apply" for i in form.find_all("input")
        ), "Expected an Apply button"

    def test_applied_dates_stay_in_inputs_after_refresh(
            self, demo_client, seed_day):
        url = f"/profile?from={seed_day(1)}&to={seed_day(5)}"

        first = Page(demo_client.get(url))
        second = Page(demo_client.get(url))

        for page in (first, second):
            assert page.input_value("from") == seed_day(1)
            assert page.input_value("to") == seed_day(5)
            assert page.stat("Total spent") == "₹2,370.00"

    def test_one_sided_filter_leaves_other_input_empty(
            self, demo_client, seed_day):
        page = get_profile(demo_client, from_=seed_day(10))

        assert page.input_value("from") == seed_day(10)
        assert page.input_value("to") == ""

    def test_script_in_date_parameter_is_not_reflected_unescaped(
            self, demo_client):
        payload = '"><script>alert(1)</script>'

        page = get_profile(demo_client, from_=payload)

        assert payload not in page.html, "Query value must be escaped"
        assert page.alerts == [INVALID_MSG]

    @pytest.mark.parametrize("params", [
        {}, {"from_": "abc"}, {"from_": "2001-01-01", "to": "2001-01-02"},
    ])
    def test_page_has_no_inline_styles(self, demo_client, params):
        page = get_profile(demo_client, **params)

        assert not [n.tag for n in page.root.walk() if "style" in n.attrs]


# ------------------------------------------------------------------ #
# Data isolation and side effects                                     #
# ------------------------------------------------------------------ #

class TestIsolationAndSideEffects:
    @pytest.mark.parametrize("sides", [(), ("from",), ("to",), ("from", "to")])
    def test_view_never_includes_another_users_expenses(
            self, app, demo_client, seed_day, sides):
        other = make_user(app, "other@example.com", [
            (99999.0, "Health", seed_day(3), "other-secret"),
        ])
        values = {"from": seed_day(1), "to": seed_day(5)}
        params = {side: values[side] for side in sides}
        # A user_id in the query string must be ignored.
        params["user_id"] = other

        page = get_profile(demo_client, **params)

        assert "other-secret" not in page.html
        assert "99,999" not in page.html
        assert page.transactions, "Demo user's own rows should still show"

    def test_viewing_filtered_pages_does_not_change_data(
            self, app, demo_client, seed_day):
        before = snapshot(app)

        for query in (
            "",
            f"?from={seed_day(1)}&to={seed_day(5)}",
            f"?from={seed_day(5)}",
            f"?to={seed_day(5)}",
            "?from=2001-01-01&to=2001-01-02",
            "?from=abc",
            f"?from={seed_day(6)}&to={seed_day(5)}",
        ):
            response = demo_client.get("/profile" + query)
            assert response.status_code == 200, query

        assert snapshot(app) == before, "Viewing must be read-only"


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

HELPERS = [
    queries.get_summary_stats,
    queries.get_recent_transactions,
    queries.get_category_breakdown,
]


class TestQueryHelpers:
    @pytest.mark.parametrize("helper", HELPERS)
    def test_helper_without_dates_is_unfiltered(self, app, helper):
        user_id = demo_id(app)
        with app.app_context():
            plain = helper(user_id)
            explicit_none = helper(user_id, date_from=None, date_to=None)
            wide = helper(user_id, date_from="0001-01-01", date_to="9999-12-31")

        assert plain == explicit_none == wide

    def test_helpers_apply_inclusive_dates(self, app):
        user_id = make_user(app, "helpers@example.com", BOUNDARY_EXPENSES)
        period = {"date_from": "2025-11-01", "date_to": "2026-01-31"}
        with app.app_context():
            stats = queries.get_summary_stats(user_id, **period)
            rows = queries.get_recent_transactions(user_id, **period)
            breakdown = queries.get_category_breakdown(user_id, **period)

        assert stats["total_spent"] == 120.0
        assert stats["transaction_count"] == 4
        assert [r["description"] for r in rows] == [
            "jan-31", "jan-01", "dec-31", "nov-01",
        ]
        assert [(c["name"], c["amount"], c["pct"]) for c in breakdown] == [
            ("Food", 120.0, 100),
        ]

    @pytest.mark.parametrize("helper", HELPERS)
    @pytest.mark.parametrize("field", ["date_from", "date_to"])
    def test_helper_treats_sql_in_date_as_data(self, app, helper, field):
        user_id = make_user(app, "mine@example.com")
        before = snapshot(app)

        with app.app_context():
            result = helper(user_id, **{field: "' OR 1=1; DROP TABLE users; --"})

        # This user owns nothing, so injected SQL must not widen the result.
        if helper is queries.get_summary_stats:
            assert result["transaction_count"] == 0
        else:
            assert result == []
        assert snapshot(app) == before

    def test_queries_module_has_no_flask_imports(self):
        source = (ROOT / "database" / "queries.py").read_text(encoding="utf-8")

        assert not re.search(r"^\s*(from|import)\s+flask", source, re.MULTILINE)


class TestStylesheet:
    def test_profile_css_has_no_hardcoded_hex_colours(self):
        css = (ROOT / "static" / "css" / "profile.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

        found = re.findall(r":[^;{}]*?(#[0-9a-fA-F]{3,8})\b(?=[^{}]*[;}])", css)

        assert not found, f"Use CSS variables instead of {found}"
