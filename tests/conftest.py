import pytest
from fastapi.testclient import TestClient

from epitech_api.config import Settings as EpitechSettings
from epitech_api.main import create_app as create_epitech
from famoco_api.config import Settings as FamocoSettings
from famoco_api.epitech_client import HttpEpitechClient
from famoco_api.main import create_app as create_famoco

# Clés de test uniquement (≥ 32 caractères, comme exigé au démarrage).
ADMIN_KEY = "test-admin-key-0123456789abcdefghijklmnop"
EPITECH_ADMIN_KEY = "test-epitech-admin-key-0123456789abcdefgh"
EPITECH_READONLY_KEY = "test-epitech-readonly-key-0123456789abcdef"


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def epitech_settings(tmp_path):
    return EpitechSettings(tmp_path / "epitech", api_keys=(EPITECH_ADMIN_KEY,), readonly_api_keys=(EPITECH_READONLY_KEY,))


@pytest.fixture
def famoco_settings(tmp_path):
    return FamocoSettings(tmp_path / "famoco", epitech_public_url="http://localhost:8001",
                          admin_api_keys=(ADMIN_KEY,), epitech_api_key=EPITECH_READONLY_KEY)


@pytest.fixture
def epitech(epitech_settings):
    """Client HTTP de l'API EPITECH fictive, authentifié avec la clé complète (lecture + écriture)."""
    with TestClient(create_epitech(epitech_settings), headers=bearer(EPITECH_ADMIN_KEY)) as instance:
        yield instance


def epitech_bridge(epitech):
    """Ce que Famoco utilise : HTTP vers l'app EPITECH en mémoire, avec la clé LECTURE SEULE."""
    return HttpEpitechClient("", http=epitech, api_key=EPITECH_READONLY_KEY)


@pytest.fixture
def make_famoco(famoco_settings, epitech):
    """Construit le service Famoco (client admin) branché en HTTP sur l'API EPITECH fictive."""
    def build(settings=None, authenticated=True, **kwargs):
        headers = bearer(ADMIN_KEY) if authenticated else {}
        return TestClient(create_famoco(settings or famoco_settings, epitech_bridge(epitech), **kwargs), headers=headers)
    return build


@pytest.fixture
def famoco(make_famoco):
    with make_famoco() as instance:
        yield instance


def device_headers(client, famoco_id):
    """Émet (via l'admin) le jeton du terminal et renvoie l'en-tête à utiliser, comme l'app Android."""
    response = client.post(f"/famocos/{famoco_id}/device-token", headers=bearer(ADMIN_KEY))
    assert response.status_code == 201, response.text
    return {"Authorization": "", "X-Device-Token": response.json()["token"]}
