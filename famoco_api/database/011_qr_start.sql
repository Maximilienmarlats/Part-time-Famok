-- v6 : démarrage de l'appel par QR-code (QR_START_REQUIRED).
-- Une invitation par activité : le QR-code envoyé par e-mail au responsable. L'appel ne s'ouvre sur le terminal
-- qu'une fois l'invitation confirmée (le responsable a scanné le QR-code puis appuyé sur « Démarrer l'appel »).
-- Ni le jeton ni l'adresse e-mail ne sont stockés : l'empreinte SHA-256 du jeton (chaque envoi en génère un
-- nouveau, l'ancien cesse de fonctionner) et une version masquée de l'adresse (c…@pedago.example).
CREATE TABLE start_invitations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id INTEGER NOT NULL UNIQUE CHECK (activity_id > 0),
    room_id INTEGER NOT NULL CHECK (room_id > 0),
    room_nom TEXT,                       -- copié à l'envoi : la page du téléphone ne dépend pas d'EPITECH
    activity_nom TEXT NOT NULL,
    activity_starts_at TEXT NOT NULL,
    activity_ends_at TEXT NOT NULL,
    token_hash TEXT UNIQUE CHECK (token_hash IS NULL OR (length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*')),
    recipient_hint TEXT CHECK (recipient_hint IS NULL OR length(recipient_hint) <= 120),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed', 'skipped', 'confirmed')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    created_at TEXT NOT NULL,
    sent_at TEXT,
    confirmed_at TEXT,
    confirmed_ip TEXT CHECK (confirmed_ip IS NULL OR length(confirmed_ip) <= 64),
    error TEXT CHECK (error IS NULL OR length(error) <= 300),
    CHECK ((status = 'confirmed') = (confirmed_at IS NOT NULL))
);
CREATE INDEX idx_start_invitations_status ON start_invitations(status, id);

-- Une confirmation est définitive (ni annulée, ni réutilisée, ni effacée) : c'est elle qui autorise l'appel.
CREATE TRIGGER start_invitations_confirmed_final BEFORE UPDATE ON start_invitations
WHEN OLD.status = 'confirmed'
BEGIN SELECT RAISE(ABORT, 'QR-code déjà utilisé : invitation figée'); END;
CREATE TRIGGER start_invitations_no_delete BEFORE DELETE ON start_invitations
BEGIN SELECT RAISE(ABORT, 'invitations : ajout seul'); END;

-- Heure à laquelle le responsable a lancé l'appel (copiée de l'invitation à l'ouverture). Un responsable arrivé
-- après l'heure prévue décale le calcul du retard : on ne compte pas en retard les étudiants qui l'attendaient.
ALTER TABLE attendance_sessions ADD COLUMN qr_confirmed_at TEXT;
