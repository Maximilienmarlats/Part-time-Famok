"""v4 : badge encadrant, présence sans carte, pointage de sortie, santé du parc.

Démo : Famoco 1 et 2 en A101 ; activité 1 « Atelier Python » 05:00-07:00Z (Alice id 1 DEMO-CARD-001, Noé id 2
DEMO-CARD-002) ; Lina (DEMO-CARD-003) inscrite à rien en A101.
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
AUDIT_KEY = "test-audit-key-0123456789abcdefghijklmnopq"
T0 = datetime(2026, 10, 5, 5, 0, tzinfo=timezone.utc)
BADGE = "PEDAGO-CARD-0042"


def make(famoco_settings, epitech, **changes):
    settings = replace(famoco_settings, auditor_api_keys=(AUDITOR_KEY,), audit_key=AUDIT_KEY, **changes)
    clock = {"now": T0 + timedelta(minutes=5)}
    client = TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"]), headers=bearer(ADMIN_KEY))
    client.__enter__()
    client.clock, client.settings = clock, settings
    client.device = {i: device_headers(client, i) for i in (1, 2)}
    return client


@pytest.fixture
def api(famoco_settings, epitech):
    client = make(famoco_settings, epitech)
    yield client
    client.__exit__(None, None, None)


@pytest.fixture
def strict(famoco_settings, epitech):
    """SUPERVISOR_BADGE_REQUIRED=true, un encadrant enregistré."""
    client = make(famoco_settings, epitech, supervisor_badge_required=True)
    assert client.post("/supervisors", json={"nom": "Camille Pédago", "card_id": BADGE}).status_code == 201
    yield client
    client.__exit__(None, None, None)


def start(api, famoco=1, badge=None, activity=1):
    body = {"famoco_id": famoco, "activity_id": activity}
    if badge:
        body["supervisor_card"] = badge
    return api.post("/attendance-sessions", json=body, headers=api.device[famoco])


def close(api, sid, badge=None, famoco=1):
    return api.post(f"/attendance-sessions/{sid}/close", json={"supervisor_card": badge} if badge else None,
                    headers=api.device[famoco])


# ---------------------------------------------------------------- encadrants

def test_supervisors_are_managed_by_admin_and_stored_hashed(api):
    created = api.post("/supervisors", json={"nom": "Camille Pédago", "card_id": BADGE})
    assert created.status_code == 201
    assert created.json()["card_hint"] == "…0042" and created.json()["active"] is True
    assert api.post("/supervisors", json={"nom": "Doublon", "card_id": BADGE}).status_code == 409
    assert api.post("/supervisors", json={"nom": "X", "card_id": "Y"}, headers=bearer(AUDITOR_KEY)).status_code == 403
    assert api.get("/supervisors", headers=bearer(AUDITOR_KEY)).status_code == 200
    assert api.get("/supervisors", headers=api.device[1]).status_code == 403
    with connect(api.settings.db_path) as connection:
        stored = connection.execute("SELECT card_hash FROM supervisors").fetchone()[0]
        assert BADGE not in stored and len(stored) == 64
        with pytest.raises(sqlite3.IntegrityError, match="désactiver"):
            connection.execute("DELETE FROM supervisors")
    sid = created.json()["id"]
    assert api.delete(f"/supervisors/{sid}").status_code == 204
    assert api.get("/supervisors").json() == []
    assert api.get("/supervisors", params={"include_inactive": True}).json()[0]["active"] is False
    again = api.post("/supervisors", json={"nom": "Camille P.", "card_id": BADGE})  # réactivé
    assert again.status_code == 201 and again.json()["id"] == sid and again.json()["nom"] == "Camille P."


def test_badge_required_to_open_and_close(strict):
    assert "Badge encadrant requis" in start(strict).json()["detail"]
    assert start(strict, badge="PAS-UN-BADGE").json()["detail"] == "Badge encadrant non reconnu"
    opened = start(strict, badge=BADGE)
    assert opened.status_code == 201 and opened.json()["opened_by"]["nom"] == "Camille Pédago"
    assert opened.json()["badge_required"] is True
    sid = opened.json()["id"]
    assert start(strict, famoco=2).status_code == 200  # rejoindre un appel ouvert : sans badge
    assert close(strict, sid).status_code == 403
    closed = close(strict, sid, badge=BADGE)
    assert closed.status_code == 200 and closed.json()["closed_by"]["nom"] == "Camille Pédago"
    assert close(strict, sid).status_code == 200  # relance d'une clôture déjà faite : idempotente, sans badge
    events = {e["action"]: e for e in strict.get("/audit-events").json()}
    assert events["session.closed"]["details"] == {"supervisor_id": 1}
    assert events["supervisor.badge_refused"]["actor"] == "famoco:1"
    assert BADGE not in str(strict.get("/audit-events").json())


def test_wrong_badges_are_rate_limited(strict):
    for _ in range(5):
        assert start(strict, badge="DEVINE").status_code == 403
    assert start(strict, badge="DEVINE").status_code == 429
    assert start(strict, badge=BADGE).status_code == 429  # même le bon : le terminal est bloqué 5 min


def test_deactivated_badge_is_refused(strict):
    strict.delete("/supervisors/1")
    assert start(strict, badge=BADGE).json()["detail"] == "Badge encadrant non reconnu"


def test_auto_connect_waits_for_a_badge(strict):
    result = strict.post("/famocos/1/auto-connect", headers=strict.device[1]).json()
    assert result["status"] == "badge_required" and result["session"] is None
    assert result["next_activity"]["id"] == 1 and "Badgez" in result["message"]
    start(strict, badge=BADGE)
    assert strict.post("/famocos/2/auto-connect", headers=strict.device[2]).json()["status"] == "joined"


def test_without_requirement_a_badge_is_optional_but_checked(api):
    assert start(api, badge="INCONNU").status_code == 403
    assert start(api).status_code == 201


# ---------------------------------------------------------------- présence sans carte

def manual(api, sid, student, badge=None, famoco=1):
    body = {"student_id": student, **({"supervisor_card": badge} if badge else {})}
    return api.post(f"/attendance-sessions/{sid}/manual", json=body, headers=api.device[famoco])


def test_manual_presence_for_a_forgotten_card(api):
    sid = start(api).json()["id"]
    api.clock["now"] = T0 + timedelta(minutes=25)
    result = manual(api, sid, 2)
    assert result.status_code == 200
    body = result.json()
    assert body["status"] == "accepted" and body["method"] == "manual" and body["late_minutes"] == 25
    assert body["message"].startswith("Présence validée sans carte")
    assert manual(api, sid, 2).json()["status"] == "already_scanned"
    assert manual(api, sid, 3).status_code == 404  # Lina n'est pas dans la liste
    noe = next(r for r in api.get(f"/attendance-sessions/{sid}").json()["records"] if r["student_id"] == 2)
    assert noe["method"] == "manual" and noe["status"] == "present"
    event = next(e for e in api.get("/audit-events").json() if e["action"] == "attendance.manual")
    assert event["details"] == {"student_id": 2, "supervisor_id": None} and event["actor"] == "famoco:1"
    close(api, sid)
    assert manual(api, sid, 1).status_code == 409
    assert "sans carte (encadrant)" in api.get(f"/attendance-sessions/{sid}/export.csv").text
    assert manual(api, sid, 1, famoco=1).status_code == 409


def test_manual_presence_needs_a_badge_when_required(strict):
    sid = start(strict, badge=BADGE).json()["id"]
    assert manual(strict, sid, 2).status_code == 403
    ok = manual(strict, sid, 2, badge=BADGE)
    assert ok.status_code == 200 and ok.json()["status"] == "accepted"
    event = next(e for e in strict.get("/audit-events").json() if e["action"] == "attendance.manual")
    assert event["details"]["supervisor_id"] == 1


def test_manual_presence_rights(api):
    sid = start(api).json()["id"]
    assert api.post(f"/attendance-sessions/{sid}/manual", json={"student_id": 2}).status_code == 403  # admin
    other_room = device_headers(api, 3)  # Famoco 3 en A102
    assert api.post(f"/attendance-sessions/{sid}/manual", json={"student_id": 2}, headers=other_room).status_code == 404


# ---------------------------------------------------------------- pointage de sortie

def exit_scan(api, sid, card):
    response = api.post(f"/attendance-sessions/{sid}/exit-scan", json={"card_id": card}, headers=api.device[1])
    assert response.status_code == 200, response.text
    return response.json()


def test_exit_scan_detects_early_departures(api):
    sid = start(api).json()["id"]
    api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": "DEMO-CARD-001"}, headers=api.device[1])
    assert exit_scan(api, sid, "DEMO-CARD-001")["status"] == "exit_disabled"
    assert api.put("/activity-options/1", json={"exit_scan": True}, headers=bearer(AUDITOR_KEY)).status_code == 403
    assert api.put("/activity-options/999", json={"exit_scan": True}).status_code == 404
    options = api.put("/activity-options/1", json={"exit_scan": True})
    assert options.status_code == 200 and options.json()["exit_scan"] is True and options.json()["updated_by"] == "admin"
    assert api.get(f"/attendance-sessions/{sid}").json()["exit_scan"] is True
    rows = api.get("/famocos/1/activities", params={"from": "2026-10-05T00:00:00Z", "to": "2026-10-06T00:00:00Z"}).json()
    assert [a["exit_scan"] for a in rows] == [True, False]

    assert exit_scan(api, sid, "DEMO-CARD-002")["status"] == "not_present"  # Noé n'est pas entré
    assert exit_scan(api, sid, "INCONNUE")["status"] == "unknown_card"
    api.clock["now"] = T0 + timedelta(hours=1, minutes=30)  # fin à 07:00 : départ 30 min avant
    left = exit_scan(api, sid, "DEMO-CARD-001")
    assert left["status"] == "left" and left["early_leave_minutes"] == 30 and "Départ anticipé" in left["message"]
    assert left["counts"]["left"] == 1 and left["counts"]["early_leave"] == 1
    assert exit_scan(api, sid, "DEMO-CARD-001")["status"] == "already_left"
    alice = next(r for r in api.get(f"/attendance-sessions/{sid}").json()["records"] if r["student_id"] == 1)
    assert alice["left_at"].startswith("2026-10-05T06:30") and alice["early_leave_minutes"] == 30
    close(api, sid)
    assert exit_scan(api, sid, "DEMO-CARD-001")["status"] == "session_closed"
    stats = api.get("/stats/overview", params={"from": "2026-10-01T00:00:00Z", "to": "2026-10-10T00:00:00Z"}).json()
    assert stats["totals"]["early_leave"] == 1


def test_exit_near_the_end_is_not_early(api):
    api.put("/activity-options/1", json={"exit_scan": True})
    sid = start(api).json()["id"]
    api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": "DEMO-CARD-001"}, headers=api.device[1])
    api.clock["now"] = T0 + timedelta(hours=1, minutes=55)
    result = exit_scan(api, sid, "DEMO-CARD-001")
    assert result["status"] == "left" and result["early_leave_minutes"] is None and result["message"] == "Sortie enregistrée"


# ---------------------------------------------------------------- santé du parc

def heartbeat(api, famoco, **body):
    return api.post(f"/famocos/{famoco}/heartbeat", json=body, headers=api.device[famoco])


def test_heartbeat_is_stored_and_scoped(api):
    assert heartbeat(api, 1, battery_percent=64, charging=False, nfc_enabled=True, app_version="0.3.0").status_code == 200
    famoco = api.get("/famocos/1").json()
    assert famoco["battery_percent"] == 64 and famoco["nfc_enabled"] is True and famoco["app_version"] == "0.3.0"
    assert api.post("/famocos/2/heartbeat", json={"battery_percent": 1}, headers=api.device[1]).status_code == 403
    assert heartbeat(api, 1, battery_percent=101).status_code == 422
    assert heartbeat(api, 1, app_version="0.3 beta").status_code == 422
    assert api.post("/famocos/1/heartbeat", json={"battery_percent": 1}).status_code == 403  # admin : pas un terminal


def test_fleet_health_alerts(famoco_settings, epitech):
    client = make(famoco_settings, epitech, min_app_version="0.3.0")
    try:
        client.clock["now"] = T0 - timedelta(hours=1)  # 04:00Z : l'atelier de 05:00 approche
        heartbeat(client, 1, battery_percent=15, charging=False, nfc_enabled=True, app_version="0.3.0")
        heartbeat(client, 2, battery_percent=80, charging=True, nfc_enabled=False, app_version="0.2.0")
        with connect(client.settings.db_path) as connection:  # Famoco 2 vu pour la dernière fois il y a 3 h
            connection.execute("UPDATE famocos SET last_seen_at = ? WHERE id = 2",
                               ((client.clock["now"] - timedelta(hours=3)).isoformat().replace("+00:00", "Z"),))
            connection.execute("UPDATE famocos SET last_seen_at = ? WHERE id = 1",
                               (client.clock["now"].isoformat().replace("+00:00", "Z"),))
        report = client.get("/fleet/health", headers=bearer(AUDITOR_KEY)).json()
        codes = {t["id"]: sorted(i["code"] for i in t["issues"]) for t in report["terminals"]}
        assert codes[1] == ["battery_low"]
        assert codes[2] == ["nfc_off", "outdated_app", "silent"]
        assert codes[3] == ["no_token"]
        one = next(t for t in report["terminals"] if t["id"] == 1)
        assert one["next_activity"]["id"] == 1 and "Atelier Python" in one["issues"][0]["message"]
        assert one["issues"][0]["message"].endswith("commence à 09:00")  # heure de La Réunion
        assert report["issues"] == 4 and report["epitech_available"] is True
        assert client.get("/fleet/health", headers=client.device[1]).status_code == 403
    finally:
        client.__exit__(None, None, None)


@pytest.mark.parametrize("change,message", [({"early_leave_minutes": -1}, "EARLY_LEAVE_MINUTES"),
                                            ({"fleet_low_battery": 101}, "FLEET_LOW_BATTERY"),
                                            ({"min_app_version": "v3"}, "MIN_APP_VERSION")])
def test_v4_settings_are_validated(famoco_settings, change, message):
    with pytest.raises(RuntimeError, match=message):
        replace(famoco_settings, **change).validate()
