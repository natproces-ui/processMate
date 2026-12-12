-- Applicatifs : un nom unique par organisation, et non pour toute la plateforme (2026-12-12).
-- Avant : « Excel » chez une organisation empêchait « Excel » chez une autre (contrainte tools_name_key),
-- et la création d'un applicatif déjà connu ailleurs échouait.
ALTER TABLE tools DROP CONSTRAINT IF EXISTS tools_name_key;
CREATE UNIQUE INDEX IF NOT EXISTS tools_organisation_name_key ON tools (organisation_id, name);
