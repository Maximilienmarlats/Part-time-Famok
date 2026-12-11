"""v3 : présence en retard, scans hors ligne, corrections d'absence après l'appel.

Démo : activité 1 « Atelier Python » en A101, 05:00-07:00Z, inscrits Alice (id 1, DEMO-CARD-001) et Noé (id 2,
DEMO-CARD-002). LATE_AFTER_MINUTES = 10 par défaut.
"""
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from common.database import connect
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

AUDITOR_KEY = "test-auditor-key-0123456789abcdefghijklmn"
T0 = datetime(2026, 10, 5, 5, 0, tzinfo=timezone.utc)  # début de l'atelier


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def iso(value):
    return value.isoformat().replace("+00:00", "Z")


@pytest.fixture
def api(famoco_settings, epitech):
    settings = replace(famoco_settings, auditor_api_keys=(AUDITOR_KEY,))
    clock = {"now": at(2)}
    with TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as client:
        client.clock = clock
        client.settings = settings
        client.device = device_headers(client, 1)
        yield client


def open_session(api):
    response = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=api.device)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def scan(api, sid, card, scanned_at=None):
    body = {"card_id": card} if scanned_at is None else {"card_id": card, "scanned_at": iso(scanned_at)}
    response = api.post(f"/attendance-sessions/{sid}/scan", json=body, headers=api.device)
    assert response.status_code == 200, response.text
    return response.json()


def close(api, sid):
    response = api.post(f"/attendance-sessions/{sid}/close", headers=api.device)
    assert response.status_code == 200, response.text
    return response.json()


def record(api, sid, student_id):
    return next(r for r in api.get(f"/attendance-sessions/{sid}").json()["records"] if r["student_id"] == student_id)


def correct(api, sid, student_id, status, reason="Certificat médical reçu", headers=None):
    return api.post(f"/attendance-sessions/{sid}/records/{student_id}/corrections",
                    json={"status": status, "reason": reason}, headers=headers)


# ---------------------------------------------------------------- retard

def test_on_time_and_late_scans(api):
    sid = open_session(api)
    api.clock["now"] = at(10)  # pile à la limite : à l'heure
    on_time = scan(api, sid, "DEMO-CARD-001")
    assert on_time["status"] == "accepted" and on_time["late_minutes"] is None and on_time["message"] == "Présence enregistrée"
    api.clock["now"] = at(23)
    late = scan(api, sid, "DEMO-CARD-002")
    assert late["status"] == "accepted" and late["late_minutes"] == 23
    assert "en retard (23 min)" in late["message"]
    assert late["counts"]["late"] == 1 and late["counts"]["present"] == 2
    again = scan(api, sid, "DEMO-CARD-002")
    assert again["status"] == "already_scanned" and again["late_minutes"] == 23
    assert record(api, sid, 2)["late_minutes"] == 23 and record(api, sid, 1)["late_minutes"] is None


def test_late_threshold_is_configurable(famoco_settings, epitech):
    settings = replace(famoco_settings, late_after_minutes=0)
    clock = {"now": at(1)}
    with TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as client:
        client.clock, client.device = clock, device_headers(client, 1)
        sid = open_session(client)
        assert scan(client, sid, "DEMO-CARD-001")["late_minutes"] == 1


@pytest.mark.parametrize("change,message", [({"late_after_minutes": -1}, "LATE_AFTER_MINUTES"),
                                            ({"offline_grace_hours": 500}, "OFFLINE_GRACE_HOURS")])
def test_v3_settings_are_validated(famoco_settings, change, message):
    with pytest.raises(RuntimeError, match=message):
        replace(famoco_settings, **change).validate()


# ---------------------------------------------------------------- hors ligne

def test_offline_scan_keeps_read_time(api):
    sid = open_session(api)
    api.clock["now"] = at(40)  # réseau revenu à 05:40, carte lue à 05:05
    result = scan(api, sid, "DEMO-CARD-001", scanned_at=at(5))
    assert result["status"] == "accepted" and result["offline"] is True
    assert result["scanned_at"].startswith("2026-10-05T05:05:00") and result["late_minutes"] is None
    stored = record(api, sid, 1)
    assert stored["offline"] is True and stored["status"] == "present"


def test_offline_read_time_is_bounded(api):
    sid = open_session(api)  # ouvert à 05:02
    api.clock["now"] = at(30)
    future = scan(api, sid, "DEMO-CARD-001", scanned_at=at(90))  # horloge du terminal en avance
    assert future["scanned_at"].startswith("2026-10-05T05:30:00") and future["late_minutes"] == 30
    past = scan(api, sid, "DEMO-CARD-002", scanned_at=at(-60))  # horloge en retard : pas avant l'ouverture
    assert past["scanned_at"].startswith("2026-10-05T05:02:00")


