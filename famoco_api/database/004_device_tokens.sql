-- Un jeton secret par terminal. Seule son empreinte SHA-256 est stockée : une fuite de la base
-- ne donne aucun jeton utilisable. NULL = aucun jeton (terminal refusé tant qu'un admin n'en émet pas).
ALTER TABLE famocos ADD COLUMN device_token_hash TEXT
    CHECK (device_token_hash IS NULL OR (length(device_token_hash) = 64 AND device_token_hash NOT GLOB '*[^0-9a-f]*'));
ALTER TABLE famocos ADD COLUMN device_token_issued_at TEXT
    CHECK ((device_token_hash IS NULL) = (device_token_issued_at IS NULL));
CREATE UNIQUE INDEX idx_famocos_device_token ON famocos(device_token_hash) WHERE device_token_hash IS NOT NULL;
