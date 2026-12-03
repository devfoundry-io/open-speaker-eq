-- Esquema SQLite listo para Room / Android (open-speaker-eq)
-- Licencia de datos comunitarios: CC BY 4.0

CREATE TABLE IF NOT EXISTS speakers (
    id TEXT PRIMARY KEY NOT NULL,
    model_name TEXT NOT NULL,
    brand TEXT NOT NULL,
    category TEXT NOT NULL CHECK (
        category IN (
            'compact_portable',
            'tower_subwoofer',
            'party_trolley',
            'soundbar',
            'bookshelf'
        )
    ),
    is_generic_category_profile INTEGER NOT NULL DEFAULT 1 CHECK (is_generic_category_profile IN (0, 1)),
    confidence_level TEXT NOT NULL CHECK (
        confidence_level IN (
            'estimado',
            'medido_comunidad',
            'medido_verificado',
            'oficial'
        )
    ),
    data_source TEXT NOT NULL,
    claimed_pmpo_label TEXT,
    model_aliases_json TEXT NOT NULL DEFAULT '[]',
    freq_min_hz REAL NOT NULL CHECK (freq_min_hz >= 30 AND freq_min_hz <= 300),
    freq_max_hz REAL NOT NULL CHECK (freq_max_hz >= 8000 AND freq_max_hz <= 24000),
    impedance_ohms REAL NOT NULL CHECK (impedance_ohms >= 2 AND impedance_ohms <= 16),
    power_rms_watts REAL NOT NULL CHECK (power_rms_watts >= 1 AND power_rms_watts <= 500),
    power_peak_watts REAL,
    sensitivity_db REAL,
    driver_type TEXT NOT NULL CHECK (driver_type IN ('full_range', '2_way_woofer_tweeter')),
    enclosure_type TEXT NOT NULL CHECK (
        enclosure_type IN (
            'passive_radiator_compact',
            'bass_reflex_plastic',
            'bass_reflex_plastic_large'
        )
    ),
    connections_json TEXT NOT NULL DEFAULT '["bluetooth"]',
    notes TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_speakers_category ON speakers(category);
CREATE INDEX IF NOT EXISTS idx_speakers_confidence ON speakers(confidence_level);

CREATE TABLE IF NOT EXISTS custom_eq_profiles (
    profile_id TEXT PRIMARY KEY NOT NULL,
    speaker_id TEXT NOT NULL,
    profile_name TEXT NOT NULL,
    preset_id TEXT NOT NULL,
    band_offsets_json TEXT NOT NULL,
    bass_shelf_db REAL NOT NULL DEFAULT 0.0,
    treble_shelf_db REAL NOT NULL DEFAULT 0.0,
    stereo_width_pct INTEGER NOT NULL DEFAULT 100,
    hpf_enabled INTEGER NOT NULL DEFAULT 1,
    limiter_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (speaker_id) REFERENCES speakers(id) ON DELETE CASCADE
);
