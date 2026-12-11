-- Journal d'audit en AJOUT SEUL, chaîné : chaque événement porte l'empreinte du précédent
-- (HMAC-SHA256 avec AUDIT_KEY si elle est définie). Modifier, supprimer ou insérer un événement au milieu
-- casse la chaîne, ce que détecte GET /audit-events/verify. Les triggers interdisent UPDATE et DELETE.
CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    action TEXT NOT NULL CHECK (length(action) BETWEEN 1 AND 64),
    actor TEXT NOT NULL CHECK (length(actor) BETWEEN 1 AND 64),
    target TEXT CHECK (target IS NULL OR length(target) <= 64),
    ip TEXT CHECK (ip IS NULL OR length(ip) <= 64),
    request_id TEXT CHECK (request_id IS NULL OR length(request_id) <= 64),
    details TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details) AND length(details) <= 2000),
    prev_hash TEXT NOT NULL CHECK (length(prev_hash) = 64),
    hash TEXT NOT NULL UNIQUE CHECK (length(hash) = 64)
);
CREATE INDEX idx_audit_action ON audit_events(action, id);
CREATE INDEX idx_audit_at ON audit_events(at);

CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'journal d''audit : ajout seul'); END;
CREATE TRIGGER audit_events_no_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'journal d''audit : ajout seul'); END;

-- Présence des terminaux : dernière requête authentifiée (mise à jour au plus une fois par minute).
ALTER TABLE famocos ADD COLUMN last_seen_at TEXT;
ALTER TABLE famocos ADD COLUMN last_seen_ip TEXT CHECK (last_seen_ip IS NULL OR length(last_seen_ip) <= 64);
