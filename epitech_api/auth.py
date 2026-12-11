"""Authentification de l'API EPITECH fictive : `Authorization: Bearer <clé>`.

- clé de API_KEYS : lecture et écriture (administration du jeu de données fictif) ;
- clé de READONLY_API_KEYS : lecture seule (GET) — c'est ce dont le service Famoco a besoin.
"""
from fastapi import Request, Security
from fastapi.security import HTTPBearer

from common.errors import DomainError
from common.security import audit, bearer_token, client_ip, matches_any, printable

_scheme = HTTPBearer(auto_error=False, scheme_name="Bearer", description="Clé d'API EPITECH (fictive)")
READ_METHODS = {"GET", "HEAD"}


def require_api_key(request: Request, _=Security(_scheme)):
    settings = request.app.state.settings
    limiter = request.app.state.auth_failures
    ip = client_ip(request)
    token = bearer_token(request)
    if token is None:
        raise DomainError(401, "Authentification requise", headers={"WWW-Authenticate": "Bearer"})
    full = matches_any(token, settings.api_keys)
    readonly = matches_any(token, settings.readonly_api_keys)
    if not (full or readonly):
        # Un secret valide passe toujours ; seuls les échecs sont comptés, puis 429 au-delà du seuil.
        allowed = limiter.hit(ip)
        audit.warning("authentification refusée ip=%s %s %s", ip, request.method, printable(request.url.path))
        if not allowed:
            raise DomainError(429, "Trop de tentatives d'authentification. Réessayez plus tard.",
                              headers={"Retry-After": str(limiter.retry_after(ip))})
        raise DomainError(401, "Identifiants invalides", headers={"WWW-Authenticate": "Bearer"})
    if not full and request.method not in READ_METHODS:
        raise DomainError(403, "Clé en lecture seule : écriture refusée")
