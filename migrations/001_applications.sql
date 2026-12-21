BEGIN;
SET LOCAL search_path TO public;

-- Based on the sanitized PostgreSQL 18 schema supplied by the user.
-- The legacy hostel_applications table and uploaded documents are preserved.
CREATE TABLE IF NOT EXISTS applications (
    id BIGSERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    status VARCHAR(16) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'used')),
    student_note TEXT NOT NULL DEFAULT '',
    admin_comment TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_applications_one_open_per_student
    ON applications (student_id)
    WHERE status IN ('pending', 'approved');
CREATE INDEX IF NOT EXISTS ix_applications_queue
    ON applications (status, created_at DESC);

COMMIT;
