-- Spécification par applicatif : scope_type « applicatif », scope_id = id de l'applicatif (table tools)
ALTER TABLE specifications DROP CONSTRAINT IF EXISTS specifications_scope_type_check;
ALTER TABLE specifications ADD CONSTRAINT specifications_scope_type_check
    CHECK (scope_type IN ('theme', 'category', 'subcategory', 'procedures', 'applicatif'));
NOTIFY pgrst, 'reload schema';
