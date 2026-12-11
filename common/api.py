import logging
import sqlite3
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints
from starlette.exceptions import HTTPException as StarletteHTTPException

from common.errors import DomainError
from common.security import ERROR_HEADERS, redact_path, request_id_var

logger = logging.getLogger(__name__)

# Plus grand entier qu'accepte SQLite : au-delà, sqlite3 lève OverflowError (500). Refusé dès la validation (422).
MAX_SQL_INTEGER = 2**63 - 1
PositiveId = Annotated[int, Field(gt=0, le=MAX_SQL_INTEGER)]
# Pas de caractères de contrôle (retours à la ligne, NUL…) : évite l'injection dans les journaux et les exports.
NO_CONTROL = r"^[^\x00-\x1f\x7f]+$"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=NO_CONTROL)]
Limit = Annotated[int, Query(ge=1, le=500, description="Taille de page (1–500)")]
Offset = Annotated[int, Query(ge=0, le=MAX_SQL_INTEGER, description="Nombre d'éléments à sauter")]

# Dates reçues : avec fuseau ET entre 2000 et 2100 une fois ramenées en UTC. Sans cette borne, « an 1 +05:00 » ou
# « 9999-12-31 -05:00 » sortent de la plage de Python à la conversion en UTC (OverflowError -> 500).
DATE_MIN = datetime(2000, 1, 1, tzinfo=timezone.utc)
DATE_MAX = datetime(2100, 1, 1, tzinfo=timezone.utc)


def _bounded(value: datetime) -> datetime:
    try:
        utc = value.astimezone(timezone.utc)
    except OverflowError:
        utc = None
    if utc is None or not DATE_MIN <= utc < DATE_MAX:
        raise ValueError("date hors de la plage acceptée (années 2000 à 2099)")
    return value


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_bounded)]

UTC_MIN = datetime.min.replace(tzinfo=timezone.utc)
UTC_MAX = datetime.max.replace(tzinfo=timezone.utc)


def _utc_without_overflow(value: datetime) -> datetime:
    try:
        return value.astimezone(timezone.utc)
    except OverflowError:  # an 1 avec un fuseau positif, 9999-12-31 avec un fuseau négatif
        return UTC_MIN if value.year == 1 else UTC_MAX


# Heure lue par un TERMINAL (scan hors ligne) : jamais refusée. Une horloge remise à zéro (batterie vidée : 1970 ;
# bug GPS : 19 ans en arrière) ne doit pas faire perdre une présence : l'app jette un scan refusé en 422. La valeur est
# ramenée en UTC sans débordement ; le service la borne ensuite entre l'ouverture de l'appel et maintenant.
TerminalDatetime = Annotated[AwareDatetime, AfterValidator(_utc_without_overflow)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Problem(BaseModel):
    """Erreur au format RFC 9457 (`application/problem+json`). `detail` reste le message à afficher."""
    type: str = "about:blank"
    title: str
    status: int
    detail: str | list
    instance: str
    request_id: str

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "type": "about:blank", "title": "Unauthorized", "status": 401, "detail": "Identifiants invalides",
        "instance": "/famocos", "request_id": "3f2b9c0e8a1d4e6f9b7c5a3d1e0f2a4b"}]})


def current_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request_id_var.get()


def problem(request: Request, status: int, detail, headers: dict | None = None) -> JSONResponse:
    """Champ `detail` identique à l'ancien format : l'app Android et l'admin continuent de l'afficher tel quel."""
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    body = {"type": "about:blank", "title": title, "status": status, "detail": detail,
            "instance": request.url.path, "request_id": current_request_id(request)}
    return JSONResponse(status_code=status, content=jsonable_encoder(body), headers=headers,
                        media_type="application/problem+json")


PROBLEM_RESPONSES = {code: {"model": Problem, "content": {"application/problem+json": {}}, "description": text}
                     for code, text in {401: "Authentification requise ou invalide",
                                        403: "Hors du périmètre de l'appelant",
                                        429: "Trop de requêtes (voir `Retry-After`)"}.items()}


def install_error_handlers(application: FastAPI):
    @application.exception_handler(DomainError)
    async def domain_error(request: Request, error: DomainError):
        return problem(request, error.status, error.detail, error.headers)

    @application.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        detail = error.detail if isinstance(error.detail, str) else HTTPStatus(error.status_code).phrase
        return problem(request, error.status_code, detail, getattr(error, "headers", None))

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        # Même liste `detail` que FastAPI (champ, message) ; les valeurs saisies ne sont pas renvoyées.
        items = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")} for e in error.errors()]
        return problem(request, 422, items)

    @application.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(request: Request, error: sqlite3.IntegrityError):
        return problem(request, 409, "Conflit : valeur unique déjà utilisée ou relation invalide")

    @application.exception_handler(sqlite3.OperationalError)
    async def database_error(request: Request, error: sqlite3.OperationalError):
        logger.exception("Erreur SQLite", exc_info=error)
        return problem(request, 503, "Base de données temporairement indisponible")

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception):
        # Jamais de trace ni de message interne côté client.
        logger.exception("Erreur inattendue sur %s %s", request.method, redact_path(request.url.path), exc_info=error)
        # Ce gestionnaire tourne hors des middlewares : les en-têtes de sécurité sont ajoutés ici.
        return problem(request, 500, "Erreur interne du serveur",
                       headers={**ERROR_HEADERS, "X-Request-ID": current_request_id(request)})
