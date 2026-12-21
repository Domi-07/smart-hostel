-- ҚАУІПТІ: осы скрипт public схемасындағы барлық деректі өшіреді.
-- Кестелер мен олардың құрылымы сақталады. Тек ddaiynov@gmail.com әкімші аккаунты қалады.
-- Алдымен current_database() мәнін және төмендегі әкімші аккаунтын тексеріңіз.

SELECT current_database() AS database_name;
SELECT id, email, role
FROM public.users
WHERE lower(btrim(email)) = lower('ddaiynov@gmail.com');

BEGIN;

DO $reset$
DECLARE
    keep_admin_id INTEGER;
    matching_email_count BIGINT;
    matching_admin_count BIGINT;
BEGIN
    SELECT COUNT(*), COUNT(*) FILTER (WHERE role = 'admin'), MIN(id) FILTER (WHERE role = 'admin')
    INTO matching_email_count, matching_admin_count, keep_admin_id
    FROM public.users
    WHERE lower(btrim(email)) = lower('ddaiynov@gmail.com');

    IF matching_email_count <> 1 OR matching_admin_count <> 1 OR keep_admin_id IS NULL THEN
        RAISE EXCEPTION 'Reset тоқтатылды: ddaiynov@gmail.com адресімен дәл бір admin аккаунты табылмады.';
    END IF;

    PERFORM 1 FROM public.users WHERE id = keep_admin_id FOR UPDATE;

    TRUNCATE TABLE
        public.email_registration_verifications,
        public.gateway_payment_attempts,
        public.hostel_announcements,
        public.hostel_application_events,
        public.hostel_applications,
        public.hostel_notifications,
        public.hostel_portal_settings,
        public.hostel_support_messages,
        public.hostel_support_tickets,
        public.payments,
        public.applications,
        public.bookings,
        public.students,
        public.rooms
    RESTART IDENTITY;

    DELETE FROM public.users WHERE id <> keep_admin_id;
    PERFORM setval(pg_get_serial_sequence('public.users', 'id'), keep_admin_id, true);

    IF (SELECT COUNT(*) FROM public.users) <> 1
       OR (SELECT COUNT(*) FROM public.users WHERE id = keep_admin_id AND role = 'admin') <> 1 THEN
        RAISE EXCEPTION 'Reset тексерісі өтпеді; транзакцияны кері қайтарыңыз.';
    END IF;

    RAISE NOTICE 'Деректер тазартылды. Қалған аккаунт: ddaiynov@gmail.com';
END
$reset$;

SELECT id, email, role FROM public.users;
SELECT 'rooms' AS table_name, COUNT(*) AS rows_left FROM public.rooms
UNION ALL SELECT 'students', COUNT(*) FROM public.students
UNION ALL SELECT 'bookings', COUNT(*) FROM public.bookings
UNION ALL SELECT 'payments', COUNT(*) FROM public.payments
UNION ALL SELECT 'applications', COUNT(*) FROM public.applications
UNION ALL SELECT 'hostel_applications', COUNT(*) FROM public.hostel_applications
UNION ALL SELECT 'hostel_announcements', COUNT(*) FROM public.hostel_announcements
UNION ALL SELECT 'hostel_support_tickets', COUNT(*) FROM public.hostel_support_tickets
ORDER BY table_name;

COMMIT;