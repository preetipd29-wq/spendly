"""Spec tests for Step 7, Add Expense (.claude/specs/07-add-expense.md).

Uses the `app` and `client` fixtures from conftest.py: a temporary database
seeded with demo@spendly.com and 8 expenses dated in the current month.
"""
import re
import sqlite3
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import pytest

from database.db import CATEGORIES, create_expense, get_db, get_user_by_email

ROOT = Path(__file__).resolve().parent.parent

ADD_URL = "/expenses/add"
SEED_COUNT = 8

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)
LAST_YEAR = TODAY.year - 1

REQUIRED = "Amount, category and date are required."
BAD_AMOUNT = "Please enter a valid amount."
NOT_POSITIVE = "Amount must be greater than zero."
TOO_PRECISE = "Amount can have at most 2 decimal places."
TOO_LARGE = "Amount must be ₹1,00,00,000 or less."
BAD_CATEGORY = "Please choose a valid category."
BAD_DATE = "Please enter a valid date."
FUTURE_DATE = "Date cannot be in the future."
LONG_DESCRIPTION = "Description must be 200 characters or fewer."


# ------------------------------------------------------------------ #
# Helpers and fixtures                                               #
# ------------------------------------------------------------------ #

def form_data(**overrides):
    data = {
        "amount": "250.00",
        "category": "Food",
        "date": TODAY.isoformat(),
        "description": "Team lunch",
    }
    data.update(overrides)
    return data


def all_expenses(app):
    with app.app_context():
        conn = get_db()
        try:
            rows = conn.execute("SELECT * FROM expenses ORDER BY id").fetchall()
        finally:
            conn.close()
    return [dict(row) for row in rows]


def only_new_expense(app):
    rows = all_expenses(app)
    assert len(rows) == SEED_COUNT + 1, "Expected exactly one new expense"
    return rows[-1]


def user_id_for(app, email):
    with app.app_context():
        return get_user_by_email(email)["id"]


