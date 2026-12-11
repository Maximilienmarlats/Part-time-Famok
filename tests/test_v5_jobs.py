"""v5 : fermeture automatique des appels oubliés, récap hebdomadaire du parc sur le tableau de bord, tâches de fond.

Démo : activité 1 « Atelier Python » en A101, 05:00-07:00Z (Alice id 1, Noé id 2). Heure de La Réunion = UTC+4.
"""
import smtplib
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from common.errors import DomainError
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

AUDITOR_KEY = "test-auditor-key-0123456789abcdefghijklmn"
END = datetime(2026, 10, 5, 7, 0, tzinfo=timezone.utc)          # fin de l'atelier
MONDAY_0830 = datetime(2026, 10, 12, 4, 30, tzinfo=timezone.utc)  # lundi 12/10, 08:30 à La Réunion


class FakeMailer:
    def __init__(self):
        self.sent, self.fail = [], False

    def send(self, to, subject, body, reply_to=None):
        if self.fail:
            raise smtplib.SMTPServerDisconnected("connexion perdue")
        self.sent.append({"to": to, "subject": subject, "body": body})


def make(famoco_settings, epitech, mailer=None, **changes):
    settings = replace(famoco_settings, auditor_api_keys=(AUDITOR_KEY,), **changes)
    clock = {"now": END - timedelta(hours=1, minutes=55)}
    client = TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"], mailer=mailer),
                        headers=bearer(ADMIN_KEY))
    client.__enter__()
    client.clock, client.mailer = clock, mailer
    client.device = {i: device_headers(client, i) for i in (1, 2)}
    return client


@pytest.fixture
def api(famoco_settings, epitech):
    client = make(famoco_settings, epitech, FakeMailer())
    yield client
    client.__exit__(None, None, None)


def open_call(api, scan=("DEMO-CARD-001",)):
    sid = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=api.device[1]).json()["id"]
    for card in scan:
        api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": card}, headers=api.device[1])
    return sid


def run(api):
    response = api.post("/jobs/run")
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- fermeture automatique

def test_forgotten_call_is_closed_30_minutes_after_the_end(api):
    sid = open_call(api)
    api.clock["now"] = END + timedelta(minutes=29)
    assert run(api)["auto_closed"] == []
    api.clock["now"] = END + timedelta(minutes=31)
    assert run(api)["auto_closed"] == [sid]
    session = api.get(f"/attendance-sessions/{sid}").json()
    assert session["status"] == "closed" and session["auto_closed"] is True
    assert session["counts"]["present"] == 1 and session["counts"]["absent"] == 1  # Noé n'a pas scanné
    event = next(e for e in api.get("/audit-events").json() if e["action"] == "session.closed")
    assert event["actor"] == "system" and event["details"] == {"auto": True}
    assert run(api)["auto_closed"] == []  # déjà fait


def test_auto_close_needs_no_badge_and_can_be_disabled(famoco_settings, epitech):
    # v6 : un badge exigé impose AUDIT_KEY (empreintes de badges signées), sinon le serveur refuse de démarrer.
    strict = make(famoco_settings, epitech, supervisor_badge_required=True,
                  audit_key="test-audit-key-0123456789abcdefghijklmnopq")
    try:
        strict.post("/supervisors", json={"nom": "Camille", "card_id": "PEDAGO-1"})
        sid = strict.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1, "supervisor_card": "PEDAGO-1"},
                          headers=strict.device[1]).json()["id"]
        strict.clock["now"] = END + timedelta(hours=1)
        assert run(strict)["auto_closed"] == [sid]
    finally:
        strict.__exit__(None, None, None)
    never = make(famoco_settings, epitech, auto_close_after_minutes=0, data_dir=famoco_settings.data_dir.parent / "autre")
    try:
        open_call(never)
        never.clock["now"] = END + timedelta(days=3)
        assert run(never)["auto_closed"] == []
    finally:
        never.__exit__(None, None, None)


def test_epitech_down_keeps_the_call_open_for_next_time(api):
    sid = open_call(api)
    api.clock["now"] = END + timedelta(hours=1)
    real = api.app.state.epitech.registrations

    def down(activity_id):
        raise DomainError(503, "API EPITECH injoignable")
    api.app.state.epitech.registrations = down
    result = run(api)
    assert result["auto_closed"] == [] and result["auto_close_failed"] == [sid]
    assert api.get(f"/attendance-sessions/{sid}").json()["status"] == "open"
    api.app.state.epitech.registrations = real
    assert run(api)["auto_closed"] == [sid]


def test_auto_close_feeds_absence_alerts(famoco_settings, epitech):
    mailer = FakeMailer()
    client = make(famoco_settings, epitech, mailer, absence_alert_threshold=1)
    try:
        open_call(client, scan=("DEMO-CARD-001",))
        client.clock["now"] = END + timedelta(hours=1)
        result = run(client)
        assert result["alerts"]["sent"] == 1  # Noé, absent : e-mail parti dans le même tour
        assert mailer.sent[0]["to"] == "noe.fictif@etudiants.example"
        assert client.get("/absence-alerts").json()[0]["triggered_by"] == "system"
    finally:
        client.__exit__(None, None, None)


