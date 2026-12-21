BEGIN;
SET LOCAL search_path TO public;

-- Run smoke-tests/phase-4.sql first. Resolve any returned duplicate groups
-- without guessing which account should be retained, then retry this migration.
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_email_lower
    ON users (lower(email));

COMMIT;
