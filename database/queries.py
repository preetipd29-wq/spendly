"""Read-only queries behind the profile page. No Flask imports here."""
from datetime import datetime

from database.db import get_db

# Fixed SQL shared by every expense query. A date of None means no limit on that side.
_EXPENSE_FILTER = (
    "WHERE user_id = :user_id "
    "AND (:date_from IS NULL OR date >= :date_from) "
    "AND (:date_to IS NULL OR date <= :date_to) "
)


def _filter_params(user_id, date_from, date_to):
    return {"user_id": user_id, "date_from": date_from, "date_to": date_to}


def get_user_by_id(user_id):
    """Return the user's name, email and member_since, or None."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": datetime.fromisoformat(row["created_at"]).strftime("%B %Y"),
    }


# --- Transaction history ---

def get_recent_transactions(user_id, limit=10, date_from=None, date_to=None):
    """Return this user's latest expenses as dicts, newest first.

    Dates are inclusive ISO strings.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT date, description, category, amount FROM expenses "
            + _EXPENSE_FILTER + "ORDER BY date DESC, id DESC LIMIT :limit",
            {**_filter_params(user_id, date_from, date_to), "limit": limit},
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


# --- Summary stats ---

def get_summary_stats(user_id, date_from=None, date_to=None):
    """Return the user's total_spent, transaction_count and top_category.

    Dates are inclusive ISO strings.
    """
    params = _filter_params(user_id, date_from, date_to)
    conn = get_db()
    try:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_spent, "
            "COUNT(*) AS transaction_count FROM expenses " + _EXPENSE_FILTER,
            params,
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses " + _EXPENSE_FILTER
            + "GROUP BY category ORDER BY SUM(amount) DESC, category LIMIT 1",
            params,
        ).fetchone()
    finally:
        conn.close()
    return {
        "total_spent": totals["total_spent"],
        "transaction_count": totals["transaction_count"],
        "top_category": top["category"] if top else "—",
    }


# --- Category breakdown ---

def get_category_breakdown(user_id, date_from=None, date_to=None):
    """Return name, amount and pct per category, highest amount first.

    The pcts are whole numbers summing to 100; the first category absorbs
    any rounding remainder. Dates are inclusive ISO strings.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category AS name, SUM(amount) AS amount FROM expenses "
            + _EXPENSE_FILTER + "GROUP BY category ORDER BY amount DESC, name",
            _filter_params(user_id, date_from, date_to),
        ).fetchall()
    finally:
        conn.close()
    total = sum(row["amount"] for row in rows)
    categories = [
        {
            "name": row["name"],
            "amount": row["amount"],
            "pct": round(row["amount"] / total * 100) if total else 0,
        }
        for row in rows
    ]
    if total:
        categories[0]["pct"] += 100 - sum(c["pct"] for c in categories)
    return categories
