-- Phase 2: safe payment metadata and duplicate-payment guard.
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'payments'
  AND column_name IN ('receipt_number','card_brand','card_last4','provider_ref','failure_reason','paid_at','idempotency_key')
ORDER BY column_name;

SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public' AND tablename = 'payments'
  AND indexname IN ('ux_payments_receipt_number','ux_payments_idempotency_key','ux_payments_one_paid_per_booking')
ORDER BY indexname;

SELECT booking_id, COUNT(*) AS paid_rows
FROM payments
WHERE status = 'paid'
GROUP BY booking_id
HAVING COUNT(*) > 1;
