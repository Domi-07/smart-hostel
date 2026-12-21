BEGIN;
SET LOCAL search_path TO public;

CREATE TABLE IF NOT EXISTS password_reset_verifications (
    email VARCHAR(254) PRIMARY KEY,
    code_hash CHAR(64) NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    last_sent_at TIMESTAMPTZ NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);

COMMIT;
