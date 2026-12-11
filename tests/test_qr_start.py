"""v6 : démarrage de l'appel par QR-code (QR_START_REQUIRED).

Démo : Famoco 1 et 2 en A101. Activité 1 « Atelier Python fictif » en A101, 05:00-07:00Z (Alice, Noé), responsable
camille.pedago@pedago.example. Activité 4 « Session de nuit fictive » en B201 (Famoco 4), 23:30-01:00Z, SANS responsable.
"""
import io
import logging
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
import segno
from fastapi.testclient import TestClient

from common.database import connect
from common.security import redact_access_log
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

AUDITOR_KEY = "test-auditor-key-0123456789abcdefghijklmn"
PUBLIC_URL = "https://famoco.campus.example"
QR = dict(qr_start_required=True, public_url=PUBLIC_URL, smtp_host="smtp.test",
          smtp_from="Famoco <noreply@famoco.example>")
STARTS = datetime(2026, 10, 5, 5, 0, tzinfo=timezone.utc)  # début de l'atelier (09:00 à La Réunion)
LINK = re.compile(re.escape(PUBLIC_URL) + r"/qr/([A-Za-z0-9_-]{43})")


class FakeMailer:
    def __init__(self):
        self.sent, self.fail = [], False

    def send(self, to, subject, body, reply_to=None, html=None, inline_images=()):
        if self.fail:
            raise ConnectionRefusedError(f"refus pour {to}")
        self.sent.append({"to": to, "subject": subject, "body": body, "html": html, "images": inline_images,
                          "reply_to": reply_to})

    def token(self, index=-1):
        return LINK.search(self.sent[index]["body"]).group(1)


def make(famoco_settings, epitech, **changes):
    settings = replace(famoco_settings, auditor_api_keys=(AUDITOR_KEY,), **{**QR, **changes})
    clock = {"now": STARTS - timedelta(minutes=10)}
    mailer = FakeMailer()
    client = TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"], mailer=mailer),
                        headers=bearer(ADMIN_KEY))
    client.__enter__()
    client.clock, client.mailer = clock, mailer
    client.device = {i: device_headers(client, i) for i in (1, 2, 4)}
    return client


@pytest.fixture
def api(famoco_settings, epitech):
    client = make(famoco_settings, epitech)
    yield client
    client.__exit__(None, None, None)


def auto(api, famoco_id=1):
    response = api.post(f"/famocos/{famoco_id}/auto-connect", headers=api.device[famoco_id])
    assert response.status_code in (200, 201), response.text
    return response.json()


def run(api):
    response = api.post("/jobs/run")
    assert response.status_code == 200, response.text
    return response.json()["qr_start"]


def invitation(api, activity_id=1):
    rows = api.get("/start-invitations", params={"activity_id": activity_id}).json()
    return rows[0] if rows else None


# ---------------------------------------------------------------- parcours complet

def test_the_call_opens_only_after_the_responsible_scans_the_qr_code(api):
    # 1. L'activité commence dans 10 min : le terminal attend, rien n'est ouvert, aucune carte ne peut compter.
    waiting = auto(api)
    assert waiting["status"] == "qr_required" and waiting["session"] is None
    assert "En attente du responsable" in waiting["message"] and waiting["next_activity"]["id"] == 1
    refused = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=api.device[1])
    assert refused.status_code == 409 and "QR-code" in refused.json()["detail"]
    assert api.get("/attendance-sessions").json() == []

    # 2. La tâche de fond envoie le QR-code au responsable (adresse lue chez EPITECH).
    assert run(api) == {"sent": 1, "failed": 0, "skipped": 0}
    mail = api.mailer.sent[0]
    assert mail["to"] == "camille.pedago@pedago.example"
    assert "Atelier Python fictif" in mail["subject"] and "A101" in mail["subject"]
    token = api.mailer.token()
    cid, png = mail["images"][0]
    assert f'src="cid:{cid}"' in mail["html"] and png.startswith(b"\x89PNG")
    expected = io.BytesIO()
    segno.make(f"{PUBLIC_URL}/qr/{token}", error="m").save(expected, kind="png", scale=8, border=4)
    assert png == expected.getvalue()  # le QR-code contient exactement le lien
    assert run(api)["sent"] == 0       # un seul e-mail par activité

    # 3. Ouvrir la page NE démarre rien (antivirus de messagerie, aperçu de lien…).
    page = api.get(f"/qr/{token}", headers={"Authorization": ""})
    assert page.status_code == 200 and "Démarrer l'appel maintenant" in page.text and "<form" in page.text
    assert invitation(api)["status"] == "sent" and auto(api)["status"] == "qr_required"

    # 4. Appui sur le bouton : appel autorisé, puis ouvert par le terminal à son passage suivant.
    api.clock["now"] = STARTS - timedelta(minutes=2)
    done = api.post(f"/qr/{token}", headers={"Authorization": ""})
    assert done.status_code == 200 and "C'est parti" in done.text
    row = invitation(api)
    assert row["status"] == "confirmed" and row["confirmed_ip"] == "testclient"
    started = auto(api)
    assert started["status"] == "started" and started["session"]["qr_confirmed_at"] is not None
    sid = started["session"]["id"]
    assert auto(api, 2)["status"] == "joined"  # 2ᵉ terminal de la salle
    scan = api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": "DEMO-CARD-001"}, headers=api.device[1])
    assert scan.json()["status"] == "accepted"

    # 5. Le lien ne resert pas ; tout est dans le journal d'audit.
    again = api.post(f"/qr/{token}", headers={"Authorization": ""})
    assert again.status_code == 200 and "Appel déjà lancé" in again.text
    actions = [e["action"] for e in api.get("/audit-events").json()]
    assert {"qr_start.sent", "qr_start.confirmed", "session.started"} <= set(actions)
    confirmed = api.get("/audit-events", params={"action": "qr_start.confirmed"}).json()[0]
    assert confirmed["target"] == "activity:1" and confirmed["actor"].startswith("qr:")


