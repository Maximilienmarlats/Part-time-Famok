import pytest
from fastapi.testclient import TestClient

from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer


def test_list_and_room_comes_from_epitech(famoco):
    assert len(famoco.get("/famocos").json()) == 4
    assert famoco.get("/famocos/1").json()["salle"] == {"id": 1, "nom": "A101"}
    assert len(famoco.get("/famocos", params={"room_id": 1}).json()) == 2
    assert famoco.get("/famocos", params={"room_id": 999}).status_code == 404


def test_room_created_in_epitech_is_usable_by_famoco(famoco, epitech):
    room = epitech.post("/rooms", json={"nom": "Z900"}).json()
    created = famoco.post("/famocos", json={"nom": "Nouveau", "room_id": room["id"]})
    assert created.status_code == 201
    assert created.json()["salle"]["nom"] == "Z900"


def test_famoco_crud(famoco):
    response = famoco.post("/famocos", json={"nom": " Nouveau ", "room_id": 1})
    assert response.status_code == 201
    identifier = response.json()["id"]
    assert response.json()["nom"] == "Nouveau"
    updated = famoco.put(f"/famocos/{identifier}", json={"nom": "Déplacé", "room_id": 2})
    assert updated.status_code == 200
    assert updated.json()["salle"]["nom"] == "A102"
    assert famoco.put(f"/famocos/{identifier}", json={"nom": "X", "room_id": 999}).status_code == 404
    assert famoco.put("/famocos/999", json={"nom": "X", "room_id": 1}).status_code == 404
    assert famoco.delete(f"/famocos/{identifier}").status_code == 204
    assert famoco.get(f"/famocos/{identifier}").status_code == 404
    assert famoco.delete(f"/famocos/{identifier}").status_code == 404


@pytest.mark.parametrize("body", [{"nom": "", "room_id": 1}, {"nom": "   ", "room_id": 1}, {"nom": "Test", "room_id": 0}, {"nom": "Test", "room_id": 1, "extra": True}])
def test_invalid_famoco(famoco, body):
    assert famoco.post("/famocos", json=body).status_code == 422


def test_validation_and_pagination(famoco):
    assert famoco.post("/famocos", json={"nom": "Test", "room_id": 999}).status_code == 404
    assert famoco.get("/famocos?limit=501").status_code == 422
    assert famoco.get("/famocos?offset=-1").status_code == 422
    assert famoco.get("/famocos?limit=1&offset=1").json()[0]["id"] == 2


def test_epitech_unreachable(famoco_settings):
    client = HttpEpitechClient("http://127.0.0.1:9", timeout=0.5)
    with TestClient(create_app(famoco_settings, client), headers=bearer(ADMIN_KEY)) as famoco:
        assert famoco.get("/health").status_code == 503
        assert famoco.get("/famocos/1").status_code == 503
        assert famoco.post("/famocos", json={"nom": "X", "room_id": 1}).status_code == 503
        assert famoco.delete("/famocos/1").status_code == 204  # n'a pas besoin d'EPITECH


class FakeEpitech:
    """Exemple d'implémentation alternative : c'est ce contrat que la vraie API devra remplir."""
    def get_room(self, room_id):
        return {"id": room_id, "nom": f"Salle réelle {room_id}"} if room_id == 1 else None

    def check(self):
        pass

    def close(self):
        pass


def test_any_client_respecting_the_contract_works(famoco_settings):
    with TestClient(create_app(famoco_settings, FakeEpitech()), headers=bearer(ADMIN_KEY)) as famoco:
        assert famoco.get("/famocos/1").json()["salle"]["nom"] == "Salle réelle 1"
        assert famoco.get("/famocos/4").status_code == 409  # salle 3 inconnue de ce faux EPITECH


def test_health_openapi_and_admin_config(famoco):
    assert famoco.get("/health").json() == {"status": "ok", "service": "famoco", "epitech": "ok"}
    paths = famoco.get("/openapi.json").json()["paths"]
    assert "/famocos" in paths and "/rooms" not in paths
    assert famoco.get("/admin/config.json").json() == {"epitechUrl": "http://localhost:8001", "qrStart": False}
