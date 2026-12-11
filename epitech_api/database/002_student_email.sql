-- Adresse e-mail de l'étudiant (facultative). Lue par Famoco pour les alertes d'absences.
-- Domaine .example (réservé, RFC 2606) : aucune adresse réelle dans les données de démo.
ALTER TABLE students ADD COLUMN email TEXT CHECK (email IS NULL OR (length(email) <= 254 AND email LIKE '%_@_%._%'));
UPDATE students SET email = 'alice.exemple@etudiants.example' WHERE student_card_id = 'DEMO-CARD-001' AND email IS NULL;
UPDATE students SET email = 'noe.fictif@etudiants.example' WHERE student_card_id = 'DEMO-CARD-002' AND email IS NULL;
UPDATE students SET email = 'lina.demo@etudiants.example' WHERE student_card_id = 'DEMO-CARD-003' AND email IS NULL;
-- Sam Test (DEMO-CARD-004) reste sans adresse : montre le cas « aucune adresse e-mail ».
