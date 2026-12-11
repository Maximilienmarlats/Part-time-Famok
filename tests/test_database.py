import sqlite3

import pytest
from fastapi.testclient import TestClient

from common.database import connect
from epitech_api.main import initialize as init_epitech
from famoco_api.config import Settings as FamocoSettings
from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import create_app, initialize as init_famoco
from tests.conftest import ADMIN_KEY, bearer


def test_foreign_keys_and_unique_constraints(epitech_settings, famoco_settings):
    init_epitech(epitech_settings)
    init_famoco(famoco_settings)
    with connect(epitech_settings.db_path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO registrations(student_id, activity_id) VALUES(999,1)")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM rooms WHERE id=1")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO registrations(student_id, activity_id) VALUES(1,1)")
    for path, version in ((epitech_settings.db_path, 3), (famoco_settings.db_path, 11)):  # v6 : QR-code de démarrage
        with connect(path) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert connection.execute("PRAGMA user_version").fetchone()[0] == version


def test_each_service_owns_only_its_database(epitech_settings, famoco_settings):
    init_epitech(epitech_settings)
    init_famoco(famoco_settings)
    assert list(epitech_settings.data_dir.glob("*.sqlite3")) == [epitech_settings.db_path]
    assert list(famoco_settings.data_dir.glob("*.sqlite3")) == [famoco_settings.db_path]


def test_restart_keeps_changes_and_does_not_reseed(make_famoco, epitech):
    with make_famoco() as famoco:
        assert famoco.delete("/famocos/1").status_code == 204
        assert famoco.put("/famocos/2", json={"nom": "Modifié", "room_id": 2}).status_code == 200
    with make_famoco() as famoco:
        assert len(famoco.get("/famocos").json()) == 3
        assert famoco.get("/famocos/2").json()["nom"] == "Modifié"


def test_empty_startup(tmp_path, epitech):
    settings = FamocoSettings(tmp_path / "vide", seed_demo=False, admin_api_keys=(ADMIN_KEY,))
    with TestClient(create_app(settings, HttpEpitechClient("", http=epitech)), headers=bearer(ADMIN_KEY)) as famoco:
        assert famoco.get("/famocos").json() == []
        assert famoco.get("/health").status_code == 200


def test_detect_cross_service_orphan(famoco_settings, make_famoco):
    init_famoco(famoco_settings)
    with connect(famoco_settings.db_path) as connection:
        connection.execute("UPDATE famocos SET room_id=999 WHERE id=1")
    with make_famoco() as famoco:
        assert famoco.get("/famocos/1").status_code == 409
