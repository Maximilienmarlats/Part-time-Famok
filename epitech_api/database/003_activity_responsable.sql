-- E-mail du responsable de l'activité (facultatif). Lu par Famoco pour lui envoyer le QR-code de démarrage
-- de l'appel (QR_START_REQUIRED). Domaine .example (réservé, RFC 2606) : aucune adresse réelle dans la démo.
ALTER TABLE activities ADD COLUMN responsable_email TEXT
    CHECK (responsable_email IS NULL OR (length(responsable_email) <= 254 AND responsable_email LIKE '%_@_%._%'));
-- Bases de démo déjà créées : seules les activités de démo (id ET nom) reçoivent une adresse.
UPDATE activities SET responsable_email = 'camille.pedago@pedago.example'
    WHERE responsable_email IS NULL AND ((id = 1 AND nom = 'Atelier Python fictif') OR (id = 2 AND nom = 'Projet Web fictif'));
UPDATE activities SET responsable_email = 'yanis.encadrant@pedago.example'
    WHERE responsable_email IS NULL AND id = 3 AND nom = 'Réseau fictif';
-- « Session de nuit fictive » (id 4) reste sans responsable : montre le repli sur PEDAGO_EMAIL.
