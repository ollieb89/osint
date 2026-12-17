CREATE TABLE IF NOT EXISTS watchlist_vessels (
    imo VARCHAR(20) PRIMARY KEY,
    mmsi VARCHAR(20),
    name VARCHAR(100) NOT NULL,
    flag VARCHAR(100),
    last_known_location VARCHAR(255),
    risk_level VARCHAR(20) DEFAULT 'MONITOR',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS osint_events (
    id SERIAL PRIMARY KEY,
    source VARCHAR(50) NOT NULL,
    category VARCHAR(50) NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    raw_payload JSONB,
    severity VARCHAR(20) DEFAULT 'GROEN',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS check_runs (
    id SERIAL PRIMARY KEY,
    trigger_type VARCHAR(20) NOT NULL,
    stoplicht_status VARCHAR(20) NOT NULL,
    summary TEXT,
    ran_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dossier_items (
    id SERIAL PRIMARY KEY,
    category VARCHAR(40) NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL DEFAULT '',
    source_url TEXT,
    event_date VARCHAR(40) NOT NULL DEFAULT '',
    confidence VARCHAR(20) NOT NULL DEFAULT 'B2',
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    content_hash VARCHAR(64) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS dossier_items_category_idx ON dossier_items(category);

CREATE TABLE IF NOT EXISTS dossier_documents (
    id SERIAL PRIMARY KEY,
    drive_file_id VARCHAR(128) NOT NULL UNIQUE,
    name TEXT NOT NULL,
    mime_type VARCHAR(255) NOT NULL DEFAULT '',
    folder_path TEXT NOT NULL DEFAULT '',
    category VARCHAR(40) NOT NULL DEFAULT 'BRON',
    web_view_link TEXT,
    file_size BIGINT NOT NULL DEFAULT 0,
    drive_modified_time TIMESTAMPTZ,
    content_sha256 VARCHAR(64) NOT NULL DEFAULT '',
    full_text TEXT NOT NULL DEFAULT '',
    page_count INTEGER NOT NULL DEFAULT 0,
    char_count INTEGER NOT NULL DEFAULT 0,
    synced_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS dossier_documents_category_idx ON dossier_documents(category);
CREATE INDEX IF NOT EXISTS dossier_documents_fts_idx ON dossier_documents
    USING GIN (to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')));

INSERT INTO watchlist_vessels (imo, mmsi, name, flag, last_known_location) VALUES
('8812899', '630001325', 'RAPTOR', 'Guinee-Bissau', 'Dakar'),
('8807337', '667001801', 'SERVAL', 'Sierra Leone', 'Dakar'),
('9130896', '341201002', 'BLUE STAR', 'Saint Kitts & Nevis', 'Lomé / Abidjan'),
('9139115', NULL, 'HELEN H', 'San Marino', 'Yalova (TR)')
ON CONFLICT (imo) DO NOTHING;
