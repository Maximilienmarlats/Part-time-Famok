"""Fonctionnalités v2 : /me, rôle auditeur, X-Request-ID + problem+json, journal d'audit chaîné, présence des
terminaux, export CSV, statistiques, suivi en direct (SSE), documentation auto-hébergée."""
import csv
import io
import re
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from common.database import connect
from epitech_api.main import create_app as create_epitech
from famoco_api.audit_log import AuditLog
from famoco_api.insights import safe_cell
from famoco_api.main import create_app
from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

AUDITOR_KEY = "test-auditor-key-0123456789abcdefghijklmn"
AUDIT_KEY = "test-audit-hmac-key-0123456789abcdefghijk"
DURING_PYTHON = datetime(2026, 10, 5, 5, 30, tzinfo=timezone.utc)


@pytest.fixture
def settings(famoco_settings):
    return replace(famoco_settings, auditor_api_keys=(AUDITOR_KEY,), audit_key=AUDIT_KEY, live_poll_seconds=0.05)


@pytest.fixture
def api(settings, epitech):
    clock = {"now": DURING_PYTHON}
    with TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as client:
        client.clock = clock
        client.device = {i: device_headers(client, i) for i in (1, 3)}
        yield client


def start_and_scan(api, cards=("DEMO-CARD-001",)):
    session_id = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=api.device[1]).json()["id"]
    for card in cards:
        assert api.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": card}, headers=api.device[1]).status_code == 200
    return session_id


def close(api, session_id):
    return api.post(f"/attendance-sessions/{session_id}/close", headers=api.device[1])


# ---------------------------------------------------------------- /me et rôle auditeur

def test_me_reports_role_and_scope(api):
    assert api.get("/me").json() == {"role": "admin", "can_write": True, "famoco_id": None, "room_id": None, "salle": None}
    assert api.get("/me", headers=bearer(AUDITOR_KEY)).json()["role"] == "auditor"
    device = api.get("/me", headers=api.device[1]).json()
    assert device == {"role": "device", "can_write": False, "famoco_id": 1, "room_id": 1, "salle": {"id": 1, "nom": "A101"}}
    assert api.get("/me", headers={"Authorization": ""}).status_code == 401


def test_auditor_reads_everything_and_writes_nothing(api):
    session_id = start_and_scan(api)
    auditor = bearer(AUDITOR_KEY)
    for path in ("/famocos", "/famocos/1", "/famocos/1/activities", "/attendance-sessions", f"/attendance-sessions/{session_id}",
                 f"/attendance-sessions/{session_id}/export.csv", "/stats/overview", "/audit-events", "/audit-events/verify"):
        assert api.get(path, headers=auditor).status_code == 200, path
    for method, path, body in [("POST", "/famocos", {"nom": "X", "room_id": 1}), ("PUT", "/famocos/1", {"nom": "X", "room_id": 1}),
                               ("DELETE", "/famocos/1", None), ("POST", "/famocos/1/device-token", None),
                               ("DELETE", "/famocos/1/device-token", None)]:
        response = api.request(method, path, json=body, headers=auditor)
        assert response.status_code == 403 and "lecture seule" in response.json()["detail"], (method, path)
    for method, path, body in [("POST", "/attendance-sessions", {"famoco_id": 1, "activity_id": 2}),
                               ("POST", f"/attendance-sessions/{session_id}/scan", {"card_id": "DEMO-CARD-002"}),
                               ("POST", f"/attendance-sessions/{session_id}/close", None)]:
        assert api.request(method, path, json=body, headers=auditor).status_code == 403, (method, path)


@pytest.mark.parametrize("change,message", [
    ({"auditor_api_keys": (ADMIN_KEY,)}, "admin et auditeur"),
    ({"auditor_api_keys": ("courte",)}, "au moins 32"),
    ({"audit_key": ADMIN_KEY}, "dédiée"),
    ({"audit_key": "courte"}, "au moins 32"),
])
def test_new_keys_are_validated_at_startup(settings, epitech, change, message):
    with pytest.raises(RuntimeError, match=message):
        with TestClient(create_app(replace(settings, **change), epitech_bridge(epitech))):
            pass


