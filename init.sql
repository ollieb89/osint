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

CREATE TABLE IF NOT EXISTS app_settings (
    key VARCHAR(64) PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS intelligence_gaps (
    id INTEGER PRIMARY KEY,
    priority VARCHAR(20) NOT NULL DEFAULT 'HOOG',
    title TEXT NOT NULL,
    why TEXT NOT NULL DEFAULT '',
    status VARCHAR(30) NOT NULL DEFAULT 'Open',
    notes TEXT NOT NULL DEFAULT '',
    scan_queries JSONB NOT NULL DEFAULT '[]'::jsonb,
    pivots JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_scanned_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS gap_findings (
    id SERIAL PRIMARY KEY,
    gap_id INTEGER NOT NULL REFERENCES intelligence_gaps(id) ON DELETE CASCADE,
    source_type VARCHAR(20) NOT NULL,
    title TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    url TEXT,
    doc_id INTEGER,
    severity VARCHAR(20) NOT NULL DEFAULT 'GROEN',
    status VARCHAR(20) NOT NULL DEFAULT 'NIEUW',
    finding_hash VARCHAR(64) NOT NULL UNIQUE,
    found_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS gap_findings_gap_idx ON gap_findings(gap_id, status);
CREATE INDEX IF NOT EXISTS gap_findings_found_at_idx ON gap_findings(found_at DESC);
CREATE INDEX IF NOT EXISTS osint_events_cat_created_idx ON osint_events(category, created_at DESC);
CREATE INDEX IF NOT EXISTS check_runs_ran_at_idx ON check_runs(ran_at DESC);

CREATE TABLE IF NOT EXISTS evidence_vault (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(64) UNIQUE,
    title TEXT NOT NULL,
    item_type VARCHAR(60) NOT NULL DEFAULT 'Geverifieerd Feit',
    url TEXT,
    admiralty VARCHAR(10) NOT NULL DEFAULT 'B2',
    description TEXT NOT NULL DEFAULT '',
    sha256_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

INSERT INTO watchlist_vessels (imo, mmsi, name, flag, last_known_location) VALUES
('8812899', '630001325', 'RAPTOR', 'Guinee-Bissau', 'Dakar'),
('8807337', '667001801', 'SERVAL', 'Sierra Leone', 'Dakar'),
('9130896', '341201002', 'BLUE STAR', 'Saint Kitts & Nevis', 'Lomé / Abidjan'),
('9139115', NULL, 'HELEN H', 'San Marino', 'Yalova (TR)')
ON CONFLICT (imo) DO NOTHING;
