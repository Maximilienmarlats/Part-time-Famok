"""Sécurité : authentification, périmètres, jetons terminal, limites de débit, en-têtes, configuration."""
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from common.database import connect
from common.security import RateLimiter, sha256_hex
from epitech_api.main import create_app as create_epitech
from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import create_app
from tests.conftest import (ADMIN_KEY, EPITECH_ADMIN_KEY, EPITECH_READONLY_KEY, bearer, device_headers,
                            epitech_bridge)

DURING_PYTHON = datetime(2026, 10, 5, 5, 30, tzinfo=timezone.utc)

# Toutes les routes protégées de Famoco (méthode, chemin, corps).
FAMOCO_ROUTES = [
    ("GET", "/famocos", None),
    ("POST", "/famocos", {"nom": "X", "room_id": 1}),
    ("GET", "/famocos/1", None),
    ("PUT", "/famocos/1", {"nom": "X", "room_id": 1}),
    ("DELETE", "/famocos/1", None),
    ("POST", "/famocos/1/device-token", None),
    ("DELETE", "/famocos/1/device-token", None),
    ("GET", "/famocos/1/activities", None),
    ("POST", "/attendance-sessions", {"famoco_id": 1, "activity_id": 1}),
    ("GET", "/attendance-sessions", None),
    ("GET", "/attendance-sessions/1", None),
    ("POST", "/attendance-sessions/1/scan", {"card_id": "DEMO-CARD-001"}),
    ("POST", "/attendance-sessions/1/close", None),
    ("POST", "/attendance-sessions/1/manual", {"student_id": 1}),
    ("POST", "/attendance-sessions/1/exit-scan", {"card_id": "DEMO-CARD-001"}),
    ("POST", "/attendance-sessions/1/records/1/corrections", {"status": "justified", "reason": "abc"}),
    ("GET", "/attendance-sessions/1/corrections", None),
    ("POST", "/famocos/1/heartbeat", {"battery_percent": 50}),
    ("GET", "/fleet/health", None),
    ("GET", "/supervisors", None),
    ("POST", "/supervisors", {"nom": "X", "card_id": "Y"}),
    ("DELETE", "/supervisors/1", None),
    ("GET", "/activity-options", None),
    ("PUT", "/activity-options/1", {"exit_scan": True}),
    ("GET", "/absence-alerts", None),
    ("POST", "/absence-alerts/dispatch", None),
    ("GET", "/fleet/reports", None),
    ("GET", "/fleet/reports/preview", None),
    ("GET", "/fleet/reports/latest", None),
    ("GET", "/fleet/reports/1", None),
    ("POST", "/fleet/reports", None),
    ("POST", "/jobs/run", None),
]


@pytest.fixture
def anon(make_famoco):
    with make_famoco(authenticated=False, clock=lambda: DURING_PYTHON) as client:
        yield client


@pytest.fixture
def admin(make_famoco):
    with make_famoco(clock=lambda: DURING_PYTHON) as client:
        yield client


def call(client, method, path, body=None, headers=None):
    return client.request(method, path, json=body, headers=headers or {})


# ---------------------------------------------------------------- authentification

def test_every_famoco_route_requires_authentication(anon):
    for method, path, body in FAMOCO_ROUTES:
        response = call(anon, method, path, body)
        assert response.status_code == 401, (method, path, response.status_code)
        assert response.headers["www-authenticate"] == "Bearer"


def test_every_documented_route_rejects_anonymous_callers(anon):
    """Exhaustif : chaque route de l'OpenAPI (sauf /health), appelée sans secret, répond 401 — même avec un corps
    invalide (l'authentification passe AVANT la validation : un anonyme n'apprend rien du format attendu)."""
    import re
    for path, operations in anon.get("/openapi.json").json()["paths"].items():
        if path == "/health":
            continue
        concrete = re.sub(r"\{[^}]+\}", "1", path)
        for method in operations:
            response = anon.request(method.upper(), concrete, json={"x": 1})
            assert response.status_code == 401, (method, path, response.status_code)


def test_openapi_lists_no_unprotected_business_route(anon):
    """Garde-fou : une nouvelle route ajoutée sans authentification fait échouer ce test."""
    public = {"/health"}
    for path, operations in anon.get("/openapi.json").json()["paths"].items():
        for method, operation in operations.items():
            if path in public:
                continue
            assert operation.get("security"), f"{method.upper()} {path} sans schéma de sécurité"


