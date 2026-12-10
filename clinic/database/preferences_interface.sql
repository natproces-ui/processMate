-- Préférences d'interface d'un compte (épingles de la barre latérale), les mêmes d'un poste à l'autre.
-- Idempotent. Lu et écrit par le serveur seulement (clé de service) : RLS activée, aucune politique pour les clients.
CREATE TABLE IF NOT EXISTS user_preferences (
  user_id       UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  sidebar_pins  JSONB,
  updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE user_preferences ENABLE ROW LEVEL SECURITY;
