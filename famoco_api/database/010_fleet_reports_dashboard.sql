-- Le récap hebdomadaire du parc n'est plus envoyé par e-mail : il est publié sur le tableau de bord de l'admin.
-- La table de la 009 ne contenait que des résultats d'envoi (aucun contenu) : elle est remplacée.
DROP TABLE fleet_reports;
CREATE TABLE fleet_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week TEXT NOT NULL CHECK (length(week) = 8),          -- semaine ISO locale, ex. 2026-W44
    period_start TEXT NOT NULL,                           -- les 7 jours précédant la publication
    period_end TEXT NOT NULL,
    created_at TEXT NOT NULL,
    trigger TEXT NOT NULL CHECK (trigger IN ('schedule', 'manual')),
    created_by TEXT NOT NULL CHECK (length(created_by) BETWEEN 1 AND 64),   -- system ou admin
    issues INTEGER NOT NULL DEFAULT 0,                    -- alertes du parc au moment du récap
    title TEXT NOT NULL CHECK (length(title) <= 200),
    body TEXT NOT NULL,                                   -- version texte (copier / imprimer)
    data TEXT NOT NULL CHECK (json_valid(data))           -- version structurée affichée par le tableau de bord
);
-- Au plus un récap AUTOMATIQUE par semaine, même après un redémarrage ; les publications à la demande s'ajoutent.
CREATE UNIQUE INDEX idx_fleet_reports_week ON fleet_reports(week) WHERE trigger = 'schedule';