def test_offline_scan_read_before_close_counts_after_close(api):
    sid = open_session(api)
    api.clock["now"] = at(60)
    close(api, sid)  # fermé par un autre terminal pendant la coupure : Alice est absente
    assert record(api, sid, 1)["status"] == "absent"
    api.clock["now"] = at(65)
    result = scan(api, sid, "DEMO-CARD-001", scanned_at=at(20))
    assert result["status"] == "accepted" and "après la fin de l'appel" in result["message"]
    assert result["counts"]["present"] == 1 and result["counts"]["absent"] == 1
    stored = record(api, sid, 1)
    assert stored["status"] == "present" and stored["initial_status"] == "absent"
    assert stored["correction"]["author"] == "famoco:1" and "05:20" in stored["correction"]["reason"]
    assert scan(api, sid, "DEMO-CARD-001", scanned_at=at(20))["status"] == "already_scanned"
    events = api.get("/audit-events", params={"action": "attendance.corrected"}).json()
    assert events[0]["actor"] == "famoco:1" and events[0]["details"]["offline"] is True


def test_scans_after_close_are_refused_otherwise(api):
    sid = open_session(api)
    api.clock["now"] = at(60)
    close(api, sid)
    assert scan(api, sid, "DEMO-CARD-001")["status"] == "session_closed"  # en direct
    assert scan(api, sid, "DEMO-CARD-001", scanned_at=at(70))["status"] == "session_closed"  # lu après la fin
    api.clock["now"] = at(60) + timedelta(hours=25)
    assert scan(api, sid, "DEMO-CARD-001", scanned_at=at(20))["status"] == "session_closed"  # délai de grâce dépassé
    assert record(api, sid, 1)["status"] == "absent"


# ---------------------------------------------------------------- corrections

def test_justify_absence_after_close(api):
    sid = open_session(api)
    scan(api, sid, "DEMO-CARD-001")
    assert correct(api, sid, 2, "justified").status_code == 409  # appel en cours
    close(api, sid)
    response = correct(api, sid, 2, "justified")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["counts"]["absent"] == 1 and body["counts"]["justified"] == 1
    noe = next(r for r in body["records"] if r["student_id"] == 2)
    assert noe["status"] == "absent" and noe["justified"] is True
    assert noe["correction"]["status"] == "justified" and noe["correction"]["author"] == "admin"
    assert correct(api, sid, 2, "justified").status_code == 409   # déjà justifiée
    assert correct(api, sid, 1, "justified").status_code == 409   # Alice est présente
    assert correct(api, sid, 1, "present").status_code == 409
    assert correct(api, sid, 99, "present").status_code == 404
    stats = api.get("/stats/overview", params={"from": "2026-10-01T00:00:00Z", "to": "2026-10-10T00:00:00Z"}).json()
    assert stats["totals"]["justified"] == 1 and stats["totals"]["presence_rate"] == 1.0  # absence justifiée neutre


def test_corrections_are_append_only_and_last_one_wins(api):
    sid = open_session(api)
    api.clock["now"] = at(60)
    close(api, sid)
    assert correct(api, sid, 1, "present", "Carte oubliée, vue par l'encadrant").status_code == 201
    assert record(api, sid, 1)["status"] == "present"
    assert correct(api, sid, 1, "absent", "Erreur de saisie").status_code == 201
    alice = record(api, sid, 1)
    assert alice["status"] == "absent" and alice["justified"] is False and alice["correction"]["reason"] == "Erreur de saisie"
    history = api.get(f"/attendance-sessions/{sid}/corrections").json()
    assert [(c["student_id"], c["status"]) for c in history] == [(1, "present"), (1, "absent")]
    with connect(api.settings.db_path) as connection:
        for sql in ("UPDATE attendance_corrections SET status = 'present'", "DELETE FROM attendance_corrections"):
            with pytest.raises(sqlite3.IntegrityError, match="ajout seul"):
                connection.execute(sql)
    events = api.get("/audit-events", params={"action": "attendance.corrected"}).json()
    assert events[0]["details"] == {"student_id": 1, "from": "present", "status": "absent"}
    assert "Erreur" not in str(events)  # le motif n'est pas copié dans le journal


def test_correction_rights_and_validation(api):
    sid = open_session(api)
    close(api, sid)
    assert correct(api, sid, 1, "justified", headers=bearer(AUDITOR_KEY)).status_code == 403
    assert correct(api, sid, 1, "justified", headers=api.device).status_code == 403
    assert api.get(f"/attendance-sessions/{sid}/corrections", headers=bearer(AUDITOR_KEY)).status_code == 200
    assert correct(api, sid, 1, "justified", reason="x").status_code == 422
    assert correct(api, sid, 1, "excused").status_code == 422
    assert correct(api, 999, 1, "justified").status_code == 404


def test_csv_export_shows_late_offline_and_corrections(api):
    sid = open_session(api)
    api.clock["now"] = at(30)
    scan(api, sid, "DEMO-CARD-001", scanned_at=at(25))
    close(api, sid)
    correct(api, sid, 2, "justified", "Certificat médical")
    csv = api.get(f"/attendance-sessions/{sid}/export.csv").text
    header, *rows = csv.lstrip("﻿").strip().split("\r\n")
    assert header.endswith("retard_min;hors_ligne;corrige;motif_correction;methode;sortie_utc;depart_anticipe_min")
    assert rows[0].endswith(";25;oui;;;carte;;") and "Absent (justifié)" in rows[1] and rows[1].endswith(";oui;Certificat médical;;;")
