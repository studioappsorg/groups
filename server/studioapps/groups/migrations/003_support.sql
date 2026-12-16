-- 0.12: a group can be suspended (by its business, or by Studio Apps support on hosted): it's
-- Not found to everyone but the business's staff until it's restored.
ALTER TABLE groups ADD COLUMN suspended_at TEXT;
ALTER TABLE groups ADD COLUMN suspended_why TEXT NOT NULL DEFAULT '';
