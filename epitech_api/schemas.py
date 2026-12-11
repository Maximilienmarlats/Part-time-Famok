from datetime import datetime, timezone
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, StringConstraints, model_validator

from common.api import NO_CONTROL, Input, Name, PositiveId, UtcDatetime

Card = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=NO_CONTROL)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class RoomCreate(Input):
    nom: Name


class Room(RoomCreate):
    id: PositiveId


class StudentCreate(Input):
    nom: Name
    student_card_id: Card
    email: Email | None = None


class Student(StudentCreate):
    id: PositiveId


class ActivityCreate(Input):
    nom: Name
    room_id: PositiveId
    starts_at: UtcDatetime
    ends_at: UtcDatetime
    responsable_email: Email | None = None  # destinataire du QR-code de démarrage de l'appel (Famoco)

    @model_validator(mode="after")
    def chronological(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at doit être strictement après starts_at")
        return self


class Activity(ActivityCreate):
    id: PositiveId
    # Lecture : pas de borne (une donnée déjà en base ne doit jamais rendre la liste illisible).
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class RegistrationCreate(Input):
    student_id: PositiveId
    activity_id: PositiveId


class Registration(BaseModel):
    id: PositiveId
    student_id: PositiveId
    activity_id: PositiveId
    student: Student
    activity: Activity
    salle: Room
