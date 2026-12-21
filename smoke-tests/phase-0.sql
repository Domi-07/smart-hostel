-- Phase 0: confirm the supplied database is PostgreSQL and the expected core tables exist.
SELECT current_database() AS database_name,
       current_setting('server_version') AS server_version,
       COUNT(*) FILTER (WHERE table_name IN ('users','students','rooms','bookings','payments')) AS core_table_count
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE';
