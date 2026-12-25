"""Read-only queries behind the profile page. No Flask imports here."""
from datetime import datetime

from database.db import get_db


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

def get_recent_transactions(user_id, limit=10):
    """Return this user's latest expenses as dicts, newest first."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT date, description, category, amount FROM expenses "
            "WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


# --- Summary stats ---

def get_summary_stats(user_id):
    """Return the user's total_spent, transaction_count and top_category."""
    conn = get_db()
    try:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_spent, "
            "COUNT(*) AS transaction_count FROM expenses WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses WHERE user_id = ? "
            "GROUP BY category ORDER BY SUM(amount) DESC, category LIMIT 1",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    return {
        "total_spent": totals["total_spent"],
        "transaction_count": totals["transaction_count"],
        "top_category": top["category"] if top else "—",
    }


# --- Category breakdown ---

def get_category_breakdown(user_id):
    """Return name, amount and pct per category, highest amount first.

    The pcts are whole numbers summing to 100; the first category absorbs
    any rounding remainder.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category AS name, SUM(amount) AS amount FROM expenses "
            "WHERE user_id = ? GROUP BY category ORDER BY amount DESC, name",
            (user_id,),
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
