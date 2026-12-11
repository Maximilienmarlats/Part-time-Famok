"""Partie 3 : appel par session, testé à travers l'API HTTP réelle des deux services.

Démo : Famoco 1 et 2 en A101 (salle 1), Famoco 3 en A102, Famoco 4 en B201.
Activité 1 « Atelier Python » en A101, 05:00-07:00Z, inscrits : Alice (DEMO-CARD-001), Noé (DEMO-CARD-002).
Activité 2 « Projet Web » en A101, 07:00-08:00Z, inscrite : Alice. Lina (DEMO-CARD-003) n'est inscrite à rien en A101.
"""
import sqlite3
import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from common.database import connect
from famoco_api.attendance import AttendanceService
from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import create_app, initialize
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

DURING_PYTHON = datetime(2026, 10, 5, 5, 30, tzinfo=timezone.utc)


@pytest.fixture
def api(famoco_settings, epitech):
    """Client admin (par défaut) + jetons des terminaux 1 à 4 dans api.device[id]."""
    clock = {"now": DURING_PYTHON}
    with TestClient(create_app(famoco_settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as client:
        client.clock = clock
        client.device = {i: device_headers(client, i) for i in (1, 2, 3, 4)}
        yield client


def start(api, activity_id=1, famoco_id=1):
    return api.post("/attendance-sessions", json={"famoco_id": famoco_id, "activity_id": activity_id},
                    headers=api.device.get(famoco_id, api.device[1]))


def scan(api, session_id, card, famoco_id=1):
    response = api.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": card}, headers=api.device[famoco_id])
    assert response.status_code == 200, response.text
    return response.json()


def close(api, session_id, famoco_id=1):
    return api.post(f"/attendance-sessions/{session_id}/close", headers=api.device[famoco_id])


def statuses(api, session_id):
    return {r["nom"]: r["status"] for r in api.get(f"/attendance-sessions/{session_id}").json()["records"]}


# ---------------------------------------------------------------- activités proposées au terminal

def test_famoco_activities_suggests_current_one(api):
    rows = api.get("/famocos/1/activities", params={"from": "2026-10-05T00:00:00+04:00", "to": "2026-10-06T00:00:00+04:00"}).json()
    assert [(a["nom"], a["suggested"], a["session"]) for a in rows] == [
        ("Atelier Python fictif", True, None), ("Projet Web fictif", False, None)]


def test_famoco_activities_window_and_session_state(api):
    session_id = start(api).json()["id"]
    rows = api.get("/famocos/1/activities").json()  # défaut : maintenant ± 12 h
    assert rows[0]["session"] == {"id": session_id, "status": "open"}
    assert api.get("/famocos/1/activities", params={"from": "2026-10-06T00:00:00Z", "to": "2026-10-05T00:00:00Z"}).status_code == 422
    assert api.get("/famocos/1/activities", params={"from": "2026-10-01T00:00:00Z", "to": "2026-10-20T00:00:00Z"}).status_code == 422
    assert api.get("/famocos/1/activities", params={"from": "2026-10-05T00:00:00"}).status_code == 422  # fuseau obligatoire
    assert api.get("/famocos/999/activities").status_code == 404


def test_activity_spanning_utc_midnight_is_found(api):
    # « Session de nuit » en B201 : 23:30Z le 5 -> 01:00Z le 6 ; fenêtre locale UTC+4 du 6.
    rows = api.get("/famocos/4/activities", params={"from": "2026-10-06T00:00:00+04:00", "to": "2026-10-07T00:00:00+04:00"}).json()
    assert [a["id"] for a in rows] == [4]


# ---------------------------------------------------------------- démarrage

def test_start_creates_pending_records(api):
    response = start(api)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "open" and body["activity"]["nom"] == "Atelier Python fictif"
    assert body["salle"] == {"id": 1, "nom": "A101"}
    assert body["counts"] == {"registered": 2, "present": 0, "absent": 0, "pending": 2, "late": 0, "justified": 0, "left": 0, "early_leave": 0}
    assert {r["nom"]: r["status"] for r in body["records"]} == {"Alice Exemple": "pending", "Noé Fictif": "pending"}


def test_start_is_idempotent_and_shared_by_terminals_of_the_room(api):
    first = start(api, famoco_id=1)
    second = start(api, famoco_id=2)          # autre terminal, même salle
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(api.get("/attendance-sessions").json()) == 1


def test_start_errors(api):
    assert start(api, activity_id=3, famoco_id=1).status_code == 409   # activité en A102, terminal en A101
    assert start(api, activity_id=999).status_code == 404
    assert start(api, famoco_id=999).status_code == 403  # un terminal n'agit que pour lui-même
    assert api.post("/attendance-sessions", json={"famoco_id": 1}, headers=api.device[1]).status_code == 422


# ---------------------------------------------------------------- scans

def test_valid_card_marks_present(api):
    session_id = start(api).json()["id"]
    result = scan(api, session_id, "DEMO-CARD-001")
    assert result["status"] == "accepted"
    assert result["student"] == {"id": 1, "nom": "Alice Exemple"}
    assert result["scanned_at"] is not None
    assert result["counts"] == {"registered": 2, "present": 1, "absent": 0, "pending": 1, "late": 1, "justified": 0, "left": 0, "early_leave": 0}
    assert statuses(api, session_id)["Alice Exemple"] == "present"


def test_unknown_card_is_refused_and_creates_nothing(api, epitech):
    session_id = start(api).json()["id"]
    students_before = epitech.get("/students").json()
    result = scan(api, session_id, "04A1B2C3D4")
    assert (result["status"], result["student"]) == ("unknown_card", None)
    assert result["counts"] == {"registered": 2, "present": 0, "absent": 0, "pending": 2, "late": 0, "justified": 0, "left": 0, "early_leave": 0}
    assert epitech.get("/students").json() == students_before       # règle 4 : aucun étudiant créé
    assert len(statuses(api, session_id)) == 2                         # aucune ligne d'appel ajoutée


def test_student_not_registered_is_refused(api):
    session_id = start(api).json()["id"]
    result = scan(api, session_id, "DEMO-CARD-003")
    assert result["status"] == "not_registered"
    assert result["student"]["nom"] == "Lina Démo"
    assert "Lina Démo" not in statuses(api, session_id)


def test_two_identical_scans_give_one_presence(api):
    session_id = start(api).json()["id"]
    assert scan(api, session_id, "DEMO-CARD-001")["status"] == "accepted"
    again = scan(api, session_id, "DEMO-CARD-001")
    assert again["status"] == "already_scanned"
    assert again["counts"]["present"] == 1
    with connect(api.app.state.settings.db_path) as c:
        assert c.execute("SELECT COUNT(*) FROM attendance_records WHERE session_id = ? AND student_id = 1", (session_id,)).fetchone()[0] == 1


def test_concurrent_scans_of_same_card_give_one_presence(famoco_settings, epitech):
    initialize(famoco_settings)
    client = HttpEpitechClient("", http=epitech)
    service = AttendanceService(famoco_settings, client, clock=lambda: DURING_PYTHON)
    session_id = service.start(1, 1)[0]["id"]
    results, barrier = [], threading.Barrier(8)

    def worker():
        barrier.wait()
        results.append(AttendanceService(famoco_settings, client, clock=lambda: DURING_PYTHON).scan(session_id, "DEMO-CARD-002")["status"])
    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["accepted"] + ["already_scanned"] * 7
    assert service.get(session_id)["counts"]["present"] == 1


def test_late_registration_is_accepted(api, epitech):
    session_id = start(api).json()["id"]
    assert epitech.post("/registrations", json={"student_id": 3, "activity_id": 1}).status_code == 201
    result = scan(api, session_id, "DEMO-CARD-003")
    assert result["status"] == "accepted"
    assert result["counts"]["registered"] == 3


# ---------------------------------------------------------------- clôture

def test_close_marks_non_scanned_as_absent(api):
    session_id = start(api).json()["id"]
    scan(api, session_id, "DEMO-CARD-001")
    api.clock["now"] = datetime(2026, 10, 5, 7, 0, tzinfo=timezone.utc)
    response = close(api, session_id)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "closed" and body["ended_at"] is not None
    assert body["counts"] == {"registered": 2, "present": 1, "absent": 1, "pending": 0, "late": 1, "justified": 0, "left": 0, "early_leave": 0}
    assert {r["nom"]: r["status"] for r in body["records"]} == {"Alice Exemple": "present", "Noé Fictif": "absent"}
    absent = next(r for r in body["records"] if r["nom"] == "Noé Fictif")
    assert absent["scanned_at"] is None


def test_close_includes_students_registered_after_start(api, epitech):
    session_id = start(api).json()["id"]
    epitech.post("/registrations", json={"student_id": 4, "activity_id": 1})
    body = close(api, session_id).json()
    assert statuses(api, session_id) == {"Alice Exemple": "absent", "Noé Fictif": "absent", "Sam Test": "absent"}
    assert body["counts"]["absent"] == 3


def test_scan_after_close_is_refused(api):
    session_id = start(api).json()["id"]
    close(api, session_id)
    result = scan(api, session_id, "DEMO-CARD-002")
    assert result["status"] == "session_closed" and result["scanned_at"] is None
    assert statuses(api, session_id)["Noé Fictif"] == "absent"


def test_close_twice_gives_same_result(api):
    session_id = start(api).json()["id"]
    scan(api, session_id, "DEMO-CARD-002")
    first = close(api, session_id).json()
    api.clock["now"] = datetime(2026, 10, 5, 9, 0, tzinfo=timezone.utc)
    second = close(api, session_id)
    assert second.status_code == 200
    assert second.json() == first  # même ended_at, mêmes statuts


def test_closed_activity_cannot_be_restarted(api):
    session_id = start(api).json()["id"]
    close(api, session_id)
    again = start(api)
    assert again.status_code == 409
    rows = api.get("/famocos/1/activities", params={"from": "2026-10-05T00:00:00Z", "to": "2026-10-06T00:00:00Z"}).json()
    assert rows[0]["session"]["status"] == "closed" and rows[0]["suggested"] is False


def test_close_is_atomic_when_epitech_is_down(famoco_settings, epitech):
    initialize(famoco_settings)
    service = AttendanceService(famoco_settings, HttpEpitechClient("", http=epitech), clock=lambda: DURING_PYTHON)
    session_id = service.start(1, 1)[0]["id"]
    down = AttendanceService(famoco_settings, HttpEpitechClient("http://127.0.0.1:9", timeout=0.3), clock=lambda: DURING_PYTHON)
    with pytest.raises(Exception) as error:
        down.close(session_id)
    assert getattr(error.value, "status", None) == 503
    after = service.get(session_id)
    assert after["status"] == "open" and after["counts"]["pending"] == 2  # rien n'a été modifié


def test_database_refuses_changes_to_closed_session(api):
    session_id = start(api).json()["id"]
    close(api, session_id)
    with connect(api.app.state.settings.db_path) as c:
        for sql in ("UPDATE attendance_records SET status = 'present', scanned_at = 'x' WHERE session_id = ?",
                    "DELETE FROM attendance_records WHERE session_id = ?",
                    "UPDATE attendance_sessions SET status = 'open', ended_at = NULL WHERE id = ?"):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql, (session_id,))
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("INSERT INTO attendance_records (session_id, student_id, student_nom) VALUES (?, 99, 'X')", (session_id,))


def test_database_refuses_closing_with_pending(api):
    session_id = start(api).json()["id"]
    with connect(api.app.state.settings.db_path) as c:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("UPDATE attendance_sessions SET status = 'closed', ended_at = 'x' WHERE id = ?", (session_id,))


def test_deleting_famoco_keeps_closed_sessions(api):
    session_id = start(api).json()["id"]
    close(api, session_id)
    assert api.delete("/famocos/1").status_code == 204
    assert api.get(f"/attendance-sessions/{session_id}").json()["famoco_id"] is None


# ---------------------------------------------------------------- lecture, sécurité, pannes

def test_list_and_filters(api):
    open_id = start(api, activity_id=1).json()["id"]
    api.clock["now"] = datetime(2026, 10, 5, 7, 5, tzinfo=timezone.utc)  # pendant « Projet Web » (07:00-08:00Z)
    closed_id = start(api, activity_id=2).json()["id"]
    close(api, closed_id)
    assert [s["id"] for s in api.get("/attendance-sessions", params={"status": "open"}).json()] == [open_id]
    assert [s["id"] for s in api.get("/attendance-sessions", params={"famoco_id": 1, "status": "closed"}).json()] == [closed_id]
    assert api.get("/attendance-sessions", params={"status": "autre"}).status_code == 422
    assert api.get("/attendance-sessions/999").status_code == 404
    assert api.post("/attendance-sessions/999/scan", json={"card_id": "X"}, headers=api.device[1]).status_code == 404
    assert close(api, 999).status_code == 404
    assert api.post(f"/attendance-sessions/{open_id}/scan", json={"card_id": "   "}, headers=api.device[1]).status_code == 422


def test_epitech_down_during_scan_changes_nothing(famoco_settings, epitech):
    initialize(famoco_settings)
    service = AttendanceService(famoco_settings, HttpEpitechClient("", http=epitech), clock=lambda: DURING_PYTHON)
    session_id = service.start(1, 1)[0]["id"]
    with TestClient(create_app(famoco_settings, HttpEpitechClient("http://127.0.0.1:9", timeout=0.3)),
                    headers=bearer(ADMIN_KEY)) as client:
        device = device_headers(client, 1)
        assert client.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"},
                           headers=device).status_code == 503
        # la lecture de la session reste possible même sans EPITECH
        detail = client.get(f"/attendance-sessions/{session_id}")
        assert detail.status_code == 200 and detail.json()["counts"]["present"] == 0