# ---------------------------------------------------------------- X-Request-ID et erreurs RFC 9457

def test_request_id_on_every_response_and_in_problems(api):
    ok = api.get("/famocos")
    assert re.fullmatch(r"[0-9a-f]{32}", ok.headers["x-request-id"])
    mine = api.get("/famocos", headers={"X-Request-ID": "terminal-42.abc"})
    assert mine.headers["x-client-request-id"] == "terminal-42.abc"          # renvoyé pour corrélation…
    assert re.fullmatch(r"[0-9a-f]{32}", mine.headers["x-request-id"])       # …mais l'identifiant reste celui du serveur
    forged = api.get("/famocos", headers={"X-Request-ID": "x\r\nSet-Cookie: a=b"})
    assert re.fullmatch(r"[0-9a-f]{32}", forged.headers["x-request-id"])
    assert "x-client-request-id" not in forged.headers  # valeur non sûre : ignorée
    denied = api.get("/famocos", headers=bearer("x" * 40))
    body = denied.json()
    assert denied.headers["content-type"] == "application/problem+json"
    assert body == {"type": "about:blank", "title": "Unauthorized", "status": 401, "detail": "Identifiants invalides",
                    "instance": "/famocos", "request_id": denied.headers["x-request-id"]}


def test_validation_and_not_found_are_problems_too(api):
    invalid = api.post("/famocos", json={"nom": "", "room_id": 0})
    assert invalid.status_code == 422 and invalid.headers["content-type"] == "application/problem+json"
    assert {tuple(e["loc"]) for e in invalid.json()["detail"]} == {("body", "nom"), ("body", "room_id")}
    assert "input" not in invalid.json()["detail"][0]  # la valeur saisie n'est pas renvoyée
    missing = api.get("/nexiste-pas")
    assert missing.status_code == 404 and missing.json()["title"] == "Not Found"
    big = api.post("/famocos", content=b"x" * 70_000, headers={"Content-Type": "application/json"})
    assert big.status_code == 413 and big.json()["request_id"] == big.headers["x-request-id"]


# ---------------------------------------------------------------- journal d'audit chaîné

def test_audit_records_security_events_without_secrets(api):
    session_id = start_and_scan(api)
    close(api, session_id)
    api.post("/famocos", json={"nom": "Nouveau", "room_id": 2})
    api.get(f"/attendance-sessions/{session_id}/export.csv")
    api.get("/famocos", headers=bearer("mauvaise-cle-" + "x" * 30))
    events = api.get("/audit-events", params={"limit": 500}).json()
    actions = [e["action"] for e in events]
    for expected in ("device_token.issued", "session.started", "session.closed", "famoco.created", "export.csv", "auth.failed"):
        assert expected in actions, expected
    assert actions[0] == "auth.failed"  # plus récent d'abord
    dump = str(events)
    assert ADMIN_KEY not in dump and "mauvaise-cle" not in dump and "fmc_" not in dump and "DEMO-CARD" not in dump
    started = next(e for e in events if e["action"] == "session.started")
    assert started["actor"] == "famoco:1" and started["target"] == f"session:{session_id}"
    assert started["ip"] == "testclient"  # IP de la requête, même sans la passer explicitement
    assert api.get("/audit-events", params={"action": "export.csv"}).json()[0]["details"] == {"rows": 2}
    assert api.get("/audit-events/verify").json() | {"head": None} == {"valid": True, "events": len(events),
                                                                       "first_invalid_id": None, "head": None, "keyed": True}


