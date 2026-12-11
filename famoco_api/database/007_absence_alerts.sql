-- Alertes d'absences : un e-mail à l'étudiant quand ses absences NON justifiées atteignent ABSENCE_ALERT_THRESHOLD
-- sur ABSENCE_ALERT_WINDOW_DAYS. Une ligne = une alerte décidée ; l'envoi se fait ensuite (file d'envoi).
-- L'adresse e-mail n'est PAS stockée ici : elle est lue chez EPITECH au moment de l'envoi.
CREATE TABLE absence_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL CHECK (student_id > 0),
    student_nom TEXT NOT NULL,
    absences INTEGER NOT NULL CHECK (absences > 0),       -- absences non justifiées sur la fenêtre, à la décision
    window_start TEXT NOT NULL,                            -- début de la fenêtre de décompte (UTC)
    triggered_by TEXT NOT NULL CHECK (length(triggered_by) BETWEEN 1 AND 64),  -- famoco:<id> ou admin
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed', 'skipped')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    sent_at TEXT,
    error TEXT CHECK (error IS NULL OR length(error) <= 300),
    CHECK ((status = 'sent') = (sent_at IS NOT NULL))
);
CREATE INDEX idx_absence_alerts_student ON absence_alerts(student_id, id);
CREATE INDEX idx_absence_alerts_status ON absence_alerts(status, id);
