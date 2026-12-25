# Spec: Profile Page Design

## Overview
Replace the `/profile` placeholder with a designed, read-only profile page for the logged-in user. It shows their identity (name, email, member since), an all-time spending summary, a breakdown by category, and their most recent expenses. It is the first Spendly page that requires login, so it sets the access pattern for the expense features in Steps 7–9. Editing the profile, changing the password, date filtering, and adding, editing or deleting expenses are out of scope.

## Depends on
- Step 01 — Database Setup (`users` and `expenses` tables, seeded demo data)
- Step 02 — Registration (new accounts, which start with no expenses)
- Step 03 — Login and Logout (`session["user_id"]`)

## Routes
- `GET /profile` — render the user's profile page — logged-in (replaces the existing Step 4 placeholder)

## Database changes
No database changes. The existing `users` and `expenses` tables hold everything the page needs.

New read-only helpers in `database/db.py`:
- `get_user_by_id(user_id)` — returns `id`, `name`, `email` and `created_at`, or `None`; never selects `password_hash`
- `get_expense_summary(user_id)` — returns `total` and `count`, both `0` when there are no expenses
- `get_category_totals(user_id)` — returns `category` and `total` rows, highest total first, ties sorted by name
- `get_recent_expenses(user_id, limit=5)` — returns the latest expenses, newest `date` first, ties sorted by newest `id`

## Templates
- **Create:** `templates/profile.html`
  - Header card: circular avatar with the user's initials (first and last name), name, email, "Member since" date like `15 Jan 2025`
  - Three summary cards: total spent, transactions, top category
  - Recent Transactions table (wide left column): date, description, coloured category badge, amount
  - By Category (narrow right column): name and amount above a bar in the category's colour, scaled against the highest category
  - Empty state that replaces the breakdown and table when there are no expenses
- **Modify:** `templates/base.html` — add a "Profile" link before "Sign out", for logged-in users only

## Files to change
- `app.py` — implement `profile()`, import the new helpers, add `rupees` and `short_date` template filters
- `database/db.py` — add the four helpers
- `templates/base.html` — add the navbar link
- `static/css/style.css` — add category colour and card shadow variables; keep the Profile link visible at 600px and below, where plain navbar links are currently hidden

## Files to create
- `templates/profile.html`
- `static/css/profile.css` — page-specific styles, loaded through the `head` block
- `tests/test_profile.py`

## New dependencies
No new dependencies.

## Rules for implementation

**Code and data**
- No SQLAlchemy or ORMs
- Parameterised queries only — never use f-strings in SQL
- Passwords hashed with werkzeug (this step does not touch passwords)
- All SQL lives in `database/db.py`, not in the route
- Replace the `/profile` placeholder — do not add a parallel route, and leave the Step 7–9 placeholders unchanged

**Access**
- Redirect guests to `url_for("login")`
- After login, redirect to `url_for("profile")` (replaces the Step 03 landing redirect); signed-in users opening `/login` or `/register` go there too
- If the session's user no longer exists, clear the session and redirect to `url_for("login")`
- Take the user id only from the session, never from the URL or query string
- Never use `|safe` on user data

**Design**
- All templates extend `base.html`
- Use CSS variables — never hardcode hex values
- Use `--font-display` for the name, headings and summary values, and `--font-body` for everything else
- Use `url_for()` for every internal link
- Format amounts like `₹6,294.50`, right-aligned in lists and tables
- With no expenses, show `₹0.00`, `0` and `—` in the cards, plus a short friendly message
- Show `—` when an expense has no description
- At 900px and below, stack the two columns, with transactions first
- At 600px and below, stack the summary cards and show each expense as two lines instead of a wide table
- Hide the avatar and bars from screen readers, since the text beside them says the same thing

## Definition of done
- [ ] Visiting `/profile` while logged out redirects to `/login`
- [ ] Logging in goes straight to `/profile`; logging out still goes to `/`
- [ ] Logged in as demo@spendly.com / demo123, `/profile` shows the initials DU, name, email and "Member since" date
- [ ] With only the original seed data, the cards show ₹6,294.50, 8 and Shopping
- [ ] By Category lists all 7 seeded categories, highest first, with Food at ₹725.50
- [ ] Recent Transactions shows 5 entries, newest first, starting with "Dinner out"
- [ ] An expense without a description shows `—`
- [ ] A newly registered user sees their own details and the empty state, with none of the demo user's data
- [ ] A session for a deleted user is cleared and redirected to `/login`
- [ ] The page source does not contain the user's password hash
- [ ] The navbar shows "Profile" only when logged in, including on mobile
- [ ] At 375px wide, everything is readable and the page does not scroll sideways
- [ ] `static/css/profile.css` contains no hardcoded hex values
- [ ] `pytest` passes, including the existing registration and login tests