def test_audit_is_append_only_and_tampering_is_detected(api):
    start_and_scan(api)
    db = api.app.state.settings.db_path
    with connect(db) as connection:
        for sql in ("UPDATE audit_events SET actor = 'personne' WHERE id = 2", "DELETE FROM audit_events WHERE id = 2"):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(sql)
    # Attaquant avec accès disque : supprime les triggers et réécrit un événement.
    with connect(db) as connection:
        connection.execute("DROP TRIGGER audit_events_no_update")
        connection.execute("UPDATE audit_events SET actor = 'personne' WHERE id = 2")
    report = api.get("/audit-events/verify").json()
    assert report["valid"] is False and report["first_invalid_id"] == 2 and report["head"] is None


def test_audit_chain_cannot_be_rebuilt_without_the_key(api):
    start_and_scan(api)
    db = api.app.state.settings.db_path
    assert AuditLog(db, AUDIT_KEY).verify()["valid"] is True
    assert AuditLog(db, "autre-cle-" + "y" * 30).verify()["valid"] is False   # mauvaise clé : chaîne invalide
    assert AuditLog(db, "").verify()["valid"] is False                           # recalcul SHA-256 sans clé : invalide


def test_audit_flood_of_failures_is_capped_in_database(settings, epitech):
    with TestClient(create_app(replace(settings, auth_failures_per_window=1000), epitech_bridge(epitech))) as client:
        for i in range(80):
            client.get("/famocos", headers=bearer(f"faux-{i:02d}-" + "z" * 32))
        with connect(settings.db_path) as connection:
            stored = connection.execute("SELECT COUNT(*) FROM audit_events WHERE action = 'auth.failed'").fetchone()[0]
        assert stored == 10  # 10 par IP et par minute en base…
        other = TestClient(client.app, client=("198.51.100.9", 1))
        other.get("/famocos", headers=bearer("faux-autre-ip-" + "z" * 30))
        with connect(settings.db_path) as connection:
            assert connection.execute("SELECT COUNT(*) FROM audit_events WHERE action = 'auth.failed' "
                                      "AND ip = '198.51.100.9'").fetchone()[0] == 1  # …une autre source reste visible


# ---------------------------------------------------------------- présence des terminaux

def test_terminal_presence_and_ip_change(settings, epitech):
    app = create_app(settings, epitech_bridge(epitech), clock=lambda: DURING_PYTHON)
    with TestClient(app, headers=bearer(ADMIN_KEY)) as admin:
        assert admin.get("/famocos/1").json()["last_seen_at"] is None
        device = device_headers(admin, 1)
        assert admin.get("/famocos/1", headers=device).status_code == 200
        seen = admin.get("/famocos/1").json()
        assert seen["online"] is True and seen["last_seen_ip"] == "testclient" and seen["last_seen_at"]
        assert admin.get("/famocos/2").json()["online"] is False
        elsewhere = TestClient(app, client=("203.0.113.7", 4000))
        assert elsewhere.get("/famocos/1", headers=device).status_code == 200
        assert admin.get("/famocos/1").json()["last_seen_ip"] == "203.0.113.7"
        change = admin.get("/audit-events", params={"action": "device.ip_changed"}).json()
        assert change and change[0]["ip"] == "203.0.113.7" and change[0]["details"] == {"previous_ip": "testclient"}


# ---------------------------------------------------------------- export CSV

def test_csv_export_is_excel_friendly_and_neutralizes_formulas(api, epitech):
    student = epitech.post("/students", json={"nom": '=HYPERLINK("http://evil.example","clic")', "student_card_id": "EVIL-1"}).json()
    epitech.post("/registrations", json={"student_id": student["id"], "activity_id": 1})
    session_id = start_and_scan(api)
    response = api.get(f"/attendance-sessions/{session_id}/export.csv")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == f'attachment; filename="appel-{session_id}.csv"'
    text = response.content.decode("utf-8")
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text[1:]), delimiter=";"))
    assert rows[0][:3] == ["session_id", "activite", "debut_utc"]
    by_name = {r[6]: r for r in rows[1:]}
    assert by_name["Alice Exemple"][7] == "Présent" and by_name["Noé Fictif"][7] == "Non scanné"
    assert "'=HYPERLINK(\"http://evil.example\",\"clic\")" in by_name  # neutralisée
    assert api.get(f"/attendance-sessions/{session_id}/export.csv", headers=api.device[1]).status_code == 403


