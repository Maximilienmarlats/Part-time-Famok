"""v6 : corrections issues de l'audit de sécurité (voir docs/AUDIT_SECURITE.md)."""
import logging
from dataclasses import replace

import pytest

from common.security import redact_path, valid_address
from famoco_api.absence_alerts import SmtpMailer
from famoco_api.main import admin_csp


def test_badges_cannot_be_required_without_a_signing_key(famoco_settings):
    # Sans AUDIT_KEY, l'empreinte d'un badge est un SHA-256 simple : une copie de la base suffirait à retrouver les UID.
    with pytest.raises(RuntimeError, match="AUDIT_KEY"):
        replace(famoco_settings, supervisor_badge_required=True).validate()
    replace(famoco_settings, supervisor_badge_required=True,
            audit_key="test-audit-key-0123456789abcdefghijklmnopq").validate()


@pytest.mark.parametrize("address", ["a@x.fr, b@y.fr", "Pédago <p@x.fr>", "p@x.fr\nBcc: b@y.fr", "p@@x.fr",
                                     "p x@x.fr", "p@x", "", None, "a" * 250 + "@x.fr"])
def test_a_recipient_is_always_exactly_one_plain_address(famoco_settings, address):
    assert not valid_address(address)
    mailer = SmtpMailer(replace(famoco_settings, smtp_host="smtp.invalid", smtp_from="Famoco <noreply@famoco.example>"))
    with pytest.raises(ValueError):  # refusé AVANT toute connexion au serveur SMTP
        mailer.send(address, "Objet", "Texte")


def test_valid_addresses_still_pass():
    for address in ("camille.pedago@pedago.example", "a.b-c+tag@sous.domaine.fr", "x_y@epitech.eu"):
        assert valid_address(address), address


def test_pedago_email_must_be_a_single_plain_address(famoco_settings):
    with pytest.raises(RuntimeError, match="PEDAGO_EMAIL"):
        replace(famoco_settings, pedago_email="pedago@x.fr, autre@y.fr").validate()


def test_admin_loads_nothing_from_third_parties(famoco, famoco_settings):
    csp = admin_csp(famoco_settings)
    assert "https://" not in csp and "font-src 'self'" in csp
    styles = famoco.get("/admin/styles.css").text
    assert "@import" not in styles and "googleapis" not in styles
    for name in ("dm-sans-latin-wght-normal.woff2", "manrope-latin-wght-normal.woff2"):
        font = famoco.get(f"/admin/fonts/{name}")
        assert font.status_code == 200 and font.content[:4] == b"wOF2", name
    assert famoco.get("/admin/").headers["content-security-policy"] == csp


def test_cleartext_epitech_url_outside_the_machine_is_flagged(famoco_settings, caplog):
    with caplog.at_level(logging.WARNING):
        replace(famoco_settings, epitech_api_url="http://intra.epitech.example").validate()
    assert "EPITECH_API_URL en http://" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        replace(famoco_settings, epitech_api_url="https://intra.epitech.example").validate()
        replace(famoco_settings, epitech_api_url="http://epitech:8000").validate()  # réseau Docker interne
    assert "EPITECH_API_URL" not in caplog.text


def test_secret_paths_are_redacted_for_logs():
    assert redact_path("/qr/" + "Z" * 43) == "/qr/<jeton masqué>"
    assert redact_path("/attendance-sessions/3") == "/attendance-sessions/3"


def test_a_terminal_only_reads_recent_calls_and_never_correction_reasons(famoco_settings, epitech):
    """Jeton de terminal volé : plus tout l'historique de la salle, et jamais le motif (parfois médical) d'une correction."""
    from datetime import datetime, timedelta, timezone

    from fastapi.testclient import TestClient

    from famoco_api.main import create_app
    from tests.conftest import ADMIN_KEY, bearer, device_headers, epitech_bridge

    clock = {"now": datetime(2026, 10, 5, 5, 30, tzinfo=timezone.utc)}
    with TestClient(create_app(famoco_settings, epitech_bridge(epitech), clock=lambda: clock["now"]),
                    headers=bearer(ADMIN_KEY)) as api:
        device = device_headers(api, 1)
        sid = api.post("/attendance-sessions", json={"famoco_id": 1, "activity_id": 1}, headers=device).json()["id"]
        api.post(f"/attendance-sessions/{sid}/close", headers=device)
        fixed = api.post(f"/attendance-sessions/{sid}/records/2/corrections",
                         json={"status": "justified", "reason": "Certificat médical reçu"})
        assert fixed.status_code == 201
        seen = api.get(f"/attendance-sessions/{sid}", headers=device).json()
        assert all(r["correction"] is None for r in seen["records"]) and "médical" not in str(seen)
        assert any(r["justified"] for r in seen["records"])                    # le statut effectif reste visible
        assert "médical" in api.get(f"/attendance-sessions/{sid}").text        # l'admin voit tout
        clock["now"] += timedelta(hours=27)                       # activité (fin 07:00) terminée depuis plus de 25 h
        assert api.get(f"/attendance-sessions/{sid}", headers=device).status_code == 404
        assert api.get("/attendance-sessions", headers=device).json() == []
        assert api.get(f"/attendance-sessions/{sid}").status_code == 200       # l'historique reste à l'admin
