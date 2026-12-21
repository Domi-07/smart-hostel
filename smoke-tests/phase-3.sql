-- Phase 3: verify legacy room assignments now have an active booking and used application.
SELECT students.id AS student_id, students.room_id
FROM students
WHERE students.room_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM bookings
      WHERE bookings.student_id = students.id AND bookings.status = 'active'
  )
ORDER BY students.id;

SELECT students.id AS student_id, students.room_id, COUNT(bookings.id) AS active_bookings
FROM students
LEFT JOIN bookings ON bookings.student_id = students.id AND bookings.status = 'active'
WHERE students.room_id IS NOT NULL
GROUP BY students.id, students.room_id
HAVING COUNT(bookings.id) <> 1
ORDER BY students.id;

SELECT students.id AS student_id
FROM students
WHERE students.room_id IS NOT NULL
  AND NOT EXISTS (
       SELECT 1 FROM applications
       WHERE applications.student_id = students.id AND applications.status = 'used'
  )
ORDER BY students.id;

SELECT c.relname AS table_name, con.conname, pg_get_constraintdef(con.oid) AS definition
FROM pg_constraint AS con
JOIN pg_class AS c ON c.oid = con.conrelid
WHERE con.connamespace = 'public'::regnamespace
  AND c.relname IN ('rooms', 'bookings', 'payments', 'students')
ORDER BY c.relname, con.conname;

SELECT status, COUNT(*) AS room_count FROM rooms GROUP BY status ORDER BY status;