@pytest.mark.parametrize("value,expected", [("=1+1", "'=1+1"), ("+33", "'+33"), ("-2", "'-2"), ("@SUM", "'@SUM"),
                                            ("\tx", "'\tx"), ("Alice", "Alice"), (None, ""), (42, "42")])
def test_safe_cell(value, expected):
    assert safe_cell(value) == expected


# ---------------------------------------------------------------- statistiques

def test_stats_overview(api):
    session_id = start_and_scan(api)  # Alice présente, Noé non scanné
    open_stats = api.get("/stats/overview", params={"from": "2026-10-01T00:00:00Z", "to": "2026-10-10T00:00:00Z"}).json()
    assert open_stats["totals"]["sessions"] == 1 and open_stats["totals"]["open_sessions"] == 1
    assert open_stats["totals"]["presence_rate"] == 1.0  # appel en cours : le non-scanné n'est pas encore absent
    close(api, session_id)
    stats = api.get("/stats/overview", params={"from": "2026-10-01T00:00:00Z", "to": "2026-10-10T00:00:00Z"}).json()
    assert stats["totals"] | {} == {"sessions": 1, "open_sessions": 0, "registered": 2, "present": 1, "absent": 1,
                                    "pending": 0, "late": 1, "justified": 0, "early_leave": 0, "manual": 0, "presence_rate": 0.5}  # scan à 05:30, début 05:00 : en retard
    assert stats["rooms"] == [{"room_id": 1, "sessions": 1, "registered": 2, "present": 1, "absent": 1, "pending": 0,
                               "late": 1, "justified": 0, "early_leave": 0, "manual": 0, "presence_rate": 0.5}]
    assert stats["activities"][0]["nom"] == "Atelier Python fictif"
    assert stats["students_at_risk"] == []  # 1 seul appel : sous le minimum de 2
    assert api.get("/stats/overview", params={"from": "2026-10-10T00:00:00Z", "to": "2026-10-01T00:00:00Z"}).status_code == 422
    assert api.get("/stats/overview", params={"from": "2024-01-01T00:00:00Z", "to": "2026-01-01T00:00:00Z"}).status_code == 422
    assert api.get("/stats/overview", params={"room_id": 2, "from": "2026-10-01T00:00:00Z",
                                              "to": "2026-10-10T00:00:00Z"}).json()["totals"]["sessions"] == 0


def test_stats_students_at_risk(api):
    for activity in (1, 2):  # Alice inscrite aux deux, ne scanne jamais ; Noé présent à l'atelier
        if activity == 2:  # l'appel s'ouvre dans la fenêtre de l'activité : « Projet Web », 07:00-08:00Z
            api.clock["now"] = datetime(2026, 10, 5, 7, 5, tzinfo=timezone.utc)
        sid = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": activity}, headers=api.device[1]).json()["id"]
        if activity == 1:
            api.post(f"/attendance-sessions/{sid}/scan", json={"card_id": "DEMO-CARD-002"}, headers=api.device[1])
        close(api, sid)
    risk = api.get("/stats/overview", params={"from": "2026-10-01T00:00:00Z", "to": "2026-10-10T00:00:00Z"}).json()["students_at_risk"]
    assert risk == [{"student_id": 1, "nom": "Alice Exemple", "sessions": 2, "present": 0, "absent": 2, "late": 0,
                     "justified": 0, "early_leave": 0, "presence_rate": 0.0}]


# ---------------------------------------------------------------- suivi en direct (SSE)

def read_events(response):
    events = []
    for block in response.text.split("\n\n"):
        name = next((line[7:] for line in block.splitlines() if line.startswith("event: ")), None)
        if name:
            events.append(name)
    return events


