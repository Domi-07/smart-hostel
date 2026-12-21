-- Phase 4: inspect legacy identity/email columns before deploying auth changes.
SELECT column_name, data_type, character_maximum_length, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'users'
  AND column_name IN ('id','email','password_hash','role')
ORDER BY ordinal_position;

SELECT lower(email) AS normalized_email, COUNT(*) AS matching_accounts
FROM users
GROUP BY lower(email)
HAVING COUNT(*) > 1;

SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public' AND tablename = 'users' AND indexname = 'ux_users_email_lower';
