-- Session State Management Schema
-- Tracks weather fetch operations and their checkpoints for resumption

CREATE TABLE IF NOT EXISTS session_state (
    session_id TEXT PRIMARY KEY,
    fetch_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_checkpoint_at TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    latitude REAL,
    longitude REAL,
    state_code TEXT,
    fetch_type TEXT NOT NULL,
    partial_data TEXT,
    metadata TEXT,
    UNIQUE(fetch_id)
);

CREATE TABLE IF NOT EXISTS checkpoint_history (
    checkpoint_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    checkpoint_number INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    checkpoint_data TEXT NOT NULL,
    items_processed INTEGER DEFAULT 0,
    total_items INTEGER,
    status TEXT DEFAULT 'completed',
    FOREIGN KEY (session_id) REFERENCES session_state(session_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_session_state_status ON session_state(status);
CREATE INDEX IF NOT EXISTS idx_session_state_expires_at ON session_state(expires_at);
CREATE INDEX IF NOT EXISTS idx_checkpoint_history_session_id ON checkpoint_history(session_id);
CREATE INDEX IF NOT EXISTS idx_checkpoint_history_created_at ON checkpoint_history(created_at);
