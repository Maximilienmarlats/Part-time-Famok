-- v3 : retard, scans hors ligne, corrections d'absence.

-- Retard : minutes écoulées depuis le début de l'activité au moment du scan, renseigné seulement au-delà de
-- LATE_AFTER_MINUTES (figé au scan : changer le réglage ne réécrit pas le passé).
ALTER TABLE attendance_records ADD COLUMN late_minutes INTEGER CHECK (late_minutes IS NULL OR late_minutes > 0);
-- 1 = carte lue pendant une coupure réseau, transmise plus tard par le terminal avec son heure de lecture.
ALTER TABLE attendance_records ADD COLUMN offline INTEGER NOT NULL DEFAULT 0 CHECK (offline IN (0, 1));

-- Corrections après clôture (absence justifiée, présence reconnue, retour à « absent »).
-- AJOUT SEUL : l'appel clôturé reste figé (triggers de 003) ; une correction s'ajoute par-dessus, la plus
-- récente fait foi, l'historique complet reste lisible. Se tromper = ajouter une nouvelle correction.
CREATE TABLE attendance_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    student_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('present', 'absent', 'justified')),
    reason TEXT NOT NULL CHECK (length(reason) BETWEEN 3 AND 300),
    author TEXT NOT NULL CHECK (length(author) BETWEEN 1 AND 64),
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id, student_id) REFERENCES attendance_records(session_id, student_id)
);
CREATE INDEX idx_attendance_corrections_record ON attendance_corrections(session_id, student_id, id);

CREATE TRIGGER attendance_corrections_no_update BEFORE UPDATE ON attendance_corrections
BEGIN SELECT RAISE(ABORT, 'corrections : ajout seul'); END;
CREATE TRIGGER attendance_corrections_no_delete BEFORE DELETE ON attendance_corrections
BEGIN SELECT RAISE(ABORT, 'corrections : ajout seul'); END;
-- On ne corrige qu'un appel terminé (pendant l'appel, on scanne).
CREATE TRIGGER attendance_corrections_closed_only BEFORE INSERT ON attendance_corrections
WHEN (SELECT status FROM attendance_sessions WHERE id = NEW.session_id) IS NOT 'closed'
BEGIN SELECT RAISE(ABORT, 'correction possible seulement sur un appel terminé'); END;

-- Statut effectif d'un étudiant : celui de l'appel, remplacé par la dernière correction s'il y en a une.
-- status : pending / present / absent (une absence justifiée reste « absent », avec justified = 1).
CREATE VIEW attendance_effective AS
SELECT r.id, r.session_id, r.student_id, r.student_nom, r.scanned_at, r.offline,
       r.status AS initial_status,
       CASE WHEN c.status IS NULL THEN r.status WHEN c.status = 'justified' THEN 'absent' ELSE c.status END AS status,
       COALESCE(c.status = 'justified', 0) AS justified,
       CASE WHEN COALESCE(c.status, r.status) = 'present' THEN r.late_minutes END AS late_minutes,
       c.id AS correction_id, c.status AS correction_status, c.reason AS correction_reason,
       c.author AS correction_author, c.created_at AS correction_at
FROM attendance_records r
LEFT JOIN attendance_corrections c ON c.id = (
    SELECT MAX(id) FROM attendance_corrections k WHERE k.session_id = r.session_id AND k.student_id = r.student_id);