def test_background_thread_does_it_alone(famoco_settings, epitech):
    client = make(famoco_settings, epitech, jobs_interval_seconds=1)
    try:
        sid = open_call(client)
        client.clock["now"] = END + timedelta(hours=1)
        for _ in range(40):
            if client.get(f"/attendance-sessions/{sid}").json()["status"] == "closed":
                break
            time.sleep(0.1)
        assert client.get(f"/attendance-sessions/{sid}").json()["auto_closed"] is True
    finally:
        client.__exit__(None, None, None)


# ---------------------------------------------------------------- récap hebdomadaire du parc (tableau de bord)

def prepare_week(api):
    """Semaine du 5 au 12 octobre : un appel (1 carte), terminal 1 batterie faible, terminal 2 NFC coupé."""
    sid = open_call(api)
    api.post(f"/attendance-sessions/{sid}/close", headers=api.device[1])
    api.post("/famocos/1/heartbeat", json={"battery_percent": 15, "charging": False, "nfc_enabled": True,
                                           "app_version": "0.3.0"}, headers=api.device[1])
    api.post("/famocos/2/heartbeat", json={"battery_percent": 90, "charging": True, "nfc_enabled": False,
                                           "app_version": "0.3.0"}, headers=api.device[2])


def test_report_content(api):
    prepare_week(api)
    api.clock["now"] = MONDAY_0830
    preview = api.get("/fleet/reports/preview", headers=bearer(AUDITOR_KEY)).json()
    assert preview["title"] == "Récap du parc du 05/10 au 12/10/2026" and preview["week"] == "2026-W42"
    data = preview["data"]
    assert data["summary"]["sessions"] == 1 and data["summary"]["cards"] == 1 and data["summary"]["issues"] == 2
    problems = {t["id"]: t["problems"] for t in data["to_fix"]}
    assert problems[1] == ["Batterie à 15 %, à recharger"]  # sans activité imminente : signalée quand même
    assert any("NFC désactivé" in m for m in problems[2])
    one = next(t for t in data["terminals"] if t["id"] == 1)
    assert one["salle"] == "A101" and one["week"]["sessions"] == 1 and one["battery_percent"] == 15
    assert "(08:30 → 08:30)" in preview["body"] and "À TRAITER" in preview["body"]
    assert "Alice" not in str(preview) and "Noé" not in str(preview)  # aucune donnée d'étudiant
    assert api.get("/fleet/reports").json() == []  # un aperçu ne publie rien
    assert api.get("/fleet/reports/latest").status_code == 404


def test_report_is_published_once_on_monday_morning(api):
    prepare_week(api)
    api.clock["now"] = MONDAY_0830 - timedelta(minutes=31)  # lundi 07:59
    assert run(api)["fleet_report"] is None
    api.clock["now"] = MONDAY_0830
    published = run(api)["fleet_report"]
    assert published["week"] == "2026-W42" and published["issues"] == 2
    assert run(api)["fleet_report"] is None  # pas deux fois la même semaine
    api.clock["now"] = MONDAY_0830 + timedelta(days=1)  # mardi : rien
    assert run(api)["fleet_report"] is None
    manual = api.post("/fleet/reports")  # à la demande : en plus
    assert manual.status_code == 201 and manual.json()["created_by"] == "admin"
    history = api.get("/fleet/reports").json()
    assert [(r["trigger"], r["created_by"]) for r in history] == [("manual", "admin"), ("schedule", "system")]
    assert "data" not in history[0]  # liste légère
    latest = api.get("/fleet/reports/latest").json()
    assert latest["id"] == manual.json()["id"] and latest["data"]["summary"]["terminals"] == 4
    scheduled = api.get(f"/fleet/reports/{history[1]['id']}").json()
    assert scheduled["trigger"] == "schedule" and "Récap hebdomadaire du parc Famoco" in scheduled["body"]
    assert api.get("/fleet/reports/999").status_code == 404
    assert "fleet_report.published" in [e["action"] for e in api.get("/audit-events").json()]
    assert api.mailer.sent == []  # aucun e-mail : le récap vit sur le tableau de bord


def test_report_can_be_disabled(famoco_settings, epitech):
    client = make(famoco_settings, epitech, FakeMailer(), fleet_report_weekday=0)
    try:
        client.clock["now"] = MONDAY_0830
        assert run(client)["fleet_report"] is None
        assert client.post("/fleet/reports").status_code == 201  # la publication à la demande reste possible
    finally:
        client.__exit__(None, None, None)


def test_report_and_jobs_rights(api):
    assert api.post("/fleet/reports", headers=bearer(AUDITOR_KEY)).status_code == 403
    assert api.post("/jobs/run", headers=bearer(AUDITOR_KEY)).status_code == 403
    assert api.get("/fleet/reports", headers=api.device[1]).status_code == 403
    assert api.get("/fleet/reports", headers=bearer(AUDITOR_KEY)).status_code == 200


@pytest.mark.parametrize("change,message", [({"auto_close_after_minutes": -1}, "AUTO_CLOSE_AFTER_MINUTES"),
                                            ({"fleet_report_weekday": 8}, "FLEET_REPORT_WEEKDAY"),
                                            ({"fleet_report_hour": 24}, "FLEET_REPORT_HOUR"),
                                            ({"jobs_interval_seconds": 99999}, "JOBS_INTERVAL_SECONDS")])
def test_v5_settings_are_validated(famoco_settings, change, message):
    with pytest.raises(RuntimeError, match=message):
        replace(famoco_settings, **change).validate()