def test_live_stream_reports_scans_and_closure(api):
    session_id = start_and_scan(api, cards=())

    def act():
        time.sleep(0.3)
        api.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"}, headers=api.device[1])
        time.sleep(0.3)
        close(api, session_id)
    threading.Thread(target=act).start()
    response = api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 10})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    assert read_events(response) == ["snapshot", "scan", "closed"]
    assert '"nom": "Alice Exemple"' in response.text and "DEMO-CARD" not in response.text
    assert api.app.state.live_slots.open_count() == 0


def test_live_stream_times_out_and_is_scoped(api):
    session_id = start_and_scan(api)
    timed = api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 1}, headers=api.device[1])
    assert read_events(timed) == ["snapshot", "timeout"]
    assert api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 1},
                   headers=api.device[3]).status_code == 404  # autre salle
    assert api.get("/attendance-sessions/999/events").status_code == 404
    close(api, session_id)
    assert read_events(api.get(f"/attendance-sessions/{session_id}/events")) == ["snapshot", "closed"]
    assert api.app.state.live_slots.open_count() == 0


def test_live_stream_slots_are_limited(api):
    session_id = start_and_scan(api)
    slots = api.app.state.live_slots
    leases = [slots.acquire("admin") for _ in range(slots.per_client)]
    limited = api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 1})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "5"
    assert api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 1},
                   headers=api.device[1]).status_code == 200  # quota par appelant
    for lease in leases:
        lease.release()
        lease.release()  # idempotent
    assert slots.open_count() == 0


# ---------------------------------------------------------------- documentation auto-hébergée

def test_docs_are_self_hosted_with_a_strict_csp(api):
    page = api.get("/docs", headers={"Authorization": ""})
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    assert "script-src 'self';" in csp and "connect-src 'self';" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-eval" not in csp and "cdn" not in csp
    html = page.text
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "aucun script en ligne"
    assert not re.search(r"(src|href)=\"https?://", html), "aucune ressource externe"
    for asset in ("/docs/assets/swagger-ui/swagger-ui-bundle.js", "/docs/assets/swagger-ui/swagger-ui.css",
                  "/docs/assets/theme.css", "/docs/assets/docs.js", "/docs/assets/logo.svg"):
        assert api.get(asset).status_code == 200, asset
    assert api.get("/docs/assets/../../famoco_api/main.py").status_code == 404
    tags = [t["name"] for t in api.get("/openapi.json").json()["tags"]]
    assert tags == ["Identité", "Parc de terminaux", "Appel", "Statistiques", "Journal d'audit", "Système"]
    assert api.get("/redoc").status_code == 404


def test_docs_disabled_hides_everything(settings, epitech):
    with TestClient(create_app(replace(settings, api_docs=False), epitech_bridge(epitech))) as client:
        for path in ("/docs", "/docs/assets/docs.js", "/openapi.json"):
            assert client.get(path).status_code == 404, path


def test_epitech_docs_are_styled_too(epitech):
    page = epitech.get("/docs")
    assert page.status_code == 200 and "EPITECH fictif" in page.text and 'data-check="/rooms?limit=1"' in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert re.fullmatch(r"[0-9a-f]{32}", epitech.get("/rooms").headers["x-request-id"])


def test_epitech_exposes_request_id_to_the_admin(epitech_settings):
    settings = replace(epitech_settings, cors_origins=("http://localhost:8000",))
    with TestClient(create_epitech(settings)) as client:
        response = client.get("/health", headers={"Origin": "http://localhost:8000"})
        assert "x-request-id" in response.headers["access-control-expose-headers"].lower()


# ---------------------------------------------------------------- relecture v2

def test_live_stream_ends_when_the_terminal_token_is_revoked(api):
    session_id = start_and_scan(api, cards=())

    def revoke():
        time.sleep(0.3)
        api.delete("/famocos/1/device-token")
        new = device_headers(api, 1)
        api.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"}, headers=new)
    threading.Thread(target=revoke).start()
    response = api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 10}, headers=api.device[1])
    assert read_events(response) == ["snapshot", "revoked"]
    assert "Alice" not in response.text.split("event: revoked")[1]
    assert api.app.state.live_slots.open_count() == 0


