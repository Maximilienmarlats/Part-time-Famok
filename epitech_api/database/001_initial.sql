CREATE TABLE rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL UNIQUE CHECK(length(trim(nom)) BETWEEN 1 AND 120)
);
CREATE TABLE students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_card_id TEXT NOT NULL UNIQUE CHECK(length(trim(student_card_id)) BETWEEN 1 AND 80),
    nom TEXT NOT NULL CHECK(length(trim(nom)) BETWEEN 1 AND 120)
);
CREATE TABLE activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL CHECK(length(trim(nom)) BETWEEN 1 AND 120),
    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE RESTRICT,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    CHECK(ends_at > starts_at)
);
CREATE TABLE registrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
    activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE RESTRICT,
    UNIQUE(student_id, activity_id)
);
CREATE INDEX idx_activities_room_start ON activities(room_id, starts_at);
CREATE INDEX idx_activities_start_end ON activities(starts_at, ends_at);
CREATE INDEX idx_registrations_activity ON registrations(activity_id);
CREATE TABLE seed_history (name TEXT PRIMARY KEY);
