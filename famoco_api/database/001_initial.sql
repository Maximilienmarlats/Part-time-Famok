CREATE TABLE famocos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL CHECK(length(trim(nom)) BETWEEN 1 AND 120),
    room_id INTEGER NOT NULL CHECK(room_id > 0)
);
CREATE INDEX idx_famocos_room ON famocos(room_id);
CREATE TABLE seed_history (name TEXT PRIMARY KEY);
