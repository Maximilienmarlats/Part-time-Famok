-- v5 : fermeture automatique des appels oubliés, récap hebdomadaire du parc.

-- 1 = appel terminé par le serveur (personne n'a touché TERMINER, AUTO_CLOSE_AFTER_MINUTES après la fin de l'activité).
-- Renseigné dans la même mise à jour que la clôture (trigger attendance_no_reopen : status / ended_at seulement).
ALTER TABLE attendance_sessions ADD COLUMN auto_closed INTEGER NOT NULL DEFAULT 0 CHECK (auto_closed IN (0, 1));

-- Récap hebdomadaire de l'état des terminaux (remplacée en 010 : publié sur le tableau de bord, plus d'e-mail).
-- Période couverte : les 7 jours précédant l'envoi. `week` (ISO, ex. 2026-W44) + index unique : au plus un récap
-- AUTOMATIQUE par semaine, même après un redémarrage ; les envois à la demande s'ajoutent sans limite.
CREATE TABLE fleet_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week TEXT NOT NULL CHECK (length(week) = 8),
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    created_at TEXT NOT NULL,
    trigger TEXT NOT NULL CHECK (trigger IN ('schedule', 'manual')),
    status TEXT NOT NULL CHECK (status IN ('sent', 'failed', 'skipped')),
    recipients INTEGER NOT NULL DEFAULT 0,
    issues INTEGER NOT NULL DEFAULT 0,     -- alertes du parc au moment du récap
    error TEXT CHECK (error IS NULL OR length(error) <= 300)
);
CREATE UNIQUE INDEX idx_fleet_reports_week ON fleet_reports(week) WHERE trigger = 'schedule';
