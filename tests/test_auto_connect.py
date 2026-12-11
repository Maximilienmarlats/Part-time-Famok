"""Connexion automatique d'un terminal à l'activité de sa salle (POST /famocos/{id}/auto-connect).

Démo : Famoco 1 et 2 en A101. Activité 1 « Atelier Python » en A101 05:00-07:00Z (Alice, Noé),
activité 2 « Projet Web » en A101 07:00-08:00Z (Alice). Famoco 3 en A102 (activité 3, le 6 octobre).
"""
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge


def at(hour, minute=0, day=5):
    return datetime(2026, 10, day, hour, minute, tzinfo=timezone.utc)


@pytest.fixture
def api(famoco_settings, epitech):
    clock = {"now": at(4, 50)}
    with TestClient(create_app(famoco_settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as client:
        client.clock = clock
        client.device = {i: device_headers(client, i) for i in (1, 2, 3)}
        yield client


def auto(api, famoco_id=1):
    response = api.post(f"/famocos/{famoco_id}/auto-connect", headers=api.device[famoco_id])
    assert response.status_code in (200, 201), response.text
    return response


def test_nothing_before_the_15_minute_window(api):
    api.clock["now"] = at(4, 44)  # 16 min avant l'atelier
    body = auto(api).json()
    assert body["status"] == "none" and body["session"] is None
    assert body["next_activity"]["nom"] == "Atelier Python fictif"
    assert body["connect_at"] == "2026-10-05T04:45:00Z"
    assert api.get("/attendance-sessions").json() == []  # rien n'a été créé


def test_connects_15_minutes_before_the_activity(api):
    api.clock["now"] = at(4, 45)  # exactement 15 min avant
    response = auto(api)
    body = response.json()
    assert response.status_code == 201
    assert body["status"] == "started" and body["message"] == "Connecté automatiquement à « Atelier Python fictif »"
    assert body["session"]["activity"]["id"] == 1 and body["session"]["counts"]["pending"] == 2
    event = api.get("/audit-events", params={"action": "session.started"}).json()[0]
    assert event["actor"] == "famoco:1" and event["details"]["auto"] is True


def test_does_not_switch_while_already_in_an_activity(api):
    api.clock["now"] = at(5, 30)
    first = auto(api).json()
    api.clock["now"] = at(6, 50)  # Projet Web commence dans 10 min, mais l'atelier n'est pas fini
    again = auto(api).json()
    assert again["status"] == "already_in_session" and again["session"]["id"] == first["session"]["id"]
    assert len(api.get("/attendance-sessions").json()) == 1


def test_moves_on_once_the_activity_is_over(api):
    api.clock["now"] = at(5, 30)
    first = auto(api).json()["session"]["id"]
    api.post(f"/attendance-sessions/{first}/close", headers=api.device[1])
    api.clock["now"] = at(6, 50)
    body = auto(api).json()
    assert body["status"] == "started" and body["session"]["activity"]["id"] == 2


def test_an_unclosed_session_of_a_finished_activity_does_not_block(api):
    api.clock["now"] = at(5, 30)
    auto(api)  # appel de l'atelier jamais terminé
    api.clock["now"] = at(7, 5)  # atelier fini, Projet Web en cours
    body = auto(api).json()
    assert body["status"] == "started" and body["session"]["activity"]["id"] == 2


def test_second_terminal_of_the_room_joins_the_same_call(api):
    api.clock["now"] = at(4, 55)
    started = auto(api, 1).json()
    joined = auto(api, 2)
    assert joined.status_code == 200
    assert joined.json()["status"] == "joined" and joined.json()["session"]["id"] == started["session"]["id"]


def test_a_finished_call_is_never_reopened(api):
    api.clock["now"] = at(5, 0)
    sid = auto(api).json()["session"]["id"]
    api.post(f"/attendance-sessions/{sid}/close", headers=api.device[1])
    api.clock["now"] = at(5, 30)  # atelier toujours en cours, mais son appel est terminé
    body = auto(api).json()
    assert body["status"] == "none" and body["next_activity"]["nom"] == "Projet Web fictif"
    assert api.get(f"/attendance-sessions/{sid}").json()["status"] == "closed"


def test_activity_in_progress_is_joined_after_a_reboot(api):
    api.clock["now"] = at(6, 30)  # terminal redémarré en plein atelier
    assert auto(api).json()["status"] == "started"


def test_only_its_own_room_and_only_itself(api):
    api.clock["now"] = at(4, 55)
    assert auto(api, 3).json()["status"] == "none"  # A102 : rien ce jour-là à cette heure
    assert api.post("/famocos/2/auto-connect", headers=api.device[1]).status_code == 403
    assert api.post("/famocos/1/auto-connect").status_code == 403                     # admin : pas un terminal
    assert api.post("/famocos/1/auto-connect", headers={"Authorization": ""}).status_code == 401


def test_window_follows_scan_early_minutes(famoco_settings, epitech):
    settings = replace(famoco_settings, scan_early_minutes=5)
    with TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: at(4, 50)),
                    headers=bearer(ADMIN_KEY)) as client:
        device = device_headers(client, 1)
        body = client.post("/famocos/1/auto-connect", headers=device).json()
        assert body["status"] == "none" and body["connect_at"] == "2026-10-05T04:55:00Z"
