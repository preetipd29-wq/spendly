import calendar
import os
import sqlite3
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database import queries
from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    get_user_by_email,
    init_db,
    seed_db,
)

MAX_EXPENSE_AMOUNT = 10_000_000  # one crore

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

with app.app_context():
    init_db()
    seed_db()

with app.app_context():
    init_db()
    seed_db()


@app.template_filter("rupees")
def rupees(amount):
    return f"₹{amount:,.2f}"


@app.template_filter("short_date")
def short_date(value):
    """Format an ISO date or datetime string like 15 Jan 2025."""
    return datetime.fromisoformat(value).strftime("%d %b %Y")


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("profile"))
    if request.method == "GET":
        return render_template("register.html")
    if request.method != "POST":
        abort(405)

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    error = _validate_registration(name, email, password, confirm_password)
    if error is None:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            error = "Email already registered"

    if error:
        flash(error, "error")
        return render_template("register.html", name=name, email=email)

    flash("Account created. Please sign in.", "success")
    return redirect(url_for("login"))


def _validate_registration(name, email, password, confirm_password):
    if not name or not email or not password.strip() or not confirm_password.strip():
        return "All fields are required."
    if len(name) > 100:
        return "Name must be 100 characters or fewer."
    local, _, domain = email.partition("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        return "Please enter a valid email address."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if password != confirm_password:
        return "Passwords do not match."
    return None


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        flash("Invalid email or password.", "error")
        return render_template("login.html", email=email)

    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


def _parse_date_range(from_value, to_value):
    """Return (date_from, date_to, error). Dates are ISO strings, or None if blank."""
    try:
        date_from, date_to = (
            datetime.strptime(value, "%Y-%m-%d").date().isoformat() if value else None
            for value in (from_value.strip(), to_value.strip())
        )
    except ValueError:
        return None, None, "Please enter valid dates."
    if date_from and date_to and date_from > date_to:
        return None, None, "Start date must be on or before end date."
    return date_from, date_to, None


def _date_presets(today):
    """Return the filter presets; each covers whole months ending with this one."""
    last_day = calendar.monthrange(today.year, today.month)[1]
    date_to = today.replace(day=last_day).isoformat()
    presets = []
    for label, months in (("This month", 1), ("Last 3 months", 3), ("Last 6 months", 6)):
        year, month = divmod(today.year * 12 + today.month - months, 12)
        presets.append({
            "label": label,
            "date_from": date(year, month + 1, 1).isoformat(),
            "date_to": date_to,
        })
    presets.append({"label": "All time", "date_from": None, "date_to": None})
    return presets


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    user = queries.get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    # Date filter
    from_value = request.args.get("from", "")
    to_value = request.args.get("to", "")
    date_from, date_to, date_error = _parse_date_range(from_value, to_value)
    period = {"date_from": date_from, "date_to": date_to}

    # Transaction history
    transactions = queries.get_recent_transactions(user_id, **period)

    # Summary stats
    stats = queries.get_summary_stats(user_id, **period)

    # Category breakdown
    categories = queries.get_category_breakdown(user_id, **period)

    return render_template(
        "profile.html",
        user=user,
        transactions=transactions,
        stats=stats,
        categories=categories,
        presets=_date_presets(date.today()),
        date_from=date_from,
        date_to=date_to,
        date_error=date_error,
        # After an error, keep what was typed so it can be corrected.
        from_input=from_value if date_error else date_from,
        to_input=to_value if date_error else date_to,
    )


@app.route("/analytics")
def analytics():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("analytics.html")


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))
    if queries.get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    today = date.today()
    values = {"date": today.isoformat()}
    error = None
    if request.method == "POST":
        values = {
            field: request.form.get(field, "").strip()
            for field in ("amount", "category", "date", "description")
        }
        expense, error = _validate_expense(values, today)
        if error is None:
            create_expense(user_id, **expense)
            flash("Expense added.", "success")
            return redirect(url_for("profile"))

    return render_template(
        "add_expense.html",
        categories=CATEGORIES,
        today=today.isoformat(),
        values=values,
        error=error,
    )


def _validate_expense(values, today):
    """Return (expense, error). The expense is ready to save, or None on error."""
    if not values["amount"] or not values["category"] or not values["date"]:
        return None, "Amount, category and date are required."

    try:
        amount = Decimal(values["amount"])
    except InvalidOperation:
        return None, "Please enter a valid amount."
    if not amount.is_finite():
        return None, "Please enter a valid amount."
    if amount <= 0:
        return None, "Amount must be greater than zero."
    if amount.as_tuple().exponent < -2:
        return None, "Amount can have at most 2 decimal places."
    if amount > MAX_EXPENSE_AMOUNT:
        return None, "Amount must be ₹1,00,00,000 or less."

    if values["category"] not in CATEGORIES:
        return None, "Please choose a valid category."

    try:
        spent_on = datetime.strptime(values["date"], "%Y-%m-%d").date()
    except ValueError:
        return None, "Please enter a valid date."
    if spent_on > today:
        return None, "Date cannot be in the future."

    if len(values["description"]) > 200:
        return None, "Description must be 200 characters or fewer."

    return {
        "amount": float(amount),
        "category": values["category"],
        "date": spent_on.isoformat(),
        "description": values["description"] or None,
    }, None


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
