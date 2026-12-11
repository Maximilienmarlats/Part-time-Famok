-- Partie 3 : appel par session.
-- La table scans (badgeage automatique sans appel explicite) est remplacée par les sessions d'appel :
-- garder les deux donnerait deux sources de vérité différentes pour la présence.
DROP TABLE scans;

-- Une session = l'appel d'UNE activité EPITECH. UNIQUE(activity_id) : une activité ne peut avoir qu'un appel,
-- ce qui rend le démarrage idempotent (deux terminaux de la même salle rejoignent la même session).
CREATE TABLE attendance_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id INTEGER NOT NULL UNIQUE CHECK(activity_id > 0),
    activity_nom TEXT NOT NULL,
    activity_starts_at TEXT NOT NULL,
    activity_ends_at TEXT NOT NULL,
    room_id INTEGER NOT NULL CHECK(room_id > 0),
    famoco_id INTEGER REFERENCES famocos(id) ON DELETE SET NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'closed')),
    CHECK ((status = 'open' AND ended_at IS NULL) OR (status = 'closed' AND ended_at IS NOT NULL))
);

-- Une ligne par étudiant attendu. UNIQUE(session, étudiant) : impossible d'avoir deux présences.
CREATE TABLE attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES attendance_sessions(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL CHECK(student_id > 0),
    student_nom TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'present', 'absent')),
    scanned_at TEXT,
    UNIQUE (session_id, student_id),
    CHECK ((status = 'present') = (scanned_at IS NOT NULL))
);
CREATE INDEX idx_attendance_sessions_famoco ON attendance_sessions(famoco_id, status);

-- Règle 5 garantie par la base elle-même : une session clôturée est figée.
CREATE TRIGGER attendance_closed_no_insert BEFORE INSERT ON attendance_records
WHEN (SELECT status FROM attendance_sessions WHERE id = NEW.session_id) = 'closed'
BEGIN SELECT RAISE(ABORT, 'session clôturée'); END;

CREATE TRIGGER attendance_closed_no_update BEFORE UPDATE ON attendance_records
WHEN (SELECT status FROM attendance_sessions WHERE id = OLD.session_id) = 'closed'
BEGIN SELECT RAISE(ABORT, 'session clôturée'); END;

CREATE TRIGGER attendance_closed_no_delete BEFORE DELETE ON attendance_records
WHEN (SELECT status FROM attendance_sessions WHERE id = OLD.session_id) = 'closed'
BEGIN SELECT RAISE(ABORT, 'session clôturée'); END;

-- Limité à status/ended_at : la suppression d'un Famoco (famoco_id -> NULL) reste possible.
CREATE TRIGGER attendance_no_reopen BEFORE UPDATE OF status, ended_at ON attendance_sessions
WHEN OLD.status = 'closed'
BEGIN SELECT RAISE(ABORT, 'session clôturée'); END;

-- Seule clôture valide : aucune ligne encore 'pending'.
CREATE TRIGGER attendance_close_requires_no_pending BEFORE UPDATE OF status ON attendance_sessions
WHEN NEW.status = 'closed' AND EXISTS (SELECT 1 FROM attendance_records WHERE session_id = OLD.id AND status = 'pending')
BEGIN SELECT RAISE(ABORT, 'étudiants encore en attente'); END;