def test_feature_off_changes_nothing(famoco_settings, epitech):
    client = make(famoco_settings, epitech, qr_start_required=False)
    try:
        assert auto(client)["status"] == "started"  # connexion automatique comme avant
        assert client.post("/jobs/run").json()["qr_start"] is None and client.mailer.sent == []
        assert client.get("/qr/" + "A" * 43, headers={"Authorization": ""}).status_code == 404
        activity = client.get("/famocos/1/activities", headers=client.device[1]).json()[0]
        assert activity["qr_required"] is False
    finally:
        client.__exit__(None, None, None)


# ---------------------------------------------------------------- jeton : secret, unique, remplacé

def test_only_a_hash_is_stored_and_resending_replaces_the_link(api):
    run(api)
    old = api.mailer.token()
    with connect(api.app.state.settings.db_path) as connection:
        row = dict(connection.execute("SELECT * FROM start_invitations").fetchone())
    assert old not in str(row) and "camille.pedago@pedago.example" not in str(row)
    assert re.fullmatch(r"[0-9a-f]{64}", row["token_hash"]) and row["recipient_hint"] == "c…@pedago.example"

    invitation_id = invitation(api)["id"]
    assert api.post(f"/start-invitations/{invitation_id}/resend").status_code == 429  # moins d'une minute
    api.clock["now"] += timedelta(minutes=2)
    resent = api.post(f"/start-invitations/{invitation_id}/resend")
    assert resent.status_code == 200 and resent.json()["attempts"] == 2
    new = api.mailer.token()
    assert new != old
    assert api.post(f"/qr/{old}", headers={"Authorization": ""}).status_code == 404  # l'ancien ne marche plus
    assert api.post(f"/qr/{new}", headers={"Authorization": ""}).status_code == 200
    assert api.post(f"/start-invitations/{invitation_id}/resend").status_code == 409  # déjà lancé


def test_the_link_only_works_during_the_activity_window(api):
    api.clock["now"] = STARTS - timedelta(minutes=16)
    assert run(api)["sent"] == 0  # trop tôt : rien ne part
    api.clock["now"] = STARTS - timedelta(minutes=15)
    assert run(api)["sent"] == 1
    token = api.mailer.token()
    api.clock["now"] = STARTS + timedelta(hours=2)  # fin de l'activité
    page = api.post(f"/qr/{token}", headers={"Authorization": ""})
    assert page.status_code == 410 and "expiré" in page.text
    row = invitation(api)
    assert row["status"] == "sent" and row["expired"] is True
    assert api.get("/attendance-sessions").json() == []  # personne n'a lancé l'appel : aucun appel, aucun absent


def test_unknown_links_are_counted_like_bad_keys(famoco_settings, epitech):
    client = make(famoco_settings, epitech, auth_failures_per_window=3)
    try:
        run(client)
        anon = {"Authorization": ""}
        codes = [client.get("/qr/" + "B" * 43, headers=anon).status_code for _ in range(4)]
        assert codes == [404, 404, 404, 429]
        assert client.get("/qr/trop-court", headers=anon).status_code == 429
        # un lien valide passe toujours, même depuis cette adresse
        assert client.get(f"/qr/{client.mailer.token()}", headers=anon).status_code == 200
        refused = client.get("/audit-events", params={"action": "qr_start.refused"}).json()
        assert refused and all("B" * 43 not in str(e) for e in refused)
    finally:
        client.__exit__(None, None, None)


# ---------------------------------------------------------------- responsable absent, e-mail en panne

def test_without_responsible_the_qr_code_goes_to_pedago_or_nowhere(famoco_settings, epitech):
    night = datetime(2026, 10, 5, 23, 20, tzinfo=timezone.utc)  # 10 min avant la session de nuit (B201, Famoco 4)
    client = make(famoco_settings, epitech, pedago_email="pedagogie@pedago.example")
    try:
        client.clock["now"] = night
        assert run(client)["sent"] == 1 and client.mailer.sent[0]["to"] == "pedagogie@pedago.example"
    finally:
        client.__exit__(None, None, None)
    nobody = make(famoco_settings, epitech, data_dir=famoco_settings.data_dir.parent / "sans-pedago")
    try:
        nobody.clock["now"] = night
        assert run(nobody) == {"sent": 0, "failed": 0, "skipped": 1}
        assert run(nobody)["skipped"] == 0  # pas de nouvel essai à chaque tour
        body = auto(nobody, 4)
        assert body["status"] == "qr_required" and "aucun responsable" in body["message"]
        assert invitation(nobody, 4)["status"] == "skipped"
    finally:
        nobody.__exit__(None, None, None)


