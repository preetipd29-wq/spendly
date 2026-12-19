# Spec: Registration

## Overview
Make the existing `/register` page work. Right now `GET /register` only renders
`templates/register.html`, and the form posts to a route that doesn't exist.
This step adds `POST /register`. It validates the submitted name, email and
password, hashes the password with werkzeug, and inserts the new user into the
`users` table. It then logs the user in by storing their id in the Flask session
and redirects them. Registration is the first feature that writes user data, and
login, logout, the profile page and every expense feature build on it.

## Depends on
- **Step 1: Database Setup.** `get_db()` and `init_db()` must exist in
  `database/db.py`, and the `users` table must be created on startup.
  **This is not done yet:** `database/db.py` is still a stub. Finish Step 1
  before implementing this spec.

## Routes
- `GET /register`: renders the registration form. Public. If the user is
  already logged in (`session["user_id"]` is set), redirect to `/profile`
  instead.
- `POST /register`: validates the input, creates the user, logs them in and
  redirects to `/profile`. Public. If validation fails, re-render
  `register.html` with an `error` message and the `name` and `email` values
  the user entered. Never send the password back to the page.

The existing `register()` view becomes one function that handles
`methods=["GET", "POST"]`.

## Database changes
No database changes. The `users` table from Step 1 (`id`, `name`,
`email UNIQUE`, `password_hash`, `created_at`) already covers what
registration needs. Verify this against `database/db.py` once Step 1 is built.

Add one helper to `database/db.py`:
- `create_user(name, email, password_hash)` inserts a row and returns the new
  user's id. If the email already exists, it lets `sqlite3.IntegrityError`
  propagate.
- (Optional) `get_user_by_email(email)` returns the row or `None`. It will be
  reused for login in Step 3.

## Validation rules
Apply these in this order. Show the first error that fails:
1. `name`, `email` and `password` are all present after `.strip()`. Error:
   "All fields are required."
2. `name` is at most 100 characters.
3. `email` is lower-cased and stripped before it is checked or stored. It must
   contain `@` and a `.` after the `@`. Error: "Please enter a valid email
   address."
4. `password` is at least 8 characters. Error: "Password must be at least 8
   characters."
5. The email is not already registered. Error: "An account with that email
   already exists." Catch `sqlite3.IntegrityError` on insert so two
   simultaneous sign-ups with the same email are also handled.

## Templates
- **Create:** none
- **Modify:** `templates/register.html`
  - Add `value="{{ name or '' }}"` and `value="{{ email or '' }}"` so entered
    values survive a validation error.
  - Add `minlength="8"` to the password input to match the server rule. The
    server-side check is still required.
  - Keep the existing `{% if error %}` block and `.auth-error` styling.

## Files to change
- `app.py`
  - Import `request`, `redirect`, `url_for`, `session` from `flask`.
  - Set `app.secret_key` from the `SECRET_KEY` environment variable, with a
    dev-only fallback string.
  - Make `register()` accept GET and POST and implement the logic above.
- `database/db.py`: add `create_user()` (and optionally `get_user_by_email()`).
- `templates/register.html`: changes listed under Templates.

## Files to create
- `tests/test_registration.py`: pytest tests that use the Flask test client
  against a temporary database. Cover success, missing fields, invalid email,
  short password, duplicate email, and email stored in lower case.

## New dependencies
No new dependencies. `flask`, `werkzeug`, `pytest` and `pytest-flask` are
already in `requirements.txt`.

## Rules for implementation
- No SQLAlchemy or ORMs.
- Parameterised queries only. Never build SQL with f-strings or `%`.
- Hash passwords with `werkzeug.security.generate_password_hash`. Never store
  or log a plain-text password.
- Use CSS variables from `static/css/style.css`. Never hardcode hex values.
- All templates extend `base.html`.
- Always close the DB connection, whether through `with` or try/finally.
- Store only `user_id` in the session. Don't store the email, name or password
  hash there.
- Don't change `/logout` or `/profile` beyond what's needed here. They stay
  placeholders until Steps 3 and 4. The redirect to `/profile` will show the
  placeholder text until then, which is expected.

## Definition of done
- [ ] `GET /register` shows the form with no errors.
- [ ] Submitting a valid name, email and password creates a row in `users`,
      and the stored `password_hash` is not the plain password.
- [ ] After a successful sign-up the browser is redirected to `/profile` and
      `session["user_id"]` matches the new row's id.
- [ ] Submitting with an empty field re-renders the form with "All fields are
      required."
- [ ] An invalid email shows "Please enter a valid email address."
- [ ] A password under 8 characters shows the length error.
- [ ] Registering `demo@spendly.com`, or `DEMO@spendly.com` (case-insensitive),
      shows "An account with that email already exists."
- [ ] After a validation error, the name and email fields keep their values
      and the password field is empty.
- [ ] Visiting `/register` while logged in redirects to `/profile`.
- [ ] `pytest` passes for `tests/test_registration.py`.
- [ ] The app starts with `python app.py` without errors.
