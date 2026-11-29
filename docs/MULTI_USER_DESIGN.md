# Multi-user design (Phase B)

Status: design. Nothing in this file is implemented yet except where marked in §7.

## 1. What the existing database says

Reviewed on the real `db/training.db` (schema version 5, 8 reviews, 0 videos) and in `app/`.

| Table | Owner today | Risk if a second account existed |
|---|---|---|
| `videos` | `owner TEXT` (always `"owner"`) | Scoped by owner in every query. The only table that is. |
| `film_reviews` | **no owner column** | Every report is visible to every logged-in account. Dashboard, history, comparison, review detail and deletion all read the whole table. |
| `review_findings`, `review_drills` | none (via `review_id`) | Inherit the `film_reviews` problem. |
| `drill_practice` | **none** | Personal practice logs are global. |
| `auth_sessions` | `owner TEXT` | Session maps to the constant `"owner"`. Cannot represent two accounts. |
| `schema.sql` BJJ pipeline tables | none | Not used by the app. Legacy. Keep, do not expose. |

Code: `app/auth.py` sets `OWNER = "owner"`. `app/server.py` maps the `X-App-Token` header to that constant, so the
shared access code is effectively the one account. Every `g.owner` is a string, and no query takes a user id.

Conclusion: the schema assumes one operator. Scoping must happen in the database layer, not in the UI.

## 2. Target model

- `users`: one row per account. `id`, `email` (lower-cased, unique where present), `password_hash` (NULL for the
  legacy operator until a password is set), `is_legacy`, `created_at`, `deleted_at`.
- `athletes`: a profile owned by one user. A user can hold more than one profile (for example, a training
  partner's footage is not theirs; a user's own profiles are). Start with one default profile per user.
- `user_id` on every table that holds personal data: `film_reviews`, `videos`, `drill_practice`, `auth_sessions`.
  `review_findings` and `review_drills` stay keyed by `review_id` and are only read through a user-filtered
  `film_reviews` join.
- `athlete_id` on `film_reviews` is added later, when profiles drive review. Not in the first step.

## 3. Migration strategy (preserves every record)

Applied as migration 6, in one transaction, and only after the same verified backup procedure used for version 5.

1. Create `users` and `athletes`.
2. Insert the legacy operator: `users(id=1, is_legacy=1, password_hash=NULL)`. Insert one default athlete for it.
3. Add nullable `user_id` columns to `film_reviews`, `videos`, `drill_practice`, `auth_sessions`.
4. Backfill: every existing row gets `user_id = 1`. Every existing row belonged to the one operator, so this is
   the truth, not a guess. The old `owner` text columns stay in place for one release and are no longer read.
5. Add indexes on `user_id`.
6. Verify inside the migration: row counts unchanged, no `user_id` NULL left on the four tables, and a content
   hash of report text unchanged (the same method used for version 5).

Rollback: the whole migration runs in one transaction. Any failure rolls back and leaves version 5. This is
covered by a test that forces a failure mid-migration (see §6).

Nothing is deleted. Old `owner` columns are kept until a later release, so a bad release can be rolled back
to code that still reads them.

## 4. Authentication and sessions

- Passwords: `hashlib.scrypt` from the standard library (no new dependency). Parameters stored with the hash, so
  they can be raised later without invalidating existing hashes. Minimum length 12. Never logged.
- Login: constant-time comparison; the existing failure throttle stays in front of it.
- Sessions: `auth_sessions.user_id` replaces `owner`. Tokens are still stored only as SHA-256 hashes. A new
  session is issued on every login, and logout deletes it.
- The shared `APP_TOKEN` is kept only as a transitional credential for the legacy operator. It must be retired
  before any second account is offered to anyone. Until then it is documented as a single-operator shortcut.
- Registration, email verification and password reset are not in the first step. Email verification needs an
  email provider, which is a cost and a decision (see §8).

## 5. Authorization rules

- Every read and write of personal data takes a `user_id` taken from the session, never from the request body
  or URL.
- A record that belongs to another user returns **404**, not 403, so a caller cannot tell whether another
  user's id exists.
- Deletion of a user removes their videos from disk, their reports and normalized rows, their practice logs,
  their profiles and their sessions. The legacy operator row is never deleted automatically.

## 6. Tests required before any second account exists

- Two-user fixture: user A and user B, each with reports, videos, practice logs and sessions.
- For every read route (`/api/reviews`, `/api/reviews/<id>`, `/api/history`, `/api/analytics/*`, `/api/sports`,
  `/api/drill-practice`, `/api/videos`, `/api/videos/<id>/media`): user A's responses contain none of user B's
  ids, text or counts.
- For every write route (delete review, delete video, delete practice, compare, log practice): user A cannot
  change or delete user B's records; the response is 404 and user B's row is unchanged.
- Migration: the forced-failure rollback test; the backfill test on a copy of version 5 data; a check that no
  `user_id` is NULL after migration.
- Session tests: a session belongs to one user; a logged-out session is rejected; a session for user A never
  resolves to user B.

## 7. First implementation step (done)

Implemented:
- Password hashing (`app/passwords.py`): scrypt from the standard library, cost parameters stored with each hash,
  minimum 12 and maximum 256 characters, malformed hashes never verify. Tests in `tests/test_passwords.py`.
- Migration 6 (§3): `users` and `athletes` tables; the operator becomes user 1; `user_id` on `film_reviews`,
  `videos`, `drill_practice` and `auth_sessions`, backfilled to user 1 inside the migration, which refuses to
  finish if any owner is missing. Rollback tested with a database trigger that fails mid-upgrade.
- Sessions carry a user id (`auth.create_session(conn, user_id)`, `auth.session_user_id`). The shared access
  code resolves to user 1.
- Every server route and analytics query takes the signed-in user's id. The cache lookup is per user, so one
  account never receives another's cached report. Deleting a report checks ownership before touching any row.
- Authorization tests (`tests/test_authorization.py`, 22 tests): a second account with its own session is
  refused on every read and write route, and its own data is kept separate. Two mutation checks were run on
  copies: removing the list filter and removing the delete ownership check each failed the tests.

Not implemented yet (the next steps):
- Registration, login by password, logout of a password session, and password reset (no email provider yet).
- Athlete profile screens and per-athlete scoping of reviews (the `athletes` table exists; reviews are per user).
- Account and data deletion (the design in §5 is not built).
- Retiring the shared access code (`APP_TOKEN`), which still acts as user 1.

## 8. Decisions that need you

- **Email provider** for verification and password reset. It costs money and handles personal data. Needed
  before public registration.
- **Retiring `APP_TOKEN`.** Once accounts exist, the shared code is a security weakness. Retire it before
  opening registration.
- **Data processing terms** with the AI provider. Uploaded footage and frames go to the provider. Users must
  see this before they upload, and the terms must cover it.
- **Account deletion of the legacy operator.** The migration gives the existing data to the operator account.
  Confirm that is the account you want to keep.

## 9. What this design deliberately leaves out

Subscriptions, payments, social features, team accounts, coach accounts and shared athlete profiles. Each
needs its own decision and its own authorization model.
