from datetime import datetime, timedelta, timezone

from common.errors import DomainError, require
from famoco_api.epitech_client import EpitechClient
from famoco_api.repository import FamocoRepository


ONLINE_WINDOW = timedelta(minutes=2)


class FamocoService:
    def __init__(self, settings, epitech: EpitechClient):
        self.repository = FamocoRepository(settings.db_path)
        self.epitech = epitech
        self._rooms: dict[int, dict | None] = {}  # cache limité à une requête HTTP

    def room(self, room_id):
        if room_id not in self._rooms:
            self._rooms[room_id] = self.epitech.get_room(room_id)
        return self._rooms[room_id]

    def require_room(self, room_id):
        room = self.room(room_id)
        if room is None:
            raise DomainError(404, "Salle introuvable côté EPITECH")
        return room

    def enrich(self, row):
        room = self.room(row["room_id"])
        if room is None:
            raise DomainError(409, "Famoco associé à une salle absente côté EPITECH")
        # L'empreinte du jeton ne quitte jamais le service, même si un schéma de réponse change.
        public = {k: v for k, v in row.items() if k != "device_token_hash"}
        seen = row.get("last_seen_at")
        online = bool(seen) and datetime.now(timezone.utc) - datetime.fromisoformat(seen.replace("Z", "+00:00")) < ONLINE_WINDOW
        return {**public, "salle": room, "online": online}

    def list(self, room_id=None, limit=None, offset=0):
        if room_id is not None:
            self.require_room(room_id)
        return [self.enrich(row) for row in self.repository.list(room_id, limit, offset)]

    def get(self, identifier):
        return self.enrich(require(self.repository.get("famocos", identifier), "Famoco"))

    def create(self, payload):
        self.require_room(payload.room_id)
        return self.enrich(self.repository.insert("famocos", payload.model_dump()))

    def replace(self, identifier, payload):
        require(self.repository.get("famocos", identifier), "Famoco")
        self.require_room(payload.room_id)
        if not self.repository.replace(identifier, payload.model_dump()):
            raise DomainError(404, "Famoco introuvable")
        return self.get(identifier)

    def delete(self, identifier):
        if not self.repository.delete(identifier):
            raise DomainError(404, "Famoco introuvable")