def test_live_stream_ends_when_the_terminal_changes_room(api):
    session_id = start_and_scan(api, cards=())

    def move():
        time.sleep(0.3)
        api.put("/famocos/1", json={"nom": "Déplacé", "room_id": 2})
    threading.Thread(target=move).start()
    response = api.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 10}, headers=api.device[1])
    assert read_events(response) == ["snapshot", "revoked"]


def test_live_stream_polls_only_the_local_database(settings, epitech):
    calls = {"get_room": 0}
    bridge = epitech_bridge(epitech)
    original = bridge.get_room

    def counting(room_id):
        calls["get_room"] += 1
        return original(room_id)
    bridge.get_room = counting
    with TestClient(create_app(settings, bridge, clock=lambda: DURING_PYTHON), headers=bearer(ADMIN_KEY)) as client:
        client.device = {1: device_headers(client, 1)}
        session_id = start_and_scan(client)
        before = calls["get_room"]
        response = client.get(f"/attendance-sessions/{session_id}/events", params={"max_seconds": 1})
        assert read_events(response) == ["snapshot", "timeout"]
        assert calls["get_room"] - before == 1  # le seul appel : le snapshot initial (≈ 20 tours de boucle sans EPITECH)


def test_alternating_ips_cannot_flood_the_audit_log(settings, epitech):
    app = create_app(settings, epitech_bridge(epitech))
    with TestClient(app, headers=bearer(ADMIN_KEY)) as admin:
        device = device_headers(admin, 1)
        here, there = TestClient(app, client=("192.0.2.1", 1)), TestClient(app, client=("192.0.2.2", 1))
        for _ in range(25):
            assert here.get("/me", headers=device).status_code == 200
            assert there.get("/me", headers=device).status_code == 200
        changes = admin.get("/audit-events", params={"action": "device.ip_changed"}).json()
        assert len(changes) == 1


def test_live_max_seconds_is_validated(settings, epitech):
    for value in (0, -5, 3601):
        with pytest.raises(RuntimeError, match="LIVE_MAX_SECONDS"):
            with TestClient(create_app(replace(settings, live_max_seconds=value), epitech_bridge(epitech))):
                pass


def test_env_example_has_no_comment_after_an_empty_value():
    # Docker Compose lit « NOM=   # texte » comme la valeur « # texte » (ex. MIN_APP_VERSION -> Famoco ne démarre pas).
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    assert re.findall(r"(?m)^([A-Z_][A-Z0-9_]*)=[ \t]+#", text) == []


def test_init_env_completes_a_v1_env_without_touching_existing_keys(tmp_path):
    import shutil
    import stat
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    (tmp_path / "scripts").mkdir()
    shutil.copy(root / "scripts" / "init_env.py", tmp_path / "scripts" / "init_env.py")
    shutil.copy(root / ".env.example", tmp_path / ".env.example")
    v1 = "SEED_DEMO=true\nADMIN_API_KEY=cle-admin-v1-" + "a" * 30 + "\nEPITECH_API_KEY=cle-epitech-v1-" + "b" * 30 + "\nAUDIT_KEY=\n"
    (tmp_path / ".env").write_text(v1)
    result = subprocess.run([sys.executable, str(tmp_path / "scripts" / "init_env.py")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    env = (tmp_path / ".env").read_text()
    assert "ADMIN_API_KEY=cle-admin-v1-" + "a" * 30 in env and "EPITECH_API_KEY=cle-epitech-v1-" + "b" * 30 in env
    values = dict(line.split("=", 1) for line in env.splitlines() if "=" in line)
    assert len(values["AUDIT_KEY"]) >= 43 and len(values["AUDITOR_API_KEY"]) >= 43
    assert env.count("AUDIT_KEY=") == 1
    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600
