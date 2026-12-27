# Spec: Add Expense

## Overview
Replace the `/expenses/add` placeholder with a working form that lets a logged-in user record an expense: amount, category, date and an optional description. On success the expense is saved against their account and they return to `/profile`, where the cards, transaction list and category breakdown already read live data. Until now the only expenses in Spendly came from seed data, so this is the first step that lets users enter their own, and it sets the form and validation pattern for editing (Step 8) and deleting (Step 9). Custom categories, receipts, recurring expenses, bulk import and app-wide CSRF protection are out of scope.

## Depends on
- Step 01 — Database Setup (`expenses` table, `CATEGORIES`)
- Step 03 — Login and Logout (`session["user_id"]`)
- Step 04 — Profile Page Design (page the user returns to)
- Step 05 — Backend Connection (profile shows live data)

## Routes
Both replace the existing Step 7 placeholder; keep the function name `add_expense`.
- `GET /expenses/add` — show the form, with the date set to today — logged-in
- `POST /expenses/add` — validate, save, then redirect to `/profile` — logged-in

## Database changes
No schema changes. The existing `expenses` table has every column needed.

New helper in `database/db.py`, next to `create_user`:
- `create_expense(user_id, amount, category, date, description)` — inserts one row and returns the new id. Raises `sqlite3.IntegrityError` if the user does not exist.

## Templates
- **Create:** `templates/add_expense.html`
  - Form posting to `url_for('add_expense')` with labelled fields:

    | Field | Input | Notes |
    |---|---|---|
    | `amount` | `number`, `min="0.01"`, `step="0.01"` | Required, label "Amount (₹)" |
    | `category` | `select` | Required, starts on an empty "Choose a category" option |
    | `date` | `date`, `max` set to today | Required, defaults to today |
    | `description` | `text`, `maxlength="200"` | Label "Description (optional)" |

  - "Add expense" submit button and a "Cancel" link to `/profile`
  - Error message above the form with `role="alert"`
- **Modify:** `templates/profile.html`
  - "Add expense" button in the header card
  - "Add your first expense" link in the "No transactions yet" empty state
  - Show flashed messages at the top of the page, which it does not do today

## Files to change
- `app.py` — implement `add_expense()`, add a `_validate_expense` helper, import `CATEGORIES` and `create_expense`
- `database/db.py` — add `create_expense()`
- `templates/profile.html` — button, empty-state link and flashed messages
- `static/css/profile.css` — layout for the button and message, including mobile

## Files to create
- `templates/add_expense.html`
- `tests/test_add_expense.py`

## New dependencies
No new dependencies. Use `decimal` and `datetime` from the standard library.

## Rules for implementation

**Code and data**
- No SQLAlchemy or ORMs
- Parameterised queries only — never use f-strings in SQL
- Passwords hashed with werkzeug (this step does not touch passwords)
- Put the insert in `database/db.py`; `database/queries.py` stays read-only
- Take the category options from `CATEGORIES` in both the form and the validation — do not repeat the list
- Leave the Step 8 and Step 9 placeholders unchanged

**Access**
- Redirect guests to `url_for("login")` on both GET and POST
- If the session's user no longer exists, clear the session and redirect to `url_for("login")`, as `profile()` does
- Take the user id only from the session; ignore any `user_id` in the form
- Never use `|safe` on user data

**Validation**
- Validate on the server even though the browser also checks
- Trim every field, check them in this order, and show the first error only:

  | Check | Message |
  |---|---|
  | Amount, category or date is blank | "Amount, category and date are required." |
  | Amount is not a finite number (`abc`, `nan`, `inf`) | "Please enter a valid amount." |
  | Amount is zero or negative | "Amount must be greater than zero." |
  | Amount has more than 2 decimal places | "Amount can have at most 2 decimal places." |
  | Amount is above 1,00,00,000 (one crore) | "Amount must be ₹1,00,00,000 or less." |
  | Category is not in `CATEGORIES` | "Please choose a valid category." |
  | Date is malformed or impossible | "Please enter a valid date." |
  | Date is after today | "Date cannot be in the future." |
  | Description is over 200 characters | "Description must be 200 characters or fewer." |

- Parse the amount with `Decimal`, then convert to `float` for the `REAL` column
- Parse the date with `datetime.strptime(value, "%Y-%m-%d")` and store the re-formatted ISO date, so `2026-1-5` becomes `2026-01-05`
- Store a blank description as `NULL`; the profile page already shows it as `—`
- On error, return 200 with the form, keep everything the user typed, and save nothing
- On success, flash "Expense added." and redirect to `url_for("profile")`, so refreshing does not save it twice

**Design**
- All templates extend `base.html`
- Use CSS variables — never hardcode hex values
- No inline styles
- Reuse the existing `auth-*`, `form-group`, `form-input` and `btn-*` classes before adding new ones
- Use `url_for()` for every internal link and the form action
- The form must work without JavaScript
- Do not add a navbar link; the mobile navbar has no room for another item

## Definition of done
Seed data below means demo@spendly.com / demo123 with only the original 8 expenses.

- [ ] Visiting `/expenses/add` while logged out redirects to `/login`, and a logged-out POST saves nothing
- [ ] Logged in, `/expenses/add` shows the form with today's date, all 7 categories and none selected
- [ ] The placeholder text "coming in Step 7" is gone
- [ ] On seed data, adding ₹250.00 for Food dated today returns to `/profile` with "Expense added."
- [ ] The profile then shows ₹6,544.50 total, 9 transactions and Food at ₹975.50
- [ ] Refreshing the profile page does not add the expense again
- [ ] An expense saved without a description shows `—` in the transaction list
- [ ] Each validation rule above shows its message, keeps the typed values and saves nothing (covered by tests)
- [ ] A POST with a category outside the list, such as `Travel`, is rejected
- [ ] A POST that includes another user's `user_id` still saves to the logged-in user
- [ ] A description of `<script>alert(1)</script>` appears as plain text on the profile page
- [ ] A session for a deleted user is cleared and redirected to `/login`
- [ ] A new user can go from "Add your first expense" to seeing that expense on their profile
- [ ] Cancel returns to `/profile` without saving
- [ ] At 375px wide, the form and the profile button are usable and the page does not scroll sideways
- [ ] No hardcoded hex values are added to any template or CSS file
- [ ] `pytest` passes, including all existing tests
