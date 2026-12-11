"""Audit du 19/11/2026 : non-régression des défauts corrigés.

1. Un appel ne s'ouvre que dans la fenêtre de son activité (l'écran de choix permettait d'ouvrir hier ou demain).
2. Entrées hors limites (entiers > 2^63, dates extrêmes) : 422, jamais 500.
3. Alertes d'absences : une absence nouvelle déclenche l'alerte même si le total n'augmente pas.
4. Adaptateur EPITECH : dates normalisées en UTC, réponse mal formée -> 502 (jamais 500).
5. EPITECH fictif : inscriptions lues en une requête (même contenu qu'avant).

Démo : activité 1 « Atelier Python » en A101 05:00-07:00Z (Alice, Noé) ; activité 4 « Session de nuit » en B201
le 5 à 23:30Z -> le 6 à 01:00Z. Heure de La Réunion = UTC+4.
"""
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from common.errors import DomainError
from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge
from tests.test_absence_alerts import FakeMailer, alerts, build, call

BIG = 10**20  # au-delà des entiers SQLite (2^63 - 1)


@pytest.fixture
def api(famoco_settings, epitech):
    clock = {"now": datetime(2026, 10, 5, 4, 30, tzinfo=timezone.utc)}  # 08:30 à La Réunion, atelier à 09:00
    with TestClient(create_app(famoco_settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as client:
        client.clock = clock
        client.device = {i: device_headers(client, i) for i in (1, 2, 4)}
        yield client


def start(api, activity_id, famoco_id=1):
    return api.post("/attendance-sessions", json={"famoco_id": famoco_id, "activity_id": activity_id},
                    headers=api.device[famoco_id])


# ---------------------------------------------------------------- 1. fenêtre d'ouverture de l'appel

def test_call_opens_only_inside_activity_window(api):
    early = start(api, 1)  # 08:30 : l'appel de l'atelier de 09:00 s'ouvre à 08:45
    assert early.status_code == 409 and early.json()["detail"].startswith("Trop tôt")
    assert "s'ouvre à 08:45" in early.json()["detail"]  # même jour : l'heure suffit
    night = start(api, 4, famoco_id=4)  # activité du lendemain (heure locale) : la date est précisée
    assert night.status_code == 409 and "s'ouvre le 06/10 à 03:15" in night.json()["detail"]
    assert api.get("/attendance-sessions").json() == []  # rien n'a été créé

    api.clock["now"] = datetime(2026, 10, 5, 4, 46, tzinfo=timezone.utc)  # 15 min avant : fenêtre ouverte
    opened = start(api, 1)
    assert opened.status_code == 201

    api.clock["now"] = datetime(2026, 10, 5, 7, 10, tzinfo=timezone.utc)  # activité finie, appel encore ouvert
    assert start(api, 1, famoco_id=2).status_code == 200  # le rejoindre (pour le terminer) reste possible


def test_finished_activity_cannot_be_opened(api):
    api.clock["now"] = datetime(2026, 10, 5, 7, 30, tzinfo=timezone.utc)  # atelier terminé à 07:00Z, jamais appelé
    response = start(api, 1)
    assert response.status_code == 409 and "terminée" in response.json()["detail"]
    assert api.get("/attendance-sessions").json() == []
    # La connexion automatique ouvre l'activité EN COURS (« Projet Web », 07:00-08:00Z), jamais l'atelier fini.
    auto = api.post("/famocos/1/auto-connect", headers=api.device[1])
    assert auto.status_code == 201 and auto.json()["session"]["activity"]["id"] == 2
    assert [s["activity"]["id"] for s in api.get("/attendance-sessions").json()] == [2]


# ---------------------------------------------------------------- 2. entrées hors limites : 422, jamais 500

@pytest.mark.parametrize("path", [f"/famocos/{BIG}", f"/famocos?offset={BIG}", f"/attendance-sessions/{BIG}",
                                  f"/attendance-sessions?offset={BIG}", f"/audit-events?offset={BIG}",
                                  f"/absence-alerts?student_id={BIG}", f"/fleet/reports/{BIG}",
                                  f"/activity-options/{BIG}", f"/start-invitations?offset={BIG}",
                                  "/stats/overview?from=0001-01-01T00:00:00%2B05:00&to=0001-06-01T00:00:00%2B05:00",
                                  "/stats/overview?from=9999-12-01T00:00:00-05:00&to=9999-12-31T23:00:00-05:00",
                                  "/audit-events?since=0001-01-01T00:00:00%2B05:00",
                                  "/famocos/1/activities?from=9999-12-30T00:00:00Z&to=9999-12-31T23:00:00Z"])
def test_famoco_out_of_range_inputs_are_rejected(api, path):
    assert api.get(path).status_code == 422


def test_famoco_out_of_range_bodies_are_rejected(api):
    assert api.post("/famocos", json={"nom": "x", "room_id": BIG}).status_code == 422
    assert api.post(f"/famocos/{BIG}/device-token").status_code == 422


@pytest.mark.parametrize("read_at", ["1970-01-01T00:00:00Z",          # horloge remise à zéro (batterie vidée)
                                     "0001-01-01T00:00:00+05:00",     # débordait en UTC : erreur 500 avant l'audit
                                     "9999-12-31T23:59:59-05:00"])
def test_offline_scan_with_a_broken_clock_is_never_lost(api, read_at):
    """L'app JETTE un scan hors ligne refusé (4xx) : l'heure d'un terminal n'est donc jamais refusée, elle est
    ramenée entre l'ouverture de l'appel et maintenant (comportement d'origine, sans l'erreur 500)."""
    api.clock["now"] = datetime(2026, 10, 5, 5, 0, tzinfo=timezone.utc)
    session = start(api, 1).json()
    api.clock["now"] = datetime(2026, 10, 5, 5, 20, tzinfo=timezone.utc)
    response = api.post(f"/attendance-sessions/{session['id']}/scan", headers=api.device[1],
                        json={"card_id": "DEMO-CARD-001", "scanned_at": read_at})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "accepted" and result["offline"] is True
    expected = session["started_at"] if read_at < "2000" else "2026-10-05T05:20:00Z"
    assert datetime.fromisoformat(result["scanned_at"]) == datetime.fromisoformat(expected)


@pytest.mark.parametrize("path", [f"/rooms/{BIG}", f"/rooms?offset={BIG}", f"/students?offset={BIG}",
                                  f"/registrations?student_id={BIG}", "/activities?at=9999-12-31T23:59:59-05:00",
                                  "/activities?at=0001-01-01T00:00:00%2B05:00",
                                  "/rooms/1/activities?at=9999-12-31T23:59:59-05:00"])
def test_epitech_out_of_range_inputs_are_rejected(epitech, path):
    assert epitech.get(path).status_code == 422


def test_epitech_out_of_range_bodies_are_rejected(epitech):
    assert epitech.post("/registrations", json={"student_id": BIG, "activity_id": 1}).status_code == 422
    ancient = {"nom": "x", "room_id": 1, "starts_at": "0001-01-01T00:00:00+05:00", "ends_at": "0001-01-01T03:00:00+05:00"}
    assert epitech.post("/activities", json=ancient).status_code == 422


# ---------------------------------------------------------------- 3. alertes : absence nouvelle, même total

def test_new_absence_alerts_even_when_an_old_one_leaves_the_window(famoco_settings, epitech):
    mailer = FakeMailer()
    api = build(famoco_settings, epitech, mailer)
    try:
        for day in (0, 10, 20):
            call(api, day)
        assert len(mailer.sent) == 1 and alerts(api)[0]["absences"] == 3
        # Jour 31 : l'absence du jour 0 sort de la fenêtre de 30 jours, celle du jour 31 arrive. Toujours 3 absences,
        # mais une est nouvelle depuis l'alerte du jour 20 (et le délai de 7 jours est écoulé) : nouvel e-mail.
        call(api, 31)
        assert len(mailer.sent) == 2 and "3 absences non justifiées" in mailer.sent[1]["body"]
        assert "TP J31" in mailer.sent[1]["body"] and "TP J0 " not in mailer.sent[1]["body"]
    finally:
        api.__exit__(None, None, None)


# ---------------------------------------------------------------- 4. adaptateur EPITECH

def fake_epitech(handler):
    return HttpEpitechClient("", http=httpx.Client(base_url="http://epitech.test", transport=httpx.MockTransport(handler)))


def test_epitech_dates_are_normalized_to_utc():
    activity = {"id": 7, "nom": "Cours", "room_id": 1, "starts_at": "2026-10-05T09:00:00+04:00",
                "ends_at": "2026-10-05T11:00:00+04:00"}
    client = fake_epitech(lambda request: httpx.Response(200, json=activity))
    assert client.get_activity(7) == {"id": 7, "nom": "Cours", "room_id": 1, "starts_at": "2026-10-05T05:00:00.000000Z",
                                      "ends_at": "2026-10-05T07:00:00.000000Z", "responsable_email": None}


@pytest.mark.parametrize("body", [b"<html>maintenance</html>", b'{"id": 7}'])
def test_malformed_epitech_answers_are_502(body):
    client = fake_epitech(lambda request: httpx.Response(200, content=body, headers={"content-type": "application/json"}))
    for read in (client.get_activity, client.get_room, client.get_student):
        with pytest.raises(DomainError) as error:
            read(7)
        assert error.value.status == 502


def test_epitech_dates_without_timezone_are_502():
    naive = {"id": 7, "nom": "x", "room_id": 1, "starts_at": "2026-10-05T09:00:00", "ends_at": "2026-10-05T11:00:00"}
    client = fake_epitech(lambda request: httpx.Response(200, json=[naive] if "/rooms/" in request.url.path else naive))
    for read in (lambda: client.get_activity(7), lambda: client.room_activities_between(
            1, datetime(2026, 10, 5, tzinfo=timezone.utc), datetime(2026, 10, 6, tzinfo=timezone.utc))):
        with pytest.raises(DomainError) as error:
            read()
        assert error.value.status == 502


# ---------------------------------------------------------------- 5. inscriptions EPITECH en une requête

def test_registration_rows_are_complete(epitech):
    rows = epitech.get("/registrations", params={"activity_id": 3}).json()
    assert [r["student"]["nom"] for r in rows] == ["Lina Démo", "Sam Test"]
    first = rows[0]
    assert first["student"] == {"id": 3, "nom": "Lina Démo", "student_card_id": "DEMO-CARD-003",
                                "email": "lina.demo@etudiants.example"}
    assert first["activity"]["responsable_email"] == "yanis.encadrant@pedago.example"
    assert first["salle"] == {"id": 2, "nom": "A102"} and first["activity"]["room_id"] == 2
    created = epitech.post("/registrations", json={"student_id": 4, "activity_id": 1})
    assert created.status_code == 201 and created.json()["student"]["email"] is None
    assert created.json()["salle"] == {"id": 1, "nom": "A101"}
