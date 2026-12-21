BEGIN;
SET LOCAL search_path TO public;
LOCK TABLE students, applications, bookings, rooms, payments IN SHARE ROW EXCLUSIVE MODE;
-- Keep at most one active booking for the student's currently assigned room.
-- Cancel conflicting active bookings only when they have no paid payment history.
UPDATE bookings AS stale
SET status = 'cancelled'
FROM students
WHERE students.id = stale.student_id
  AND students.room_id IS NOT NULL
  AND stale.status = 'active'
  AND stale.room_id IS DISTINCT FROM students.room_id
  AND (
      SELECT COUNT(*)
      FROM bookings AS current_booking
      WHERE current_booking.student_id = students.id
        AND current_booking.status = 'active'
        AND current_booking.room_id = students.room_id
  ) <= 1
  AND NOT EXISTS (
      SELECT 1 FROM payments
      WHERE payments.booking_id = stale.id
        AND payments.status = 'paid'
  );

-- Convert pre-existing admin room assignments into the application + booking
-- records required by the current student payment flow. Run after migrations 001 and 002.
UPDATE applications AS application
SET status = 'used',
    decided_at = COALESCE(application.decided_at, NOW()),
    admin_comment = CASE
        WHEN application.admin_comment = '' THEN 'Бұрын бекітілген бөлмеге байланысты бронь қалпына келтірілді'
        ELSE application.admin_comment
    END
FROM students
WHERE students.id = application.student_id
  AND students.room_id IS NOT NULL
  AND application.status IN ('pending', 'approved');

INSERT INTO applications (student_id, status, student_note, admin_comment, decided_at)
SELECT students.id, 'used', '',
       'Бұрын бекітілген бөлмеге байланысты бронь қалпына келтірілді', NOW()
FROM students
WHERE students.room_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM applications
      WHERE applications.student_id = students.id AND applications.status = 'used'
  );

INSERT INTO bookings (student_id, room_id, check_in, check_out, status)
SELECT students.id, students.room_id, CURRENT_DATE, NULL, 'active'
FROM students
WHERE students.room_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM bookings
      WHERE bookings.student_id = students.id AND bookings.status = 'active'
  )
  AND EXISTS (
      SELECT 1 FROM applications
      WHERE applications.student_id = students.id AND applications.status = 'used'
  );

UPDATE rooms
SET status = CASE
    WHEN rooms.status = 'maintenance' THEN rooms.status
    WHEN (SELECT COUNT(*) FROM students WHERE students.room_id = rooms.id) >= rooms.capacity THEN 'occupied'
    ELSE 'available'
END;

COMMIT;
