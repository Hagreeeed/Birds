CREATE TABLE species_view_history (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    species_id INT NOT NULL REFERENCES species(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_species_view_history_user_time ON species_view_history(user_id, created_at DESC);
