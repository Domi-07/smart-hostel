-- Phase 5: read-only profile and booking data availability check.
SELECT COUNT(*) AS student_count FROM students;
SELECT COUNT(*) AS active_booking_count FROM bookings WHERE status = 'active';
SELECT COUNT(*) AS paid_payment_count FROM payments WHERE status = 'paid';
