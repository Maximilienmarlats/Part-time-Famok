"""Alertes d'absences : e-mail automatique à l'étudiant qui accumule les absences non justifiées.

Chaque appel de test : une nouvelle activité en A101, Alice (id 1, alice.exemple@etudiants.example) et Noé (id 2)
inscrits ; Noé scanne, Alice non -> Alice absente. Seuil par défaut : 3 absences sur 30 jours, 1 e-mail / 7 jours.
"""
import smtplib
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from famoco_api.absence_alerts import SmtpMailer
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

AUDITOR_KEY = "test-auditor-key-0123456789abcdefghijklmn"
DAY0 = datetime(2026, 10, 5, 5, 0, tzinfo=timezone.utc)


class FakeMailer:
    def __init__(self):
        self.sent, self.fail = [], False

    def send(self, to, subject, body, reply_to=None):
        if self.fail:
            raise smtplib.SMTPRecipientsRefused({to: (550, b"mailbox unavailable")})
        self.sent.append({"to": to, "subject": subject, "body": body, "reply_to": reply_to})


@pytest.fixture
def mailer():
    return FakeMailer()


def build(famoco_settings, epitech, mailer, **changes):
    settings = replace(famoco_settings, auditor_api_keys=(AUDITOR_KEY,), pedago_email="pedago@campus.example", **changes)
    clock = {"now": DAY0}
    client = TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"], mailer=mailer),
                        headers=bearer(ADMIN_KEY))
    client.__enter__()
    client.clock, client.device, client.epitech = clock, device_headers(client, 1), epitech
    return client


@pytest.fixture
def api(famoco_settings, epitech, mailer):
    client = build(famoco_settings, epitech, mailer)
    yield client
    client.__exit__(None, None, None)


def call(api, day, absent=(1,), present=(2,), nom="TP"):
    """Appel du jour `day` (0 = 5 octobre) : les étudiants de `absent` ne scannent pas. Renvoie l'id de l'appel."""
    start = DAY0 + timedelta(days=day)
    activity = api.epitech.post("/activities", json={"nom": f"{nom} J{day}", "room_id": 1, "starts_at": start.isoformat(),
                                                     "ends_at": (start + timedelta(hours=1)).isoformat()}).json()
    for student in (*absent, *present):
        assert api.epitech.post("/registrations", json={"student_id": student, "activity_id": activity["id"]}).status_code == 201
    api.clock["now"] = start + timedelta(minutes=5)
    sid = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": activity["id"]}, headers=api.device).json()["id"]
    cards = {1: "DEMO-CARD-001", 2: "DEMO-CARD-002", 3: "DEMO-CARD-003", 4: "DEMO-CARD-004"}
    for student in present:
        api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": cards[student]}, headers=api.device)
    api.clock["now"] = start + timedelta(hours=1)
    assert api.post(f"/attendance-sessions/{sid}/close", headers=api.device).status_code == 200
    return sid


def alerts(api, **params):
    return api.get("/absence-alerts", params=params).json()


def test_third_unjustified_absence_sends_one_email(api, mailer):
    call(api, 0)
    call(api, 1)
    assert alerts(api) == [] and mailer.sent == []  # 2 absences : sous le seuil
    call(api, 2)
    [mail] = mailer.sent
    assert mail["to"] == "alice.exemple@etudiants.example" and mail["reply_to"] == "pedago@campus.example"
    assert "pédagogie" in mail["subject"]
    assert "Bonjour Alice Exemple" in mail["body"] and "3 absences non justifiées" in mail["body"]
    assert "TP J0 : 05/10/2026 à 09:00" in mail["body"]  # heure de La Réunion
    assert "pedago@campus.example" in mail["body"]
    [alert] = alerts(api)
    assert alert["status"] == "sent" and alert["nom"] == "Alice Exemple" and alert["absences"] == 3
    assert alert["triggered_by"] == "famoco:1" and alert["error"] is None
    actions = [e["action"] for e in api.get("/audit-events").json()]
    assert "absence_alert.created" in actions and "absence_alert.sent" in actions
    assert "alice.exemple" not in str(api.get("/audit-events").json())  # jamais l'adresse dans le journal


def test_no_spam_cooldown_then_new_absences(api, mailer):
    for day in (0, 1, 2):
        call(api, day)
    call(api, 3)  # 4e absence, 1 jour plus tard : délai de 7 jours pas écoulé
    assert len(mailer.sent) == 1
    call(api, 10)  # 5e absence, 8 jours après l'alerte : nouvel e-mail
    assert len(mailer.sent) == 2 and "5 absences non justifiées" in mailer.sent[1]["body"]


def test_justified_absences_do_not_count(api, mailer):
    first = call(api, 0)
    call(api, 1)
    assert api.post(f"/attendance-sessions/{first}/records/1/corrections",
                    json={"status": "justified", "reason": "Certificat médical"}).status_code == 201
    call(api, 2)
    assert mailer.sent == [] and alerts(api) == []  # 2 non justifiées seulement


