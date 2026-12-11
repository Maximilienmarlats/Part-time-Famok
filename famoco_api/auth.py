"""Authentification et autorisation du service Famoco.

Trois rôles :

- **admin** : clé `ADMIN_API_KEYS`, `Authorization: Bearer <clé>`. Gère le parc et les jetons, lit tout.
- **auditor** : clé `AUDITOR_API_KEYS`, même en-tête. Lit tout (appels, exports, statistiques, journal d'audit),
  ne modifie rien. Pour la scolarité, un contrôle, un tableau de bord.
- **device** : un jeton **par Famoco**, `fmc_<id>_<secret>`, en-tête `X-Device-Token` (ou `Authorization: Bearer`).
  Seule l'empreinte SHA-256 est en base. Un terminal n'agit que sur lui-même et sur les appels de **sa salle**.

Échecs : 401 (pas ou mauvais secret), 403 (authentifié mais hors périmètre), 429 (trop d'échecs depuis une IP).
"""
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader, HTTPBearer

from common.database import connect
from common.errors import DomainError
from common.security import RateLimiter, bearer_token, client_ip, matches_any, printable, sha256_hex

TOKEN_PREFIX = "fmc"
TOKEN_PATTERN = re.compile(r"^fmc_([1-9][0-9]{0,9})_([A-Za-z0-9_-]{43})$")
PRESENCE_EVERY = timedelta(seconds=60)

# Déclarés pour que Swagger (/docs) affiche le bouton « Authorize ». La vérification réelle est faite ci-dessous.
_bearer_scheme = HTTPBearer(auto_error=False, scheme_name="Bearer",
                            description="Clé d'administration ou d'auditeur (`ADMIN_API_KEY` du `.env`).")
_device_scheme = APIKeyHeader(name="X-Device-Token", auto_error=False, scheme_name="DeviceToken",
                              description="Jeton d'un terminal : `fmc_<id>_<secret>`, émis par `POST /famocos/{id}/device-token`.")


