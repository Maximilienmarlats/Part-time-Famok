-- v4 : badge encadrant, présence manuelle, pointage de sortie, santé du parc.

-- Encadrants (pédagogie) autorisés à ouvrir / terminer un appel et à valider une présence sans carte.
-- Le numéro de badge n'est JAMAIS stocké en clair : empreinte HMAC-SHA256 (clé AUDIT_KEY) + 4 derniers caractères
-- pour que l'admin reconnaisse le badge.
CREATE TABLE supervisors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL CHECK (length(trim(nom)) BETWEEN 1 AND 120),
    card_hash TEXT NOT NULL UNIQUE CHECK (length(card_hash) = 64 AND card_hash NOT GLOB '*[^0-9a-f]*'),
    card_hint TEXT NOT NULL CHECK (length(card_hint) BETWEEN 1 AND 4),
    created_at TEXT NOT NULL,
    -- Jamais supprimé (il est cité par des appels terminés, figés) : un badge retiré passe à active = 0.
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);
CREATE TRIGGER supervisors_no_delete BEFORE DELETE ON supervisors
BEGIN SELECT RAISE(ABORT, 'encadrant : désactiver plutôt que supprimer'); END;

-- Qui a ouvert / terminé l'appel avec son badge (NULL = sans badge, quand le badge n'est pas exigé).
ALTER TABLE attendance_sessions ADD COLUMN opened_by_supervisor INTEGER REFERENCES supervisors(id);
ALTER TABLE attendance_sessions ADD COLUMN closed_by_supervisor INTEGER REFERENCES supervisors(id);

-- Méthode de la présence : carte lue, ou validée à la main par un encadrant (carte oubliée / illisible).
ALTER TABLE attendance_records ADD COLUMN method TEXT NOT NULL DEFAULT 'card' CHECK (method IN ('card', 'manual'));
ALTER TABLE attendance_records ADD COLUMN manual_by INTEGER REFERENCES supervisors(id);
-- Pointage de sortie : heure du 2ᵉ scan, et minutes avant la fin de l'activité si départ anticipé.
ALTER TABLE attendance_records ADD COLUMN left_at TEXT;
ALTER TABLE attendance_records ADD COLUMN early_leave_minutes INTEGER CHECK (early_leave_minutes IS NULL OR early_leave_minutes > 0);

-- Options Famoco d'une activité EPITECH (Famoco n'écrit jamais chez EPITECH : elles vivent ici).
CREATE TABLE activity_options (
    activity_id INTEGER PRIMARY KEY CHECK (activity_id > 0),
    exit_scan INTEGER NOT NULL DEFAULT 0 CHECK (exit_scan IN (0, 1)),
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL CHECK (length(updated_by) BETWEEN 1 AND 64)
);

-- Santé du terminal, envoyée par l'application (POST /famocos/{id}/heartbeat).
ALTER TABLE famocos ADD COLUMN battery_percent INTEGER CHECK (battery_percent IS NULL OR battery_percent BETWEEN 0 AND 100);
ALTER TABLE famocos ADD COLUMN charging INTEGER CHECK (charging IS NULL OR charging IN (0, 1));
ALTER TABLE famocos ADD COLUMN nfc_enabled INTEGER CHECK (nfc_enabled IS NULL OR nfc_enabled IN (0, 1));
ALTER TABLE famocos ADD COLUMN app_version TEXT CHECK (app_version IS NULL OR length(app_version) <= 32);
ALTER TABLE famocos ADD COLUMN health_at TEXT;

-- La vue des statuts effectifs reprend les nouvelles colonnes (sortie et méthode n'ont de sens que pour un présent).
DROP VIEW attendance_effective;
CREATE VIEW attendance_effective AS
SELECT r.id, r.session_id, r.student_id, r.student_nom, r.scanned_at, r.offline,
       r.status AS initial_status,
       CASE WHEN c.status IS NULL THEN r.status WHEN c.status = 'justified' THEN 'absent' ELSE c.status END AS status,
       COALESCE(c.status = 'justified', 0) AS justified,
       CASE WHEN COALESCE(c.status, r.status) = 'present' THEN r.late_minutes END AS late_minutes,
       CASE WHEN COALESCE(c.status, r.status) = 'present' THEN r.method END AS method,
       CASE WHEN COALESCE(c.status, r.status) = 'present' THEN r.left_at END AS left_at,
       CASE WHEN COALESCE(c.status, r.status) = 'present' THEN r.early_leave_minutes END AS early_leave_minutes,
       c.id AS correction_id, c.status AS correction_status, c.reason AS correction_reason,
       c.author AS correction_author, c.created_at AS correction_at
FROM attendance_records r
LEFT JOIN attendance_corrections c ON c.id = (
    SELECT MAX(id) FROM attendance_corrections k WHERE k.session_id = r.session_id AND k.student_id = r.student_id);
