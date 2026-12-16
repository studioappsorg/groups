-- 0.8: a group's classes from Bookings (bookings.py). JSON list of Bookings class type ids.
ALTER TABLE groups ADD COLUMN bookings_types TEXT NOT NULL DEFAULT '[]';