def test_public_endpoints_stay_public(anon):
    assert anon.get("/health").status_code == 200
    assert anon.get("/admin/config.json").status_code == 200
    assert anon.get("/admin/").status_code == 200
    assert anon.get("/docs").status_code == 200


@pytest.mark.parametrize("headers", [
    bearer("mauvaise-cle-mais-suffisamment-longue-0000000"),
    bearer(ADMIN_KEY + "x"),
    bearer(ADMIN_KEY[:-1]),
    {"Authorization": f"Basic {ADMIN_KEY}"},
    {"X-Device-Token": ADMIN_KEY},                 # une clé admin n'est jamais acceptée comme jeton terminal
    {"Authorization": f"Bearer {EPITECH_READONLY_KEY}"},
])
def test_wrong_credentials_are_rejected(anon, headers):
    assert anon.get("/famocos", headers=headers).status_code == 401


def test_admin_key_rotation_accepts_every_listed_key(famoco_settings, epitech):
    second = "second-admin-key-for-rotation-0123456789ab"
    settings = replace(famoco_settings, admin_api_keys=(ADMIN_KEY, second))
    with TestClient(create_app(settings, epitech_bridge(epitech))) as client:
        assert client.get("/famocos", headers=bearer(ADMIN_KEY)).status_code == 200
        assert client.get("/famocos", headers=bearer(second)).status_code == 200


# ---------------------------------------------------------------- jetons terminal

def test_device_token_is_shown_once_and_only_its_hash_is_stored(admin):
    issued = admin.post("/famocos/1/device-token").json()
    token = issued["token"]
    assert token.startswith("fmc_1_") and len(token) == len("fmc_1_") + 43
    with connect(admin.app.state.settings.db_path) as connection:
        stored = connection.execute("SELECT device_token_hash FROM famocos WHERE id = 1").fetchone()[0]
    assert stored == sha256_hex(token) and token not in stored
    famoco = admin.get("/famocos/1").json()
    assert famoco["device_token_issued_at"] is not None
    assert "device_token_hash" not in famoco and "token" not in famoco
    assert all("device_token_hash" not in row for row in admin.get("/famocos").json())
    assert admin.get("/famocos/2").json()["device_token_issued_at"] is None
    assert admin.post("/famocos/999/device-token").status_code == 404
    assert admin.delete("/famocos/999/device-token").status_code == 404


def test_device_can_only_see_itself(admin):
    device = device_headers(admin, 1)
    assert admin.get("/famocos/1", headers=device).status_code == 200
    assert admin.get("/famocos/1/activities", headers=device).status_code == 200
    assert admin.get("/famocos/2", headers=device).status_code == 403
    assert admin.get("/famocos/2/activities", headers=device).status_code == 403
    for method, path, body in [("GET", "/famocos", None), ("POST", "/famocos", {"nom": "X", "room_id": 1}),
                               ("PUT", "/famocos/1", {"nom": "X", "room_id": 1}), ("DELETE", "/famocos/1", None),
                               ("POST", "/famocos/1/device-token", None), ("DELETE", "/famocos/1/device-token", None)]:
        assert call(admin, method, path, body, device).status_code == 403, (method, path)


def test_device_can_use_bearer_header_too(admin):
    token = device_headers(admin, 1)["X-Device-Token"]
    assert admin.get("/famocos/1", headers=bearer(token)).status_code == 200


def test_device_cannot_start_for_another_terminal(admin):
    device = device_headers(admin, 1)
    response = admin.post("/attendance-sessions", json={"famoco_id": 2, "activity_id": 1}, headers=device)
    assert response.status_code == 403


def test_admin_cannot_act_as_a_terminal(admin):
    device = device_headers(admin, 1)
    session_id = admin.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=device).json()["id"]
    assert admin.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}).status_code == 403
    assert admin.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"}).status_code == 403
    assert admin.post(f"/attendance-sessions/{session_id}/close").status_code == 403
    assert admin.get(f"/attendance-sessions/{session_id}").status_code == 200  # lecture : oui