def test_correction_to_absent_can_trigger_alert(api, mailer):
    first = call(api, 0)
    call(api, 1)
    call(api, 2, absent=(), present=(1, 2))  # Alice présente
    assert mailer.sent == []
    third = api.get("/attendance-sessions", params={"status": "closed"}).json()[0]["id"]
    response = api.post(f"/attendance-sessions/{third}/records/1/corrections",
                        json={"status": "absent", "reason": "Carte prêtée à un camarade"})
    assert response.status_code == 201
    assert len(mailer.sent) == 1 and alerts(api)[0]["triggered_by"] == "admin"
    assert first


def test_old_absences_leave_the_window(api, mailer):
    call(api, 0)
    call(api, 1)
    call(api, 40)  # 40 jours plus tard : les deux premières sont hors de la fenêtre de 30 jours
    assert mailer.sent == []


def test_smtp_failure_is_recorded_and_retried(api, mailer):
    mailer.fail = True
    for day in (0, 1, 2):
        call(api, day)
    [alert] = alerts(api)
    assert alert["status"] == "failed" and alert["attempts"] == 1
    assert "SMTPRecipientsRefused" in alert["error"] and "alice.exemple" not in alert["error"]
    mailer.fail = False
    assert api.post("/absence-alerts/dispatch", headers=bearer(AUDITOR_KEY)).status_code == 403
    assert api.post("/absence-alerts/dispatch").json() == {"sent": 1, "failed": 0, "skipped": 0}
    assert alerts(api)[0]["status"] == "sent" and len(mailer.sent) == 1
    assert api.post("/absence-alerts/dispatch").json() == {"sent": 0, "failed": 0, "skipped": 0}  # jamais 2 fois


def test_student_without_email_is_skipped(api, mailer):
    for day in (0, 1, 2):
        call(api, day, absent=(4,), present=(2,))  # Sam Test : pas d'adresse chez EPITECH
    [alert] = alerts(api)
    assert alert["status"] == "skipped" and "Aucune adresse" in alert["error"] and mailer.sent == []


def test_without_smtp_alerts_are_kept_but_not_sent(famoco_settings, epitech):
    client = build(famoco_settings, epitech, None)
    try:
        for day in (0, 1, 2):
            call(client, day)
        [alert] = alerts(client)
        assert alert["status"] == "skipped" and "SMTP_HOST" in alert["error"]
        preview = client.get(f"/absence-alerts/{alert['id']}/preview", headers=bearer(AUDITOR_KEY)).json()
        assert "3 absences non justifiées" in preview["body"] and preview["reply_to"] == "pedago@campus.example"
        assert client.get("/absence-alerts", headers=client.device).status_code == 403
        assert client.get("/absence-alerts/999/preview").status_code == 404
    finally:
        client.__exit__(None, None, None)


def test_threshold_zero_disables_alerts(famoco_settings, epitech, mailer):
    client = build(famoco_settings, epitech, mailer, absence_alert_threshold=0)
    try:
        for day in (0, 1, 2, 3):
            call(client, day)
        assert alerts(client) == [] and mailer.sent == []
    finally:
        client.__exit__(None, None, None)


@pytest.mark.parametrize("change,message", [
    ({"absence_alert_threshold": 51}, "ABSENCE_ALERT_THRESHOLD"),
    ({"absence_alert_window_days": 0}, "ABSENCE_ALERT_WINDOW_DAYS"),
    ({"pedago_email": "pas-une-adresse"}, "PEDAGO_EMAIL"),
    ({"smtp_host": "smtp.example", "smtp_from": ""}, "SMTP_FROM"),
    ({"smtp_security": "tls"}, "SMTP_SECURITY"),
])
def test_alert_settings_are_validated(famoco_settings, change, message):
    with pytest.raises(RuntimeError, match=message):
        replace(famoco_settings, **change).validate()


def test_smtp_mailer_uses_starttls_and_login(famoco_settings, monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            calls.append(("quit",))

        def starttls(self, context):
            calls.append(("starttls", context.verify_mode))

        def login(self, user, password):
            calls.append(("login", user))

        def send_message(self, message):
            calls.append(("send", message["To"], message["Reply-To"], message["Auto-Submitted"], message.get_content()))

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    settings = replace(famoco_settings, smtp_host="smtp.campus.example", smtp_user="famoco", smtp_password="secret",
                       smtp_from="Pédagogie <noreply@campus.example>")
    SmtpMailer(settings).send("alice@etudiants.example", "Objet", "Bonjour", reply_to="pedago@campus.example")
    assert calls[0] == ("connect", "smtp.campus.example", 587)
    assert calls[1][0] == "starttls" and calls[1][1] != 0  # certificat vérifié
    assert calls[2] == ("login", "famoco")
    assert calls[3][:4] == ("send", "alice@etudiants.example", "pedago@campus.example", "auto-generated")
    assert calls[3][4].strip() == "Bonjour"


def test_epitech_student_email(epitech):
    assert epitech.get("/students/1").json()["email"] == "alice.exemple@etudiants.example"
    assert epitech.get("/students/4").json()["email"] is None
    created = epitech.post("/students", json={"nom": "Nouvel Élève", "student_card_id": "NEW-1", "email": "nouvel@ecole.example"})
    assert created.status_code == 201 and created.json()["email"] == "nouvel@ecole.example"
    assert epitech.post("/students", json={"nom": "X", "student_card_id": "NEW-2", "email": "pas une adresse"}).status_code == 422
    assert epitech.post("/students", json={"nom": "Y", "student_card_id": "NEW-3"}).json()["email"] is None
