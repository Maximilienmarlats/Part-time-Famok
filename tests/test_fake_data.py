"""Jeu de données fictif (scripts/fake_data.py), rejoué de bout en bout sur les deux API en mémoire, à date fixe.

Jeudi 19/11/2026 à 14:30 (La Réunion) : les cours de 13:30 des Tek1 et Tek2 sont en cours, celui des Tek3 est à 15:45.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from common.database import connect
from epitech_api.config import Settings as EpitechSettings
from epitech_api.main import create_app as create_epitech
from famoco_api import fleet
from famoco_api.config import Settings as FamocoSettings
from scripts.fake_data import Epitech, SeedRefused, populate
from tests.conftest import ADMIN_KEY, EPITECH_ADMIN_KEY, EPITECH_READONLY_KEY, bearer, epitech_bridge

AUDIT_KEY = "test-audit-hmac-key-0123456789abcdefghijk"
NOW = datetime(2026, 11, 19, 10, 30, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    """Rempli UNE fois pour tout le module (une quinzaine de secondes) ; les tests ne font que lire."""
    root = tmp_path_factory.mktemp("fake-data")
    epitech_settings = EpitechSettings(root / "epitech", api_keys=(EPITECH_ADMIN_KEY,),
                                       readonly_api_keys=(EPITECH_READONLY_KEY,))
    settings = FamocoSettings(root / "famoco", admin_api_keys=(ADMIN_KEY,), epitech_api_key=EPITECH_READONLY_KEY,
                              audit_key=AUDIT_KEY, min_app_version="0.4.0")
    with TestClient(create_epitech(epitech_settings), headers=bearer(EPITECH_ADMIN_KEY)) as epitech:
        report = populate(settings, epitech_bridge(epitech), Epitech(http=epitech), NOW)
        yield settings, report, epitech


def test_fake_data_is_coherent(seeded):
    settings, report, epitech = seeded
    assert report["refused"] == []  # toutes les actions rejouées sont acceptées par le service
    assert report["audit"]["valid"] and report["audit"]["keyed"]  # journal intact, chaîne HMAC
    counts = report["counts"]
    assert counts["terminaux"] == 8 and counts["appel(s) en cours"] == 2 and counts["récaps du parc"] == 5
    assert counts["appel(s) terminé(s)"] > 90 and counts["corrections"] > 20 and counts["alertes d'absences"] > 5
    assert len(epitech.get("/students", params={"limit": 500}).json()) == 52
    with connect(settings.db_path) as connection:
        sessions = connection.execute("SELECT started_at, activity_starts_at, activity_ends_at, status, ended_at "
                                      "FROM attendance_sessions").fetchall()
        pending_after_close = connection.execute(
            "SELECT COUNT(*) FROM attendance_records r JOIN attendance_sessions s ON s.id = r.session_id "
            "WHERE s.status = 'closed' AND r.status = 'pending'").fetchone()[0]
        statuses = {row[0] for row in connection.execute("SELECT DISTINCT status FROM absence_alerts")}
    parse = datetime.fromisoformat
    for started, starts, ends, status, ended in sessions:  # chaque appel ouvert dans la fenêtre de son activité
        assert parse(starts) - timedelta(minutes=15) <= parse(started) < parse(ends)
        assert (status == "open") == (ended is None) and (ended is None or parse(ended) <= NOW)
    assert pending_after_close == 0
    assert statuses <= {"sent", "skipped"}  # e-mails simulés ; « skipped » : étudiant sans adresse


def test_fake_fleet_tells_a_consistent_story(seeded):
    settings, _, epitech = seeded
    health = fleet.health(settings, epitech_bridge(epitech), clock=lambda: NOW)
    issues = {t["id"]: {i["code"] for i in t["issues"]} for t in health["terminals"]}
    assert issues[3] == {"nfc_off"} and issues[4] == {"outdated_app"} and issues[5] == {"silent"}
    assert "battery_critical" in issues[7] and issues[8] == {"no_token"} and not issues[1] and not issues[6]


def test_fake_data_runs_only_once(seeded):
    settings, _, epitech = seeded
    with pytest.raises(SeedRefused):
        populate(settings, epitech_bridge(epitech), Epitech(http=epitech), NOW)
