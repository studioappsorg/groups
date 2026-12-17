-- 1.1: How Groups looks to each person (light or dark, background, colour), chosen on their
-- Account page. Packed as portal/looks.py keeps it; '' until they choose.
ALTER TABLE people ADD COLUMN look TEXT NOT NULL DEFAULT '';
