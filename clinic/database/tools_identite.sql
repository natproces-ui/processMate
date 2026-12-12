-- Fiche d'identité d'un applicatif : ce qu'on demande d'abord à un référentiel applicatif
-- (à quoi il sert, qui en répond, où il en est de sa vie, ce qu'il pèse pour l'activité).
-- À coller dans l'éditeur SQL de Supabase. Sans effet sur les données existantes : six colonnes vides.

ALTER TABLE tools ADD COLUMN IF NOT EXISTS description    TEXT;  -- rôle de l'applicatif, en une ou deux phrases
ALTER TABLE tools ADD COLUMN IF NOT EXISTS vendor         TEXT;  -- éditeur ou fournisseur
ALTER TABLE tools ADD COLUMN IF NOT EXISTS business_owner TEXT;  -- responsable métier
ALTER TABLE tools ADD COLUMN IF NOT EXISTS it_owner       TEXT;  -- responsable informatique
ALTER TABLE tools ADD COLUMN IF NOT EXISTS lifecycle      TEXT
    CHECK (lifecycle IN ('en_projet', 'en_service', 'en_remplacement', 'retire'));
ALTER TABLE tools ADD COLUMN IF NOT EXISTS criticality    TEXT
    CHECK (criticality IN ('haute', 'moyenne', 'faible'));

-- l'API lit le schéma en cache : le recharger pour qu'elle voie les nouvelles colonnes
NOTIFY pgrst, 'reload schema';
