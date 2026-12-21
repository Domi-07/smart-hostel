-- Phase 6: summarize the real schema objects expected by the application.
SELECT table_name, COUNT(*) AS column_count
FROM information_schema.columns
WHERE table_schema = 'public'
GROUP BY table_name
ORDER BY table_name;

SELECT schemaname, tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('users','rooms','applications','bookings','payments')
ORDER BY tablename, indexname;