def test_device_is_confined_to_its_room(admin):
    a101_first, a101_second, a102 = device_headers(admin, 1), device_headers(admin, 2), device_headers(admin, 3)
    session_id = admin.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=a101_first).json()["id"]
    # Autre terminal de la même salle : accès complet (il peut reprendre l'appel).
    assert admin.get(f"/attendance-sessions/{session_id}", headers=a101_second).status_code == 200
    assert admin.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"},
                      headers=a101_second).json()["status"] == "accepted"
    # Terminal d'une autre salle : la session « n'existe pas » pour lui.
    assert admin.get(f"/attendance-sessions/{session_id}", headers=a102).status_code == 404
    assert admin.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-002"},
                      headers=a102).status_code == 404
    assert admin.post(f"/attendance-sessions/{session_id}/close", headers=a102).status_code == 404
    assert admin.get("/attendance-sessions", headers=a102).json() == []
    assert [s["id"] for s in admin.get("/attendance-sessions", headers=a101_second).json()] == [session_id]
    assert admin.get(f"/attendance-sessions/{session_id}").json()["counts"]["present"] == 1  # rien n'a bougé


def test_moving_a_terminal_moves_its_scope(admin):
    device = device_headers(admin, 1)
    session_id = admin.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=device).json()["id"]
    assert admin.put("/famocos/1", json={"nom": "Déplacé", "room_id": 2}).status_code == 200
    assert admin.get(f"/attendance-sessions/{session_id}", headers=device).status_code == 404


def test_rotation_revocation_and_deletion_invalidate_tokens(admin):
    old = device_headers(admin, 1)
    new = device_headers(admin, 1)  # rotation
    assert admin.get("/famocos/1", headers=old).status_code == 401
    assert admin.get("/famocos/1", headers=new).status_code == 200
    assert admin.delete("/famocos/1/device-token").status_code == 204
    assert admin.get("/famocos/1", headers=new).status_code == 401
    assert admin.get("/famocos/1").json()["device_token_issued_at"] is None
    other = device_headers(admin, 2)
    assert admin.delete("/famocos/2").status_code == 204
    assert admin.get("/famocos/2", headers=other).status_code == 401


def test_forged_tokens_are_rejected(admin):
    token = device_headers(admin, 1)["X-Device-Token"]
    secret = token.split("_", 2)[2]
    for forged in (f"fmc_2_{secret}",                 # secret du 1 présenté pour le 2 (qui n'a pas de jeton)
                   f"fmc_1_{secret[:-1]}A" if secret[-1] != "A" else f"fmc_1_{secret[:-1]}B",
                   f"fmc_01_{secret}", "fmc_1_", "fmc_1_" + "a" * 43, f"fmc_999_{secret}", token + " x"):
        assert admin.get("/famocos/1", headers={"Authorization": "", "X-Device-Token": forged}).status_code == 401, forged


def test_device_token_wins_when_both_secrets_are_sent(admin):
    """Swagger avec les deux cadenas remplis envoie les deux : le jeton terminal (moins privilégié) l'emporte."""
    token = device_headers(admin, 1)["X-Device-Token"]
    both = {"X-Device-Token": token}  # + Bearer admin par défaut du client
    assert admin.get("/famocos/1", headers=both).status_code == 200
    assert admin.get("/famocos/2", headers=both).status_code == 403   # vu comme le terminal 1, pas comme l'admin
    assert admin.get("/famocos", headers=both).status_code == 403     # pas d'élévation vers l'admin
    bad = {"X-Device-Token": "fmc_1_" + "a" * 43}
    assert admin.get("/famocos", headers=bad).status_code == 401      # un faux jeton n'est pas « sauvé » par la clé admin


def test_openapi_declares_exactly_the_expected_scheme_per_route(anon):
    paths = anon.get("/openapi.json").json()["paths"]
    def schemes(path, method):
        return sorted(name for requirement in paths[path][method]["security"] for name in requirement)
    assert schemes("/famocos", "get") == ["Bearer"]
    assert schemes("/famocos/{famoco_id}/device-token", "post") == ["Bearer"]
    assert schemes("/attendance-sessions", "post") == ["DeviceToken"]
    assert schemes("/attendance-sessions/{session_id}/scan", "post") == ["DeviceToken"]
    assert schemes("/attendance-sessions/{session_id}/close", "post") == ["DeviceToken"]
    assert schemes("/famocos/{famoco_id}", "get") == ["Bearer", "DeviceToken"]
    assert schemes("/attendance-sessions/{session_id}", "get") == ["Bearer", "DeviceToken"]
    for path, method in (("/attendance-sessions/{session_id}/manual", "post"), ("/attendance-sessions/{session_id}/exit-scan", "post"),
                         ("/famocos/{famoco_id}/heartbeat", "post")):
        assert schemes(path, method) == ["DeviceToken"], path
    for path, method in (("/supervisors", "post"), ("/fleet/health", "get"), ("/activity-options/{activity_id}", "put"),
                         ("/absence-alerts/dispatch", "post")):
        assert schemes(path, method) == ["Bearer"], path


