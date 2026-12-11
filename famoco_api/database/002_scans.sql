-- Étape 3 : historique des badgeages. Les noms sont copiés au moment du scan
-- pour garder un historique lisible même si les données EPITECH changent.
CREATE TABLE scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    famoco_id INTEGER REFERENCES famocos(id) ON DELETE SET NULL,
    room_id INTEGER NOT NULL CHECK(room_id > 0),
    card_id TEXT NOT NULL CHECK(length(trim(card_id)) BETWEEN 1 AND 80),
    scanned_at TEXT NOT NULL,
    result TEXT NOT NULL CHECK(result IN ('autorise', 'deja_pointe', 'non_inscrit', 'aucune_activite', 'carte_inconnue')),
    student_id INTEGER,
    student_nom TEXT,
    activity_id INTEGER,
    activity_nom TEXT
);
CREATE INDEX idx_scans_presence ON scans(activity_id, student_id, result);
CREATE INDEX idx_scans_time ON scans(scanned_at);
CREATE INDEX idx_scans_famoco ON scans(famoco_id, scanned_at);
