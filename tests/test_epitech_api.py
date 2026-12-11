import pytest


@pytest.mark.parametrize("path,count", [("/students", 4), ("/rooms", 3), ("/activities", 4), ("/registrations", 6)])
def test_lists(epitech, path, count):
    response = epitech.get(path)
    assert response.status_code == 200
    assert len(response.json()) == count


def test_room_knows_nothing_about_famoco(epitech):
    assert epitech.get("/rooms/1").json() == {"id": 1, "nom": "A101"}
    assert len(epitech.get("/rooms/1/activities").json()) == 2
    assert "/famocos" not in epitech.get("/openapi.json").json()["paths"]


def test_lookup_by_student_and_card(epitech):
    by_id = epitech.get("/students/1/registrations").json()
    by_card = epitech.get("/registrations", params={"student_card_id": "DEMO-CARD-001"}).json()
    assert by_id == by_card
    assert len(by_id) == 2
    assert by_id[0]["student"]["nom"] == "Alice Exemple"
    assert by_id[0]["salle"]["nom"] == "A101"
    assert epitech.get("/students", params={"student_card_id": "DEMO-CARD-001"}).json()[0]["id"] == 1
    assert epitech.get("/registrations?student_card_id=unknown").json() == []


def test_time_boundaries_and_timezone(epitech):
    def ids(**params):
        response = epitech.get("/activities", params=params)
        assert response.status_code == 200
        return [item["id"] for item in response.json()]
    assert ids(at="2026-10-05T09:00:00+04:00") == [1]
    assert ids(at="2026-10-05T05:00:00Z") == [1]
    assert ids(at="2026-10-05T07:00:00Z") == [2]
    assert ids(at="2026-10-05T08:00:00Z") == []
    assert ids(date="2026-10-06") == [4, 3]
    assert ids(date="2026-10-05", room_id=1) == [1, 2]
    assert epitech.get("/activities", params={"at": "2026-10-05T09:00:00"}).status_code == 422
    assert epitech.get("/activities?date=2026-10-05&at=2026-10-05T05:00:00Z").status_code == 422
    assert epitech.get("/activities?date=9999-12-31").status_code == 422


def test_create_school_chain_and_duplicates(epitech):
    room = epitech.post("/rooms", json={"nom": "C301"})
    assert room.status_code == 201
    student = epitech.post("/students", json={"nom": "Élève Fictif", "student_card_id": "000099"})
    assert student.status_code == 201
    assert student.json()["student_card_id"] == "000099"
    activity = epitech.post("/activities", json={"nom": "Test", "room_id": room.json()["id"], "starts_at": "2026-10-08T10:00:00+04:00", "ends_at": "2026-10-08T11:00:00+04:00"})
    assert activity.status_code == 201
    body = {"student_id": student.json()["id"], "activity_id": activity.json()["id"]}
    assert epitech.post("/registrations", json=body).status_code == 201
    assert epitech.post("/registrations", json=body).status_code == 409
    assert epitech.post("/rooms", json={"nom": "C301"}).status_code == 409
    assert epitech.post("/students", json={"nom": "Autre", "student_card_id": "000099"}).status_code == 409
    assert epitech.get(f"/students/{student.json()['id']}").status_code == 200
    assert epitech.get(f"/activities/{activity.json()['id']}").status_code == 200


@pytest.mark.parametrize("path", ["/students/999", "/rooms/999", "/rooms/999/activities", "/students/999/registrations", "/activities/999"])
def test_not_found(epitech, path):
    assert epitech.get(path).status_code == 404


def test_missing_relations_and_validation(epitech):
    assert epitech.post("/registrations", json={"student_id": 999, "activity_id": 1}).status_code == 404
    assert epitech.post("/registrations", json={"student_id": 1, "activity_id": 999}).status_code == 404
    body = {"nom": "Test", "room_id": 1, "starts_at": "2026-10-05T10:00:00Z", "ends_at": "2026-10-05T09:00:00Z"}
    assert epitech.post("/activities", json=body).status_code == 422
    assert epitech.get("/students", params={"student_card_id": "' OR 1=1 --"}).json() == []


def test_cors_only_when_configured(epitech_settings, tmp_path):
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from epitech_api.main import create_app
    origin = {"Origin": "http://localhost:8000"}
    with TestClient(create_app(epitech_settings)) as closed:
        assert "access-control-allow-origin" not in closed.get("/rooms", headers=origin).headers
    with TestClient(create_app(replace(epitech_settings, cors_origins=("http://localhost:8000",)))) as open_:
        assert open_.get("/rooms", headers=origin).headers["access-control-allow-origin"] == "http://localhost:8000"


def test_health_and_openapi(epitech):
    assert epitech.get("/health").json()["status"] == "ok"
    assert epitech.get("/docs").status_code == 200