# ---------------------------------------------------------------- limites de débit

def test_repeated_failures_lock_out_wrong_secrets_but_not_valid_ones(famoco_settings, epitech):
    settings = replace(famoco_settings, auth_failures_per_window=3)
    with TestClient(create_app(settings, epitech_bridge(epitech))) as client:
        assert client.get("/famocos").status_code == 401  # sans secret : ne compte pas
        codes = [client.get("/famocos", headers=bearer("x" * 40)).status_code for _ in range(5)]
        assert codes == [401, 401, 401, 429, 429]
        assert int(client.get("/famocos", headers=bearer("y" * 40)).headers["retry-after"]) > 0
        # Les terminaux / l'admin derrière le même NAT ne sont pas mis hors service par un tiers.
        assert client.get("/famocos", headers=bearer(ADMIN_KEY)).status_code == 200


def test_epitech_lockout_spares_valid_keys(epitech_settings):
    with TestClient(create_epitech(replace(epitech_settings, auth_failures_per_window=2))) as client:
        assert [client.get("/rooms", headers=bearer("z" * 40)).status_code for _ in range(3)] == [401, 401, 429]
        assert client.get("/rooms", headers=bearer(EPITECH_READONLY_KEY)).status_code == 200


def test_scan_rate_is_limited_per_terminal(famoco_settings, epitech):
    settings = replace(famoco_settings, scans_per_minute=3)
    with TestClient(create_app(settings, epitech_bridge(epitech), clock=lambda: DURING_PYTHON),
                    headers=bearer(ADMIN_KEY)) as client:
        device = device_headers(client, 1)
        session_id = client.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=device).json()["id"]
        codes = [client.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"},
                             headers=device).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        # le quota est par terminal : un autre terminal de la salle n'est pas bloqué
        other = device_headers(client, 2)
        assert client.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"},
                           headers=other).status_code == 200


def test_rate_limiter_window_resets():
    now = {"t": 0.0}
    limiter = RateLimiter(2, 10, clock=lambda: now["t"])
    assert limiter.hit("a") and limiter.hit("a") and not limiter.hit("a")
    assert limiter.blocked("a") and not limiter.blocked("b")
    now["t"] = 10.0
    assert not limiter.blocked("a") and limiter.hit("a")


def test_rate_limiter_memory_is_bounded():
    limiter = RateLimiter(5, 60, max_keys=100)
    for i in range(1000):
        limiter.hit(f"ip-{i}")
    assert len(limiter._hits) <= 100


# ---------------------------------------------------------------- entrées, en-têtes, erreurs

def test_security_headers_on_api_and_admin(admin):
    api = admin.get("/famocos")
    for name, value in {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer",
                        "cache-control": "no-store", "content-security-policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"}.items():
        assert api.headers[name] == value, name
    assert "server" not in api.headers
    assert "strict-transport-security" not in api.headers
    page = admin.get("/admin/")
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self' http://localhost:8001" in csp and "frame-ancestors 'none'" in csp
    assert admin.get("/famocos", headers=bearer("x" * 40)).headers["x-frame-options"] == "DENY"  # aussi sur les erreurs


def test_hsts_when_enabled(famoco_settings, epitech):
    with TestClient(create_app(replace(famoco_settings, hsts=True), epitech_bridge(epitech))) as client:
        assert "max-age=31536000" in client.get("/health").headers["strict-transport-security"]


def test_docs_can_be_disabled(famoco_settings, epitech):
    with TestClient(create_app(replace(famoco_settings, api_docs=False), epitech_bridge(epitech))) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404


def test_oversized_bodies_are_refused(admin):
    huge = {"nom": "x" * 70_000, "room_id": 1}
    assert admin.post("/famocos", json=huge).status_code == 413

    def chunks():  # sans Content-Length (transfert en flux)
        for _ in range(20):
            yield b"x" * 8192
    response = admin.post("/famocos", content=chunks(), headers={"Content-Type": "application/json"})
    assert response.status_code == 413


@pytest.mark.parametrize("nom", ["Ligne\nInjectée", "Nul\x00", "Tab\tulation", "Échap\x1b[31m"])
def test_control_characters_are_refused(admin, nom):
    assert admin.post("/famocos", json={"nom": nom, "room_id": 1}).status_code == 422


def test_control_characters_in_card_id_are_refused(admin):
    device = device_headers(admin, 1)
    session_id = admin.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=device).json()["id"]
    response = admin.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "A\nB"}, headers=device)
    assert response.status_code == 422


