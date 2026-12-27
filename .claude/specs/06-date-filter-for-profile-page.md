# Spec: Date Filter for Profile Page

## Overview
Add a date filter to `/profile` so users can see their spending for a chosen period instead of only all time. The user picks a preset (This month, Last 3 months, Last 6 months, All time) or enters a custom start and end date. The summary cards, transaction list and category breakdown all update to match. The filter lives in the query string, so a filtered view can be refreshed, bookmarked and navigated with the back button. Step 5 connected the page to real data; this step makes that data useful before Steps 7–9 let users add, edit and delete expenses. Filtering by category, text search, pagination and saved filters are out of scope.

## Depends on
- Step 01 — Database Setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 03 — Login and Logout (`session["user_id"]`)
- Step 04 — Profile Page Design (page layout and empty state)
- Step 05 — Backend Connection (query helpers in `database/queries.py`)

## Routes
No new routes. The existing `GET /profile` (logged-in) accepts two optional query parameters:
- `from` — first date to include, `YYYY-MM-DD`
- `to` — last date to include, `YYYY-MM-DD`

| Request | Result |
|---|---|
| Neither parameter, or both blank | All time (current behaviour) |
| Only `from` | That date onwards |
| Only `to` | Everything up to and including that date |
| Both | Inclusive range; the same date twice means one day |
| Either date malformed or impossible (e.g. `2026-02-30`) | All time, with the message "Please enter valid dates." |
| `from` later than `to` | All time, with the message "Start date must be on or before end date." |

Invalid input always returns 200, never a 400 or 500.

## Database changes
No database changes. `expenses.date` already holds ISO dates, which compare correctly as text.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter bar between the header card and the summary cards
  - Presets are links to `/profile` with the matching `from` and `to`; "All time" links to plain `/profile`
  - The custom range is a `GET` form with two labelled `type="date"` inputs named `from` and `to`, and an Apply button
  - Highlight the active preset and give it `aria-current="true"`; highlight none for a custom range
  - Keep the applied dates in the inputs, and show any error message beside the form with `role="alert"`
  - When a filter is active and nothing matches, show "No transactions in this period" with a link to all time; keep "No transactions yet" for the unfiltered view

## Files to change
- `app.py` — read and validate the parameters in `profile()`, build the presets, pass the dates to the three query helpers
- `database/queries.py` — add optional `date_from=None` and `date_to=None` arguments to `get_summary_stats`, `get_recent_transactions` and `get_category_breakdown`
- `templates/profile.html` — filter bar, error message and filtered empty state
- `static/css/profile.css` — filter bar styles, including the mobile layout

## Files to create
- `tests/test_profile_date_filter.py`

## New dependencies
No new dependencies. Use `datetime` and `calendar` from the standard library.

## Rules for implementation

**Code and data**
- No SQLAlchemy or ORMs
- Parameterised queries only — never put a date value into SQL with string formatting
- Passwords hashed with werkzeug (this step does not touch passwords)
- Filter in SQL, not in Python or JavaScript
- Share one date condition across the three helpers instead of repeating it
- Calling a helper without dates must behave exactly as it does now, so existing tests pass unchanged
- Keep `database/queries.py` free of Flask imports; parsing and validation belong in `app.py`
- Parse dates with `datetime.strptime(value, "%Y-%m-%d")` and pass the re-formatted ISO date to the queries, so `2026-1-5` becomes `2026-01-05`
- Take the user id only from the session, and always keep `user_id = ?` in the query
- The transaction list keeps its limit of 10; the cards and breakdown cover every match in the period
- Leave the Step 7–9 placeholder routes unchanged

**Presets**
- All presets use whole calendar months and end on the last day of the current month
- "This month" starts on the 1st of the current month
- "Last 3 months" and "Last 6 months" include the current month, so they start on the 1st of the month 2 or 5 months earlier
- Month calculations must work across a year boundary

**Design**
- All templates extend `base.html`
- Use CSS variables — never hardcode hex values
- No inline styles
- Use `url_for()` for every internal link and the form action
- The filter must work without JavaScript
- Amounts keep the `₹6,294.50` format
- At 600px and below, the presets wrap and the date inputs stack without sideways scrolling

## Definition of done
Seed data below means demo@spendly.com / demo123 with only the original 8 expenses, dated in the month the database was created.

- [ ] `/profile` with no parameters shows the same figures as before, with "All time" highlighted
- [ ] A custom range from the 1st to the 5th of the seed month shows ₹2,370.00, 3 transactions and Bills as top category
- [ ] That range lists exactly 3 transactions and 3 categories, with percentages adding up to 100
- [ ] Setting both dates to the 5th of the seed month shows only "Electricity bill"
- [ ] Setting only a start date, or only an end date, filters on that side alone
- [ ] Each preset puts the correct dates in the URL and is highlighted after clicking
- [ ] In January, "Last 3 months" starts on 1 November of the previous year (covered by a test)
- [ ] After applying a custom range, both inputs still show the chosen dates and refreshing keeps the filter
- [ ] A period with no expenses shows ₹0.00, 0, — and "No transactions in this period", with a working link to all time
- [ ] A new user with no expenses still sees "No transactions yet" on plain `/profile`
- [ ] `/profile?from=abc` and `/profile?from=2026-02-30` return 200 with "Please enter valid dates." and all-time figures
- [ ] A start date after the end date shows "Start date must be on or before end date." and all-time figures
- [ ] A filtered view never includes another user's expenses
- [ ] Visiting `/profile?from=2026-01-01` while logged out redirects to `/login`
- [ ] At 375px wide, the filter bar is usable and the page does not scroll sideways
- [ ] `static/css/profile.css` contains no hardcoded hex values
- [ ] `pytest` passes, including all existing profile tests
