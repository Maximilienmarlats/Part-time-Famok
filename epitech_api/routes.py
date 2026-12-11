from datetime import date as CalendarDate
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from common.api import Limit, Offset, PositiveId as Identifier, UtcDatetime
from epitech_api.schemas import (Activity, ActivityCreate, Card, Registration, RegistrationCreate,
                                 Room, RoomCreate, Student, StudentCreate)
from epitech_api.service import EpitechService


def epitech_service(request: Request):
    return EpitechService(request.app.state.settings)


Epitech = Annotated[EpitechService, Depends(epitech_service)]
router = APIRouter(tags=["EPITECH fictif"])


@router.get("/rooms", response_model=list[Room])
def rooms(service: Epitech, limit: Limit = 100, offset: Offset = 0):
    return service.rooms(limit, offset)


@router.post("/rooms", response_model=Room, status_code=201)
def create_room(payload: RoomCreate, service: Epitech):
    return service.create_room(payload)


@router.get("/rooms/{room_id}", response_model=Room)
def room(room_id: Identifier, service: Epitech):
    return service.get("rooms", room_id)


@router.get("/rooms/{room_id}/activities", response_model=list[Activity])
def room_activities(room_id: Identifier, service: Epitech, date: CalendarDate | None = None, at: UtcDatetime | None = None, limit: Limit = 100, offset: Offset = 0):
    return service.activities(room_id, date, at, limit, offset)


@router.get("/students", response_model=list[Student])
def students(service: Epitech, student_card_id: Card | None = None, limit: Limit = 100, offset: Offset = 0):
    return service.students(student_card_id, limit, offset)


@router.post("/students", response_model=Student, status_code=201)
def create_student(payload: StudentCreate, service: Epitech):
    return service.create_student(payload)


@router.get("/students/{student_id}", response_model=Student)
def student(student_id: Identifier, service: Epitech):
    return service.get("students", student_id)


@router.get("/students/{student_id}/registrations", response_model=list[Registration])
def student_registrations(student_id: Identifier, service: Epitech, limit: Limit = 100, offset: Offset = 0):
    return service.registrations(student_id=student_id, limit=limit, offset=offset)


@router.get("/activities", response_model=list[Activity])
def activities(service: Epitech, room_id: Identifier | None = None, date: CalendarDate | None = None, at: UtcDatetime | None = None, limit: Limit = 100, offset: Offset = 0):
    return service.activities(room_id, date, at, limit, offset)


@router.get("/activities/{activity_id}", response_model=Activity)
def activity(activity_id: Identifier, service: Epitech):
    return service.get("activities", activity_id)


@router.post("/activities", response_model=Activity, status_code=201)
def create_activity(payload: ActivityCreate, service: Epitech):
    return service.create_activity(payload)


@router.get("/registrations", response_model=list[Registration])
def registrations(service: Epitech, student_id: Identifier | None = None, student_card_id: Card | None = None, activity_id: Identifier | None = None, limit: Limit = 100, offset: Offset = 0):
    return service.registrations(student_id, student_card_id, activity_id, limit, offset)


@router.post("/registrations", response_model=Registration, status_code=201)
def create_registration(payload: RegistrationCreate, service: Epitech):
    return service.create_registration(payload)