def log_in_as(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


@pytest.fixture
def demo_id(app):
    return user_id_for(app, "demo@spendly.com")


@pytest.fixture
def auth_client(client, demo_id):
    """The seeded demo user, logged in without paying for another hash check."""
    log_in_as(client, demo_id)
    return client


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.raw_text = ""

    @property
    def text(self):
        return " ".join(self.raw_text.split())

    def inside(self, other):
        node = self.parent
        while node is not None:
            if node is other:
                return True
            node = node.parent
        return False


class Page(HTMLParser):
    """Flat, document-ordered list of the elements in a response."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "source", "track", "wbr"}

    def __init__(self, response):
        super().__init__()
        self.html = response.get_data(as_text=True)
        self.nodes = []
        self._open = []
        self.feed(self.html)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self._open[-1] if self._open else None)
        self.nodes.append(node)
        if tag not in self.VOID:
            self._open.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index].tag == tag:
                del self._open[index:]
                return

    def handle_data(self, data):
        for node in self._open:
            node.raw_text += data

    def find_all(self, tag=None, within=None, **attrs):
        return [
            node for node in self.nodes
            if (tag is None or node.tag == tag)
            and (within is None or node.inside(within))
            and all(node.attrs.get(key) == value for key, value in attrs.items())
        ]

    def one(self, tag=None, within=None, **attrs):
        found = self.find_all(tag, within, **attrs)
        assert len(found) == 1, f"Expected one <{tag}> {attrs}, found {len(found)}"
        return found[0]

    @property
    def form(self):
        return self.one("form", action=ADD_URL)

    def field(self, name):
        tag = "select" if name == "category" else "input"
        return self.one(tag, within=self.form, name=name)

    def value(self, name):
        return self.field(name).attrs.get("value") or ""

    def options(self):
        return self.find_all("option", within=self.field("category"))

    def selected_categories(self):
        return [
            o.attrs.get("value", o.text) for o in self.options() if "selected" in o.attrs
        ]


# The profile markup below already exists from Steps 4 and 5.

def profile_stats(html):
    """[total spent, transaction count, top category]."""
    return [v.strip() for v in re.findall(r'profile-stat-value">(.*?)</dd>', html, re.S)]


def profile_descriptions(html):
    cells = re.findall(r'class="expense-description">(.*?)</td>', html, re.S)
    return [cell.strip() for cell in cells]


def profile_category_amounts(html):
    return dict(re.findall(
        r'<li class="category-row [^"]*">\s*<span>(.*?)</span>.*?category-amount">(.*?)</span>',
        html,
        re.S,
    ))


# ------------------------------------------------------------------ #
# Access                                                             #
# ------------------------------------------------------------------ #

class TestAccess:
    def test_get_logged_out_redirects_to_login(self, client):
        response = client.get(ADD_URL)

        assert response.status_code == 302, "Guests must be redirected"
        assert response.location.endswith("/login"), "Guests go to /login"

    def test_post_logged_out_redirects_to_login_and_saves_nothing(self, app, client, demo_id):
        response = client.post(ADD_URL, data=form_data(user_id=str(demo_id)))

        assert response.status_code == 302, "Guests must be redirected"
        assert response.location.endswith("/login"), "Guests go to /login"
        assert len(all_expenses(app)) == SEED_COUNT, "A guest POST must save nothing"

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_deleted_user_session_is_cleared_and_redirected(self, app, client, method):
        log_in_as(client, 9999)

        response = client.open(
            ADD_URL, method=method, data=form_data() if method == "POST" else None
        )

        assert response.status_code == 302, "A stale session must be redirected"
        assert response.location.endswith("/login"), "A stale session goes to /login"
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "The stale session must be cleared"
        assert len(all_expenses(app)) == SEED_COUNT, "Nothing may be saved"


# ------------------------------------------------------------------ #
# The form and the links to it                                       #
# ------------------------------------------------------------------ #

class TestForm:
    def test_get_shows_form_as_specified(self, app, auth_client):
        response = auth_client.get(ADD_URL)
        page = Page(response)

        assert response.status_code == 200, "The form should render"
        assert "coming in Step 7" not in page.html, "Placeholder must be gone"
        assert page.find_all("nav"), "The page should extend base.html"
        assert page.form.attrs.get("method", "").lower() == "post", "Form must POST"

        amount = page.field("amount")
        assert amount.attrs.get("type") == "number"
        assert amount.attrs.get("min") == "0.01"
        assert amount.attrs.get("step") == "0.01"
        assert "required" in amount.attrs, "Amount is required"

        assert "required" in page.field("category").attrs, "Category is required"
        options = page.options()
        assert options[0].attrs.get("value") == "", "First option must be empty"
        assert options[0].text == "Choose a category"
        assert [o.attrs.get("value", o.text) for o in options[1:]] == CATEGORIES
        assert len(options) == 8, "Placeholder plus all 7 categories"
        assert page.selected_categories() in ([], [""]), "No category is preselected"

        spent_on = page.field("date")
        assert spent_on.attrs.get("type") == "date"
        assert spent_on.attrs.get("value") == TODAY.isoformat(), "Defaults to today"
        assert spent_on.attrs.get("max") == TODAY.isoformat(), "Max is today"
        assert "required" in spent_on.attrs, "Date is required"

        description = page.field("description")
        assert description.attrs.get("type") == "text"
        assert description.attrs.get("maxlength") == "200"
        assert "required" not in description.attrs, "Description is optional"

        labels = {}
        for name in ("amount", "category", "date", "description"):
            field = page.field(name)
            matching = [
                label for label in page.find_all("label")
                if (field.attrs.get("id") and label.attrs.get("for") == field.attrs["id"])
                or field.inside(label)
            ]
            assert matching, f"{name} needs a label"
            labels[name] = matching[0].text
        assert labels["amount"] == "Amount (₹)"
        assert labels["description"] == "Description (optional)"

        submits = [
            b for b in page.find_all("button", within=page.form)
            if b.attrs.get("type", "submit") == "submit"
        ]
        assert [b.text for b in submits] == ["Add expense"], "Submit button text"
        assert not page.find_all(role="alert"), "No error on first load"
        for nav in page.find_all("nav"):
            assert not page.find_all("a", within=nav, href=ADD_URL), "No navbar link"
        assert len(all_expenses(app)) == SEED_COUNT, "GET must not save anything"

    def test_cancel_link_returns_to_profile_without_saving(self, app, auth_client):
        page = Page(auth_client.get(ADD_URL))
        cancel = [a for a in page.find_all("a") if a.text == "Cancel"]

        assert len(cancel) == 1, "Expected one Cancel link"
        assert cancel[0].attrs.get("href") == "/profile", "Cancel goes to /profile"
        assert auth_client.get(cancel[0].attrs["href"]).status_code == 200
        assert len(all_expenses(app)) == SEED_COUNT, "Cancel must save nothing"

    def test_category_options_and_validation_both_follow_categories(self, app, auth_client):
        original = list(CATEGORIES)
        CATEGORIES.append("Pets")
        try:
            page = Page(auth_client.get(ADD_URL))
            response = auth_client.post(ADD_URL, data=form_data(category="Pets"))
        finally:
            CATEGORIES[:] = original

        assert "Pets" in [o.attrs.get("value", o.text) for o in page.options()], (
            "Options must come from CATEGORIES"
        )
        assert response.status_code == 302, "Validation must use CATEGORIES"
        assert only_new_expense(app)["category"] == "Pets"

    def test_profile_header_links_to_add_expense(self, auth_client):
        page = Page(auth_client.get("/profile"))

        links = page.find_all("a", href=ADD_URL)
        assert "Add expense" in [a.text for a in links], "Profile needs the button"

    def test_new_files_use_no_hex_colours_or_inline_styles(self):
        hex_colour = re.compile(
            r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b"
        )
        for name in (
            "templates/add_expense.html",
            "templates/profile.html",
            "static/css/profile.css",
        ):
            source = (ROOT / name).read_text(encoding="utf-8")
            assert not hex_colour.findall(source), f"Hardcoded hex colour in {name}"
            if name.endswith(".html"):
                assert not re.search(r"\sstyle\s*=|<style\b", source), (
                    f"Inline style in {name}"
                )


# ------------------------------------------------------------------ #
# Saving                                                             #
# ------------------------------------------------------------------ #

class TestSave:
    def test_valid_post_saves_and_updates_profile_once(self, app, auth_client, demo_id):
        response = auth_client.post(ADD_URL, data=form_data())

        assert response.status_code == 302, "Success must redirect"
        assert response.location.endswith("/profile"), "Success goes to /profile"
        row = only_new_expense(app)
        assert row["user_id"] == demo_id
        assert row["amount"] == 250.0
        assert row["category"] == "Food"
        assert row["date"] == TODAY.isoformat()
        assert row["description"] == "Team lunch"

        first = auth_client.get("/profile").get_data(as_text=True)
        assert "Expense added." in first, "Success message must be flashed"
        assert profile_stats(first)[:2] == ["₹6,544.50", "9"]
        assert profile_category_amounts(first)["Food"] == "₹975.50"
        assert "Team lunch" in profile_descriptions(first)

        refreshed = auth_client.get("/profile").get_data(as_text=True)
        assert "Expense added." not in refreshed, "Flash shows only once"
        assert profile_stats(refreshed)[:2] == ["₹6,544.50", "9"]
        assert len(all_expenses(app)) == SEED_COUNT + 1, "Refresh must not re-save"

    @pytest.mark.parametrize("description", ["", "   "], ids=["empty", "spaces"])
    def test_blank_description_is_stored_as_null_and_shown_as_dash(
        self, app, auth_client, description
    ):
        response = auth_client.post(ADD_URL, data=form_data(description=description))

        assert response.status_code == 302, "Description is optional"
        assert only_new_expense(app)["description"] is None, "Blank means NULL"
        html = auth_client.get("/profile").get_data(as_text=True)
        assert profile_descriptions(html).count("—") == 1, "Shown as a dash"

    def test_surrounding_whitespace_is_trimmed_from_every_field(self, app, auth_client):
        data = {
            "amount": "  12.50  ",
            "category": "  Bills ",
            "date": f" {TODAY.isoformat()} ",
            "description": "  Water bill  ",
        }

        response = auth_client.post(ADD_URL, data=data)

        assert response.status_code == 302, "Padded values are valid once trimmed"
        row = only_new_expense(app)
        assert (row["amount"], row["category"], row["date"], row["description"]) == (
            12.5, "Bills", TODAY.isoformat(), "Water bill"
        )

    @pytest.mark.parametrize("amount", ["0.01", "10000000.00"], ids=["minimum", "one-crore"])
    def test_amount_at_the_limits_is_accepted(self, app, auth_client, amount):
        response = auth_client.post(ADD_URL, data=form_data(amount=amount))

        assert response.status_code == 302, f"{amount} is within range"
        assert only_new_expense(app)["amount"] == float(amount)

    def test_every_category_is_accepted(self, app, auth_client):
        for category in CATEGORIES:
            response = auth_client.post(ADD_URL, data=form_data(category=category))
            assert response.status_code == 302, f"{category} should be accepted"

        saved = [row["category"] for row in all_expenses(app)[SEED_COUNT:]]
        assert saved == CATEGORIES

    def test_unpadded_past_date_is_stored_as_iso(self, app, auth_client):
        response = auth_client.post(ADD_URL, data=form_data(date=f"{LAST_YEAR}-1-5"))

        assert response.status_code == 302, "An unpadded date is valid"
        assert only_new_expense(app)["date"] == f"{LAST_YEAR}-01-05"

    def test_description_of_200_characters_after_trimming_is_accepted(
        self, app, auth_client
    ):
        response = auth_client.post(
            ADD_URL, data=form_data(description="  " + "x" * 200 + "  ")
        )

        assert response.status_code == 302, "200 characters is allowed"
        assert only_new_expense(app)["description"] == "x" * 200

    def test_posted_user_id_is_ignored(self, app, auth_client, demo_id):
        with app.app_context():
            conn = get_db()
            try:
                other_id = conn.execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    ("Other User", "other@example.com", "unused"),
                ).lastrowid
                conn.commit()
            finally:
                conn.close()

        response = auth_client.post(ADD_URL, data=form_data(user_id=str(other_id)))

        assert response.status_code == 302
        assert only_new_expense(app)["user_id"] == demo_id, "User comes from session"

    def test_script_description_is_shown_as_plain_text(self, app, auth_client):
        payload = "<script>alert(1)</script>"

        auth_client.post(ADD_URL, data=form_data(description=payload))

        assert only_new_expense(app)["description"] == payload, "Stored as typed"
        html = auth_client.get("/profile").get_data(as_text=True)
        assert payload not in html, "User data must not be rendered as markup"
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html, "Shown escaped"

    def test_sql_in_description_is_stored_literally(self, app, auth_client):
        payload = "x'); DROP TABLE expenses; --"

        response = auth_client.post(ADD_URL, data=form_data(description=payload))

        assert response.status_code == 302
        assert only_new_expense(app)["description"] == payload

    def test_new_user_can_add_first_expense_from_empty_state(self, app, client):
        credentials = {"email": "new@example.com", "password": "password123"}
        client.post(
            "/register",
            data={"name": "New User", "confirm_password": "password123", **credentials},
        )
        client.post("/login", data=credentials)

        profile = Page(client.get("/profile"))
        links = [a for a in profile.find_all("a") if a.text == "Add your first expense"]
        assert len(links) == 1, "Empty state needs the link"
        assert links[0].attrs.get("href") == ADD_URL
        assert client.get(ADD_URL).status_code == 200

        response = client.post(
            ADD_URL, data=form_data(description="First one"), follow_redirects=True
        )
        html = response.get_data(as_text=True)

        assert response.request.path == "/profile"
        assert "Expense added." in html
        assert profile_stats(html) == ["₹250.00", "1", "Food"]
        assert profile_descriptions(html) == ["First one"]
        assert only_new_expense(app)["user_id"] == user_id_for(app, "new@example.com")


# ------------------------------------------------------------------ #
# Validation                                                         #
# ------------------------------------------------------------------ #

INVALID = [
    pytest.param({"amount": ""}, REQUIRED, id="blank-amount"),
    pytest.param({"amount": "   "}, REQUIRED, id="spaces-amount"),
    pytest.param({"category": ""}, REQUIRED, id="blank-category"),
    pytest.param({"date": ""}, REQUIRED, id="blank-date"),
    pytest.param({"amount": "abc"}, BAD_AMOUNT, id="amount-text"),
    pytest.param({"amount": "nan"}, BAD_AMOUNT, id="amount-nan"),
    pytest.param({"amount": "inf"}, BAD_AMOUNT, id="amount-inf"),
    pytest.param({"amount": "0"}, NOT_POSITIVE, id="amount-zero"),
    pytest.param({"amount": "-5"}, NOT_POSITIVE, id="amount-negative"),
    pytest.param({"amount": "10.005"}, TOO_PRECISE, id="amount-3-decimals"),
    pytest.param({"amount": "10000000.01"}, TOO_LARGE, id="amount-over-crore"),
    pytest.param({"category": "Travel"}, BAD_CATEGORY, id="category-unknown"),
    pytest.param({"category": "food"}, BAD_CATEGORY, id="category-wrong-case"),
    pytest.param({"date": "not-a-date"}, BAD_DATE, id="date-malformed"),
    pytest.param({"date": f"{LAST_YEAR}-02-30"}, BAD_DATE, id="date-impossible"),
    pytest.param({"date": TOMORROW.isoformat()}, FUTURE_DATE, id="date-tomorrow"),
    pytest.param({"description": "x" * 201}, LONG_DESCRIPTION, id="description-201"),
    # Two faults at once: only the earlier check in the spec's table is reported.
    pytest.param({"amount": "abc", "date": ""}, REQUIRED,
                 id="order-required-before-amount"),
    pytest.param({"amount": "-1.234"}, NOT_POSITIVE,
                 id="order-positive-before-decimals"),
    pytest.param({"amount": "10000000.001"}, TOO_PRECISE,
                 id="order-decimals-before-maximum"),
    pytest.param({"amount": "20000000", "category": "Travel"}, TOO_LARGE,
                 id="order-amount-before-category"),
    pytest.param({"category": "Travel", "date": "not-a-date"}, BAD_CATEGORY,
                 id="order-category-before-date"),
    pytest.param({"date": TOMORROW.isoformat(), "description": "x" * 201}, FUTURE_DATE,
                 id="order-date-before-description"),
]


@pytest.mark.parametrize("overrides, message", INVALID)
def test_invalid_post_shows_first_error_keeps_values_and_saves_nothing(
    app, auth_client, overrides, message
):
    data = form_data(**overrides)

    response = auth_client.post(ADD_URL, data=data)
    page = Page(response)

    assert response.status_code == 200, "Errors re-render the form"
    alerts = page.find_all(role="alert")
    assert [a.text for a in alerts] == [message], "Only the first error is shown"
    assert page.nodes.index(alerts[0]) < page.nodes.index(page.form), (
        "Error sits above the form"
    )

    for name in ("amount", "date", "description"):
        assert page.value(name).strip() == data[name].strip(), f"{name} must be kept"
    if data["category"] in CATEGORIES:
        assert page.selected_categories() == [data["category"]], "Category is kept"
    else:
        assert page.selected_categories() in ([], [""]), "No other category is picked"

    assert len(all_expenses(app)) == SEED_COUNT, "Nothing may be saved"


def test_post_with_no_fields_reports_required(app, auth_client):
    response = auth_client.post(ADD_URL, data={})

    assert response.status_code == 200, "Missing fields must not cause a 400 or 500"
    assert [a.text for a in Page(response).find_all(role="alert")] == [REQUIRED]
    assert len(all_expenses(app)) == SEED_COUNT, "Nothing may be saved"


# ------------------------------------------------------------------ #
# create_expense                                                     #
# ------------------------------------------------------------------ #

class TestCreateExpense:
    def test_inserts_one_row_and_returns_its_id(self, app, demo_id):
        with app.app_context():
            new_id = create_expense(demo_id, 99.5, "Health", TODAY.isoformat(), None)

        row = only_new_expense(app)
        assert new_id == row["id"], "The new row's id is returned"
        assert (
            row["user_id"], row["amount"], row["category"], row["date"], row["description"]
        ) == (demo_id, 99.5, "Health", TODAY.isoformat(), None)

    def test_unknown_user_raises_integrity_error(self, app):
        with app.app_context():
            with pytest.raises(sqlite3.IntegrityError):
                create_expense(9999, 10.0, "Food", TODAY.isoformat(), "Orphan")

        assert len(all_expenses(app)) == SEED_COUNT, "No orphan row may remain"