def test_unexpected_errors_leak_nothing(famoco_settings):
    class BrokenEpitech:
        def get_room(self, room_id):
            raise RuntimeError("secret interne /etc/passwd")

        def check(self):
            pass

        def close(self):
            pass

    with TestClient(create_app(famoco_settings, BrokenEpitech()), headers=bearer(ADMIN_KEY),
                    raise_server_exceptions=False) as client:
        response = client.get("/famocos/1")
        assert response.status_code == 500
        assert response.json()["detail"] == "Erreur interne du serveur"
        assert response.headers["content-type"] == "application/problem+json"
        assert "secret" not in response.text


# ---------------------------------------------------------------- configuration au démarrage

@pytest.mark.parametrize("keys,message", [
    ((), "ADMIN_API_KEYS est vide"),
    (("trop-courte",), "au moins 32"),
    (("fmc_" + "a" * 40,), "réservé"),
    (("espace dans la clé " + "a" * 30,), "invalides"),
])
def test_famoco_refuses_to_start_without_a_strong_admin_key(famoco_settings, epitech, keys, message):
    settings = replace(famoco_settings, admin_api_keys=keys)
    with pytest.raises(RuntimeError, match=message):
        with TestClient(create_app(settings, epitech_bridge(epitech))):
            pass


def test_famoco_refuses_epitech_key_equal_to_admin_key(famoco_settings, epitech):
    with pytest.raises(RuntimeError, match="différente"):
        with TestClient(create_app(replace(famoco_settings, epitech_api_key=ADMIN_KEY), epitech_bridge(epitech))):
            pass


def test_epitech_refuses_to_start_without_keys_or_with_wildcard_cors(epitech_settings):
    for settings in (replace(epitech_settings, api_keys=()),
                     replace(epitech_settings, cors_origins=("*",)),
                     replace(epitech_settings, readonly_api_keys=(EPITECH_ADMIN_KEY,))):
        with pytest.raises(RuntimeError):
            with TestClient(create_epitech(settings)):
                pass


# ---------------------------------------------------------------- API EPITECH fictive