@dataclass(frozen=True)
class Principal:
    role: Literal["admin", "auditor", "device"]
    famoco_id: int | None = None
    room_id: int | None = None
    token_hash: str | None = field(default=None, repr=False, compare=False)  # terminal : pour revalider un flux long

    @property
    def is_admin(self) -> bool:
        """Peut modifier (parc, jetons)."""
        return self.role == "admin"

    @property
    def is_staff(self) -> bool:
        """Admin ou auditeur : lit tout, sans limite de salle."""
        return self.role in ("admin", "auditor")

    def label(self) -> str:
        return self.role if self.is_staff else f"famoco:{self.famoco_id}"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_text(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------- jetons terminal

def new_device_token(famoco_id: int) -> str:
    return f"{TOKEN_PREFIX}_{famoco_id}_{secrets.token_urlsafe(32)}"


def issue_device_token(db_path, famoco_id: int, audit_log=None, actor: str = "admin", ip: str | None = None) -> dict | None:
    """Émet (ou remplace) le jeton d'un Famoco. L'ancien cesse immédiatement de fonctionner.
    Renvoie le jeton en clair — c'est la seule fois où il existe hors du terminal — ou None si le Famoco n'existe pas."""
    token = new_device_token(famoco_id)
    issued_at = _utc_text(_utc_now())
    with connect(db_path) as connection:
        changed = connection.execute(
            "UPDATE famocos SET device_token_hash = ?, device_token_issued_at = ? WHERE id = ?",
            (sha256_hex(token), issued_at, famoco_id)).rowcount
    if not changed:
        return None
    if audit_log:
        audit_log.record("device_token.issued", actor, f"famoco:{famoco_id}", ip)
    return {"famoco_id": famoco_id, "token": token, "issued_at": issued_at}


def revoke_device_token(db_path, famoco_id: int, audit_log=None, actor: str = "admin", ip: str | None = None) -> bool:
    with connect(db_path) as connection:
        exists = connection.execute("SELECT 1 FROM famocos WHERE id = ?", (famoco_id,)).fetchone()
        connection.execute("UPDATE famocos SET device_token_hash = NULL, device_token_issued_at = NULL WHERE id = ?",
                           (famoco_id,))
    if exists and audit_log:
        audit_log.record("device_token.revoked", actor, f"famoco:{famoco_id}", ip)
    return exists is not None


def _device_principal(db_path, token: str, ip: str, audit_log=None, ip_changes: RateLimiter | None = None) -> Principal | None:
    match = TOKEN_PATTERN.match(token)
    if not match:
        return None
    with connect(db_path) as connection:
        row = connection.execute("SELECT id, room_id, device_token_hash, last_seen_at, last_seen_ip FROM famocos WHERE id = ?",
                                 (int(match.group(1)),)).fetchone()
    expected = row["device_token_hash"] if row and row["device_token_hash"] else "0" * 64
    valid = secrets.compare_digest(sha256_hex(token), expected)  # même coût que le Famoco existe ou non
    if not valid or row is None or row["device_token_hash"] is None:
        return None
    _note_presence(db_path, row, ip, audit_log, ip_changes)
    return Principal("device", famoco_id=row["id"], room_id=row["room_id"], token_hash=row["device_token_hash"])


def device_still_valid(db_path, principal: Principal) -> bool:
    """Pour les flux longs : le terminal a-t-il toujours ce jeton, et toujours cette salle ?
    (révocation, renouvellement, déplacement ou suppression -> False)."""
    if principal.is_staff:
        return True
    with connect(db_path) as connection:
        row = connection.execute("SELECT room_id, device_token_hash FROM famocos WHERE id = ?", (principal.famoco_id,)).fetchone()
    return (row is not None and row["room_id"] == principal.room_id and row["device_token_hash"] is not None
            and secrets.compare_digest(row["device_token_hash"], principal.token_hash or ""))


def _note_presence(db_path, row, ip: str, audit_log, ip_changes: RateLimiter | None):
    """« Vu à » du terminal, au plus une écriture par minute. Un changement d'adresse IP est audité :
    un jeton utilisé depuis un autre appareil se repère ainsi. Au plus UN changement d'IP pris en compte par
    terminal et par minute : un jeton alterné entre deux machines ne peut pas remplir le journal (en ajout seul)."""
    now = _utc_now()
    last = datetime.fromisoformat(row["last_seen_at"].replace("Z", "+00:00")) if row["last_seen_at"] else None
    ip_changed = row["last_seen_ip"] is not None and row["last_seen_ip"] != ip
    if ip_changed and ip_changes is not None and not ip_changes.hit(f"famoco:{row['id']}"):
        ip_changed = False
    if last is not None and now - last < PRESENCE_EVERY and not ip_changed:
        return
    with connect(db_path) as connection:
        connection.execute("UPDATE famocos SET last_seen_at = ?, last_seen_ip = ? WHERE id = ?",
                           (_utc_text(now), ip[:64], row["id"]))
    if ip_changed and audit_log:
        audit_log.record("device.ip_changed", f"famoco:{row['id']}", f"famoco:{row['id']}", ip,
                         {"previous_ip": row["last_seen_ip"]})


# ---------------------------------------------------------------- dépendance FastAPI

def _unauthorized(detail: str):
    return DomainError(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _resolve(request: Request) -> Principal:
    """Identifie l'appelant. Si `X-Device-Token` est présent, c'est lui qui compte et `Authorization` est ignoré :
    le jeton terminal est le moins privilégié, donc envoyer deux secrets ne peut jamais élever les droits
    (cas de Swagger quand on a rempli les deux cadenas)."""
    state = request.app.state
    settings = state.settings
    limiter: RateLimiter = state.auth_failures
    audit_log = getattr(state, "audit_log", None)
    ip = client_ip(request)
    device_header = request.headers.get("x-device-token", "").strip()
    secret = device_header or bearer_token(request)
    if not secret:
        principal, reason = None, "absent"
    elif secret.startswith(TOKEN_PREFIX + "_"):
        principal, reason = (_device_principal(settings.db_path, secret, ip, audit_log, getattr(state, "ip_changes", None)),
                             "jeton terminal invalide")
    elif not device_header and matches_any(secret, settings.admin_api_keys):
        principal, reason = Principal("admin"), ""
    elif not device_header and matches_any(secret, settings.auditor_api_keys):
        principal, reason = Principal("auditor"), ""
    else:  # y compris une clé admin glissée dans X-Device-Token
        principal, reason = None, "clé invalide"

    if principal is None:
        if reason == "absent":  # une requête sans secret n'est pas une tentative de deviner un secret
            raise _unauthorized("Authentification requise")
        # Un secret valide passe toujours (sinon 20 essais d'un inconnu derrière le même NAT que les
        # terminaux les bloqueraient tous). Les échecs, eux, sont comptés ; au-delà du seuil : 429.
        allowed = limiter.hit(ip)
        if audit_log:
            audit_log.record("auth.failed" if allowed else "auth.locked", "anonyme", None, ip,
                             {"reason": reason, "method": request.method, "path": printable(request.url.path, 120)},
                             noisy=True)
        if not allowed:
            raise DomainError(429, "Trop de tentatives d'authentification. Réessayez plus tard.",
                              headers={"Retry-After": str(limiter.retry_after(ip))})
        raise _unauthorized("Identifiants invalides")
    request.state.principal = principal
    return principal


# Dépendances qui ne diffèrent que par les schémas déclarés dans OpenAPI : Swagger n'envoie ainsi
# que le secret attendu par chaque route.

def authenticate(request: Request, _bearer=Security(_bearer_scheme), _device=Security(_device_scheme)) -> Principal:
    """N'importe quel rôle (lectures communes, /me)."""
    return _resolve(request)


def require_staff(request: Request, _bearer=Security(_bearer_scheme)) -> Principal:
    principal = _resolve(request)
    if not principal.is_staff:
        raise DomainError(403, "Action réservée à l'administration")
    return principal


def require_admin(request: Request, _bearer=Security(_bearer_scheme)) -> Principal:
    principal = _resolve(request)
    if principal.role == "auditor":
        raise DomainError(403, "Clé d'auditeur : lecture seule")
    if not principal.is_admin:
        raise DomainError(403, "Action réservée à l'administration")
    return principal


def require_device(request: Request, _device=Security(_device_scheme)) -> Principal:
    principal = _resolve(request)
    if principal.is_staff:
        raise DomainError(403, "Action réservée aux terminaux Famoco (jeton terminal requis)")
    return principal


Authenticated = Annotated[Principal, Depends(authenticate)]
Staff = Annotated[Principal, Depends(require_staff)]
Admin = Annotated[Principal, Depends(require_admin)]
Device = Annotated[Principal, Depends(require_device)]


def ensure_self_or_staff(principal: Principal, famoco_id: int):
    if not principal.is_staff and principal.famoco_id != famoco_id:
        raise DomainError(403, "Ce terminal ne peut agir que pour lui-même")


def room_scope(principal: Principal) -> int | None:
    """Salle à laquelle limiter les lectures : aucune pour l'administration, celle du terminal sinon."""
    return None if principal.is_staff else principal.room_id
