ALTER TABLE species ADD COLUMN IF NOT EXISTS common_name_ua VARCHAR(255);
ALTER TABLE species ADD COLUMN IF NOT EXISTS order_name VARCHAR(100);
ALTER TABLE species ADD COLUMN IF NOT EXISTS order_name_ua VARCHAR(100);
ALTER TABLE species ADD COLUMN IF NOT EXISTS family_name VARCHAR(100);
ALTER TABLE species ADD COLUMN IF NOT EXISTS family_name_ua VARCHAR(100);
ALTER TABLE species ADD COLUMN IF NOT EXISTS conservation_status VARCHAR(10);
ALTER TABLE species ADD COLUMN IF NOT EXISTS description_ua TEXT;
ALTER TABLE species ADD COLUMN IF NOT EXISTS fun_facts_ua TEXT;
ALTER TABLE species ADD COLUMN IF NOT EXISTS habitat_ua VARCHAR(255);
ALTER TABLE species ADD COLUMN IF NOT EXISTS size_category VARCHAR(20);
ALTER TABLE species ADD COLUMN IF NOT EXISTS migratory BOOLEAN;
ALTER TABLE species ADD COLUMN IF NOT EXISTS taxon_id BIGINT;
ALTER TABLE species ADD COLUMN IF NOT EXISTS wiki_url TEXT;
ALTER TABLE species ADD COLUMN IF NOT EXISTS meta_updated_at TIMESTAMP;

CREATE TABLE IF NOT EXISTS app_users (
    id UUID PRIMARY KEY,
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash VARCHAR(120) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    token_hash CHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS recognition_history (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    thumbnail BYTEA,
    thumbnail_content_type VARCHAR(80),
    winner_species_id INT REFERENCES species(id),
    selected_species_id INT REFERENCES species(id),
    decision_status VARCHAR(32) NOT NULL,
    confidence DOUBLE PRECISION,
    ai_snapshot JSONB NOT NULL,
    model_run_ids VARCHAR(120) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_recognition_history_user_time ON recognition_history(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS search_history (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    query VARCHAR(255) NOT NULL,
    result_count INT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_search_history_user_time ON search_history(user_id, created_at DESC);