def test_epitech_requires_a_key_and_respects_read_only(epitech_settings):
    with TestClient(create_epitech(epitech_settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/rooms").status_code == 401
        assert client.get("/rooms", headers=bearer("x" * 40)).status_code == 401
        assert client.get("/rooms", headers=bearer(EPITECH_READONLY_KEY)).status_code == 200
        assert client.post("/rooms", json={"nom": "Z1"}, headers=bearer(EPITECH_READONLY_KEY)).status_code == 403
        assert client.post("/rooms", json={"nom": "Z1"}, headers=bearer(EPITECH_ADMIN_KEY)).status_code == 201
        assert client.get("/rooms").headers["cache-control"] == "no-store"


def test_epitech_cors_preflight_allows_the_authorization_header(epitech_settings):
    settings = replace(epitech_settings, cors_origins=("http://localhost:8000",))
    with TestClient(create_epitech(settings)) as client:
        preflight = client.options("/rooms", headers={"Origin": "http://localhost:8000", "Access-Control-Request-Method": "POST",
                                                      "Access-Control-Request-Headers": "authorization,content-type"})
        assert preflight.status_code == 200
        assert "authorization" in preflight.headers["access-control-allow-headers"].lower()
        evil = client.options("/rooms", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
        assert "access-control-allow-origin" not in evil.headers


def test_famoco_with_a_wrong_epitech_key_reports_a_clear_502(famoco_settings, epitech):
    bridge = HttpEpitechClient("", http=epitech, api_key="mauvaise-cle-epitech-0123456789abcdefgh")
    with TestClient(create_app(famoco_settings, bridge), headers=bearer(ADMIN_KEY)) as client:
        response = client.get("/famocos/1")  # authentifié : message utile à l'administrateur
        assert response.status_code == 502 and "EPITECH_API_KEY" in response.json()["detail"]
        health = client.get("/health", headers={"Authorization": ""})  # public : aucun détail de configuration
        assert health.status_code == 502 and health.json()["detail"] == "API EPITECH indisponible"


def test_public_health_is_cached_and_cannot_hammer_epitech(famoco_settings):
    class CountingEpitech:
        calls = 0

        def get_room(self, room_id):
            return {"id": room_id, "nom": "A"}

        def check(self):
            CountingEpitech.calls += 1

        def close(self):
            pass

    with TestClient(create_app(famoco_settings, CountingEpitech())) as client:
        for _ in range(50):
            assert client.get("/health").status_code == 200
    assert CountingEpitech.calls == 1


# ---------------------------------------------------------------- relecture : fuites entre salles via le démarrage

@pytest.mark.parametrize("closed", [False, True])
def test_start_never_reveals_a_session_of_another_room(admin, closed):
    a101, a102 = device_headers(admin, 1), device_headers(admin, 3)
    session_id = admin.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=a101).json()["id"]
    admin.post(f"/attendance-sessions/{session_id}/scan", json={"card_id": "DEMO-CARD-001"}, headers=a101)
    if closed:
        assert admin.post(f"/attendance-sessions/{session_id}/close", headers=a101).status_code == 200
    response = admin.post("/attendance-sessions", json={"famoco_id": 3, "activity_id": 1}, headers=a102)
    # Exactement la même réponse que pour une activité d'une autre salle jamais appelée (activité 2, A101).
    never_called = admin.post("/attendance-sessions", json={"famoco_id": 3, "activity_id": 2}, headers=a102)
    assert response.status_code == never_called.status_code == 409
    assert response.json()["detail"] == never_called.json()["detail"]
    assert set(response.json()) == {"type", "title", "status", "detail", "instance", "request_id"}
    assert "Alice" not in response.text and "records" not in response.text


# ---------------------------------------------------------------- relecture : déploiement

def test_allowed_hosts_still_accepts_the_container_healthcheck(famoco_settings, epitech):
    settings = replace(famoco_settings, allowed_hosts=("famoco.campus.example",))
    with TestClient(create_app(settings, epitech_bridge(epitech))) as client:
        assert client.get("http://127.0.0.1:8000/health").status_code == 200
        assert client.get("http://localhost/health").status_code == 200
        assert client.get("http://famoco.campus.example/health").status_code == 200
        assert client.get("http://evil.example/health").status_code == 400


def test_admin_never_gets_an_epitech_url_it_was_not_explicitly_given(famoco_settings, epitech):
    settings = replace(famoco_settings, epitech_public_url="", epitech_api_url="https://api.epitech.example")
    with TestClient(create_app(settings, epitech_bridge(epitech))) as client:
        assert client.get("/admin/config.json").json() == {"epitechUrl": "", "qrStart": False}
        assert "connect-src 'self';" in client.get("/admin/").headers["content-security-policy"]


def test_unexpected_errors_carry_security_headers(famoco_settings):
    class BrokenEpitech:
        def get_room(self, room_id):
            raise RuntimeError("boom")

        def check(self):
            pass

        def close(self):
            pass

    with TestClient(create_app(famoco_settings, BrokenEpitech()), headers=bearer(ADMIN_KEY),
                    raise_server_exceptions=False) as client:
        headers = client.get("/famocos/1").headers
        assert headers["x-content-type-options"] == "nosniff" and headers["cache-control"] == "no-store"
        assert headers["x-frame-options"] == "DENY" and "default-src 'none'" in headers["content-security-policy"]


def test_audit_log_escapes_control_characters_and_never_logs_secrets(anon, caplog):
    secret = "secret-qui-ne-doit-jamais-apparaitre-0123456789"
    with caplog.at_level("WARNING", logger="security.audit"):
        anon.get("/famocos/%1b[31mrouge%0d%0aFAUX", headers=bearer(secret))
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "auth.failed" in text
    assert "\x1b" not in text and "\r" not in text and "\\x1b" in text
    assert secret not in text


def test_init_env_creates_a_private_file_and_never_overwrites(tmp_path):
    import shutil
    import stat
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    (tmp_path / "scripts").mkdir()
    shutil.copy(root / "scripts" / "init_env.py", tmp_path / "scripts" / "init_env.py")
    shutil.copy(root / ".env.example", tmp_path / ".env.example")
    run = lambda: subprocess.run([sys.executable, str(tmp_path / "scripts" / "init_env.py")], capture_output=True, text=True)
    assert run().returncode == 0
    env = (tmp_path / ".env").read_text()
    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600
    keys = dict(line.split("=", 1) for line in env.splitlines() if line.startswith(("ADMIN_API_KEY=", "EPITECH_API_KEY=")))
    assert len(keys["ADMIN_API_KEY"]) >= 43 and len(keys["EPITECH_API_KEY"]) >= 43
    assert keys["ADMIN_API_KEY"] != keys["EPITECH_API_KEY"]
    assert run().returncode != 0 and (tmp_path / ".env").read_text() == env
