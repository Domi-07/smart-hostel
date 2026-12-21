BEGIN;
SET LOCAL search_path TO public;

-- Existing payment/provider columns are retained; only receipt-safe metadata is added.
ALTER TABLE payments ADD COLUMN IF NOT EXISTS receipt_number VARCHAR(32);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS card_brand VARCHAR(24);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS card_last4 CHAR(4);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS provider_ref VARCHAR(128);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS failure_reason TEXT;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS paid_at TIMESTAMPTZ;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(96);

CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_receipt_number
    ON payments (receipt_number) WHERE receipt_number IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_idempotency_key
    ON payments (idempotency_key) WHERE idempotency_key IS NOT NULL;
-- Keep legacy paid rows without paid_at; enforce uniqueness for new paid rows.
CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_one_paid_per_booking
    ON payments (booking_id) WHERE status = 'paid' AND paid_at IS NOT NULL;

COMMIT;
