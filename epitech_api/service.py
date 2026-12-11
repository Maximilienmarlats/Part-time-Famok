from datetime import datetime, time, timedelta, timezone

from common.errors import DomainError, require
from epitech_api.repository import EpitechRepository
from epitech_api.schemas import utc_text


class EpitechService:
    def __init__(self, settings):
        self.repository = EpitechRepository(settings.db_path)

    LABELS = {"rooms": "Salle", "students": "Étudiant", "activities": "Activité", "registrations": "Inscription"}

    def get(self, table, identifier):
        return require(self.repository.get(table, identifier), self.LABELS[table])

    def rooms(self, limit, offset):
        return self.repository.rooms(limit, offset)

    def create_room(self, payload):
        return self.repository.insert("rooms", payload.model_dump())

    def create_student(self, payload):
        return self.repository.insert("students", payload.model_dump())

    def students(self, card, limit, offset):
        return self.repository.students(card, limit, offset)

    def create_activity(self, payload):
        self.get("rooms", payload.room_id)
        data = payload.model_dump()
        data.update(starts_at=utc_text(payload.starts_at), ends_at=utc_text(payload.ends_at))
        return self.repository.insert("activities", data)

    def activities(self, room_id=None, day=None, at=None, limit=100, offset=0):
        if day is not None and at is not None:
            raise DomainError(422, "Choisir date ou at, pas les deux")
        if room_id is not None:
            self.get("rooms", room_id)
        lower = upper = None
        if day is not None:
            if day.year == 9999 and day.month == 12 and day.day == 31:
                raise DomainError(422, "Date maximale non prise en charge")
            start = datetime.combine(day, time.min, tzinfo=timezone.utc)
            lower, upper = utc_text(start), utc_text(start + timedelta(days=1))
        return self.repository.activities(room_id, lower, upper, utc_text(at) if at else None, limit, offset)

    @staticmethod
    def registration_view(row):
        """Ligne jointe (repository.REGISTRATIONS_SQL) -> inscription avec étudiant, activité et salle imbriqués."""
        return {"id": row["id"], "student_id": row["student_id"], "activity_id": row["activity_id"],
                "student": {"id": row["student_id"], "nom": row["student_nom"], "student_card_id": row["student_card_id"],
                            "email": row["student_email"]},
                "activity": {"id": row["activity_id"], "nom": row["activity_nom"], "room_id": row["room_id"],
                             "starts_at": row["starts_at"], "ends_at": row["ends_at"],
                             "responsable_email": row["responsable_email"]},
                "salle": {"id": row["room_id"], "nom": row["room_nom"]}}

    def registrations(self, student_id=None, card=None, activity_id=None, limit=100, offset=0):
        if student_id is not None:
            self.get("students", student_id)
        if activity_id is not None:
            self.get("activities", activity_id)
        rows = self.repository.registrations(student_id, card, activity_id, limit, offset)
        return [self.registration_view(row) for row in rows]

    def create_registration(self, payload):
        self.get("students", payload.student_id)
        self.get("activities", payload.activity_id)
        created = self.repository.insert("registrations", payload.model_dump())
        return self.registration_view(self.repository.registration(created["id"]))
