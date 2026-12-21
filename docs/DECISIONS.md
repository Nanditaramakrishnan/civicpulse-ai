# Design Decisions

A running log of design choices for CivicPulse AI: what was chosen, why, and what was rejected.

## Step 1 — Survey and response tables

**Schema changes go through Alembic migrations, committed with their models.**
Every table change is a versioned migration, so any environment can be rebuilt with `alembic upgrade head` and the repo always matches the database. Rejected `Base.metadata.create_all()`, which cannot alter existing tables and leaves no history.

## Step 2 — Housekeeping

**Pinned runtime dependencies, with test tools in a separate `requirements-dev.txt`.**
Exact versions make local, CI and production installs identical. Test-only packages stay out of the production image. Rejected unpinned versions and a single combined file.

**Committed `.env.example`; real `.env` stays git-ignored.**
The template documents every required setting without exposing secrets. Rejected committing real config or documenting settings only in the README.

**Password hashing with `bcrypt` directly.**
bcrypt is a slow, salted hash designed for passwords. Rejected `passlib`, which is unmaintained and breaks with current bcrypt releases.

**A `models` package that imports every model.**
One import registers all tables with SQLAlchemy, so Alembic autogenerate cannot silently miss a new model. Rejected importing each model separately in `migrations/env.py`.

## Step 3 — Schema hardening

**Roles and survey statuses are Python enums stored as `VARCHAR` + `CHECK` constraint.**
Invalid values are rejected by both the API and the database, and adding a value later is a one-line constraint change. Rejected native Postgres `ENUM` types (awkward to alter in migrations) and unvalidated free text.

**"One response per citizen per survey" is a database unique constraint on `(survey_id, citizen_id)`.**
Only the database can enforce this safely; an "already answered?" check in application code has a race when two requests arrive at once. Rejected an application-only check.

**No separate index on `responses.survey_id`; an index on `responses.citizen_id`.**
The unique constraint's index already starts with `survey_id`, so it serves "responses for survey X" queries, and a duplicate index would only slow writes. `citizen_id` is indexed for "my responses" lookups and for cascading user deletes.

**Delete rules: survey → responses CASCADE, citizen → responses CASCADE, survey creator RESTRICT.**
Responses are meaningless without their survey, and deleting a citizen should remove their personal data. A government user cannot be deleted while they own surveys, so published surveys never vanish as a side effect. Rejected leaving defaults, which raise errors on any delete with dependants.

**ORM relationships use `passive_deletes`.**
Postgres performs cascades itself instead of SQLAlchemy loading every child row into memory first. Rejected ORM-side cascades, which are slower and duplicate the database rules.

**Constraint naming convention that matches Postgres' default names.**
Every constraint gets a predictable name, so migrations can always drop or alter it (without one, the generated downgrade would have crashed). Matching the existing names meant no constraints had to be renamed. Rejected unnamed constraints.

**CHECK constraints written by hand in the migration.**
Alembic autogenerate does not detect CHECK constraints, so generated migrations are always reviewed and completed by hand. Rejected trusting autogenerate output unreviewed.
