BEGIN;
SET LOCAL search_path TO public;

CREATE TABLE IF NOT EXISTS hostel_category_discounts (
    category_key VARCHAR(32) PRIMARY KEY
        CHECK (category_key IN ('orphan', 'disability', 'family_disability', 'other_city', 'statutory')),
    discount_percent NUMERIC(5,2) NOT NULL DEFAULT 0
        CHECK (discount_percent BETWEEN 0 AND 100),
    updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Historical payments and stays keep their existing values. New placements
-- snapshot the approved rate so subsequent setting changes cannot alter it.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS application_id BIGINT REFERENCES applications(id);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS base_amount NUMERIC(10,2) CHECK (base_amount > 0);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS discount_percent NUMERIC(5,2) CHECK (discount_percent BETWEEN 0 AND 100);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS amount_due NUMERIC(10,2) CHECK (amount_due >= 0);
CREATE UNIQUE INDEX IF NOT EXISTS ux_bookings_application_placement
    ON bookings(application_id) WHERE application_id IS NOT NULL;

COMMIT;