def test_smtp_failures_are_retried_then_left_to_the_admin(api):
    api.mailer.fail = True
    for attempt in range(1, 6):
        assert run(api)["failed"] == 1
        assert invitation(api)["attempts"] == attempt
    assert run(api)["failed"] == 0  # 5 essais automatiques au plus
    row = invitation(api)
    assert row["status"] == "failed" and "camille" not in row["error"] and "<adresse du responsable>" in row["error"]
    assert "n'a pas pu partir" in auto(api)["message"]
    api.mailer.fail = False
    assert api.post(f"/start-invitations/{row['id']}/resend").json()["status"] == "sent"


# ---------------------------------------------------------------- retard, données personnelles, droits

def test_late_is_counted_from_the_qr_start_when_the_responsible_arrives_late(api):
    api.clock["now"] = STARTS + timedelta(minutes=20)  # responsable arrivé 20 min après l'heure prévue
    run(api)
    api.post(f"/qr/{api.mailer.token()}", headers={"Authorization": ""})
    sid = auto(api)["session"]["id"]
    api.clock["now"] = STARTS + timedelta(minutes=25)
    alice = api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": "DEMO-CARD-001"}, headers=api.device[1]).json()
    assert alice["status"] == "accepted" and alice["late_minutes"] is None  # elle attendait le responsable
    api.clock["now"] = STARTS + timedelta(minutes=35)
    noe = api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": "DEMO-CARD-002"}, headers=api.device[1]).json()
    assert noe["late_minutes"] == 15  # 15 min après le lancement


def test_terminals_never_see_the_responsible_address(api):
    run(api)
    api.post(f"/qr/{api.mailer.token()}", headers={"Authorization": ""})
    for path, method in (("/famocos/1/activities", "GET"), ("/famocos/1/auto-connect", "POST"),
                         ("/attendance-sessions", "GET")):
        text = api.request(method, path, headers=api.device[1]).text
        assert "pedago.example" not in text, path


def test_invitation_routes_rights(api):
    run(api)
    invitation_id = invitation(api)["id"]
    assert api.get("/start-invitations", headers=bearer(AUDITOR_KEY)).status_code == 200
    assert api.get("/start-invitations", headers=api.device[1]).status_code == 403
    assert api.get("/start-invitations", headers={"Authorization": ""}).status_code == 401
    assert api.post(f"/start-invitations/{invitation_id}/resend", headers=bearer(AUDITOR_KEY)).status_code == 403
    assert api.post(f"/start-invitations/{invitation_id}/resend", headers=api.device[1]).status_code == 403
    assert "token_hash" not in api.get("/start-invitations").text


def test_phone_page_headers_and_escaping(api, epitech):
    created = epitech.post("/activities", json={"nom": "<script>alert(1)</script> & co", "room_id": 1,
                                                "starts_at": "2026-10-05T08:00:00Z", "ends_at": "2026-10-05T09:00:00Z",
                                                "responsable_email": "camille.pedago@pedago.example"})
    assert created.status_code == 201
    api.clock["now"] = datetime(2026, 10, 5, 7, 55, tzinfo=timezone.utc)
    run(api)
    mail = api.mailer.sent[-1]
    assert "<script>" not in mail["html"] and "&lt;script&gt;" in mail["html"]
    page = api.get(f"/qr/{api.mailer.token()}", headers={"Authorization": ""})
    assert "<script>" not in page.text and "&lt;script&gt;" in page.text
    csp = page.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "style-src 'sha256-" in csp and "frame-ancestors 'none'" in csp
    assert "script-src" not in csp and "unsafe-inline" not in csp
    assert page.headers["cache-control"] == "no-store" and page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["x-robots-tag"] == "noindex, nofollow"


def test_access_log_never_contains_a_qr_token(caplog):
    redact_access_log()
    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "10.0.0.8:5000", "GET",
                                                 "/qr/" + "C" * 43, "1.1", 200)
    assert "C" * 43 not in caplog.text and "/qr/<jeton masqué>" in caplog.text


@pytest.mark.parametrize("changes, message", [
    ({"public_url": ""}, "PUBLIC_URL"),
    ({"smtp_host": ""}, "SMTP_HOST"),
    ({"public_url": "https://famoco.campus.example/"}, "PUBLIC_URL"),
    ({"public_url": "https://user@famoco.campus.example"}, "PUBLIC_URL"),
    ({"public_url": "ftp://famoco.campus.example"}, "PUBLIC_URL"),
])
def test_qr_settings_are_validated(famoco_settings, changes, message):
    with pytest.raises(RuntimeError, match=message):
        replace(famoco_settings, **{**QR, **changes}).validate()
