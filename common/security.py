"""Briques de sécurité techniques partagées par les deux services (aucune règle métier).

- validation des clés d'API au démarrage (refus de démarrer sans clé solide) ;
- comparaison de secrets en temps constant ;
- limitation de débit en mémoire (échecs d'authentification, scans) ;
- middleware ASGI : en-têtes de sécurité et taille maximale des corps de requête.
"""
import contextvars
import json
import hashlib
import hmac
import logging
import re
import threading
import time
import uuid
from collections.abc import Iterable

from fastapi import Request
from starlette.exceptions import HTTPException

audit = logging.getLogger("security.audit")

# Identifiant de la requête en cours : renvoyé au client (X-Request-ID), mis dans chaque erreur et chaque
# ligne d'audit. Permet de relier « le terminal a affiché une erreur » à la ligne exacte du journal.
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
client_ip_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("client_ip", default=None)
_CLIENT_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class _RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


def configure_audit_logging():
    """Journal d'audit sur la sortie d'erreur (récupérée par `docker compose logs`).
    Jamais de secret, de numéro de carte ni de nom d'étudiant dans ces lignes."""
    if not audit.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s AUDIT %(levelname)s rid=%(request_id)s %(message)s"))
        handler.addFilter(_RequestIdFilter())
        audit.addHandler(handler)
        audit.setLevel(logging.INFO)
        audit.propagate = False

_SECRET_PATH = re.compile(r"^/qr/[^/?#]*")  # lien d'un QR-code de démarrage : le jeton est dans le chemin


def redact_path(path: str) -> str:
    """Chemin sans le secret qu'il peut contenir (jeton d'un QR-code), pour les journaux."""
    return _SECRET_PATH.sub("/qr/<jeton masqué>", path or "")


class _RedactAccessLog(logging.Filter):
    def filter(self, record):
        # Format d'uvicorn : '%s - "%s %s HTTP/%s" %d' -> (client, méthode, chemin, version, code).
        if isinstance(record.args, tuple) and len(record.args) >= 3 and isinstance(record.args[2], str):
            record.args = (*record.args[:2], redact_path(record.args[2]), *record.args[3:])
        return True


def redact_access_log():
    """Le journal d'accès d'uvicorn ne contient jamais le jeton d'un QR-code."""
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _RedactAccessLog) for f in access.filters):
        access.addFilter(_RedactAccessLog())


MIN_KEY_LENGTH = 32
MAX_BODY_BYTES = 64 * 1024


# ---------------------------------------------------------------- clés et secrets

def parse_keys(raw: str) -> tuple[str, ...]:
    """« k1, k2 » -> ("k1", "k2"). Plusieurs clés = rotation sans coupure."""
    return tuple(key.strip() for key in raw.split(",") if key.strip())


def validate_keys(name: str, keys: Iterable[str], required: bool = True):
    keys = tuple(keys)
    if required and not keys:
        raise RuntimeError(
            f"{name} est vide : démarrage refusé. Générer une clé avec "
            "`python3 -c \"import secrets; print(secrets.token_urlsafe(32))\"` (voir docs/SECURITE.md)."
        )
    for key in keys:
        if len(key) < MIN_KEY_LENGTH:
            raise RuntimeError(f"{name} : chaque clé doit faire au moins {MIN_KEY_LENGTH} caractères")
        if any(c.isspace() or not c.isprintable() for c in key):
            raise RuntimeError(f"{name} : caractères invalides dans une clé")


def matches_any(candidate: str, keys: Iterable[str]) -> bool:
    """Comparaison en temps constant contre chaque clé, sans sortie anticipée."""
    encoded = candidate.encode()
    found = False
    for key in keys:
        found |= hmac.compare_digest(encoded, key.encode())
    return found


def printable(value: str, limit: int = 200) -> str:
    """Pour les journaux : caractères de contrôle échappés (pas de faux lignes ni de codes terminal)."""
    return "".join(c if c.isprintable() else f"\\x{ord(c):02x}" for c in value[:limit])


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# UNE adresse e-mail, sans nom affiché, sans virgule ni espace : une valeur venue d'une autre API
# (« a@x.fr, b@y.fr ») ne peut jamais ajouter un destinataire. (Les retours à la ligne sont déjà refusés par `email`.)
_ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                      r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


def valid_address(value) -> bool:
    return isinstance(value, str) and len(value) <= 254 and _ADDRESS.fullmatch(value) is not None


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return None


def client_ip(request: Request) -> str:
    # Derrière un proxy inverse, uvicorn remplit request.client depuis X-Forwarded-For
    # uniquement pour les adresses listées dans FORWARDED_ALLOW_IPS.
    return request.client.host if request.client else "inconnu"


# ---------------------------------------------------------------- limitation de débit

class RateLimiter:
    """Fenêtre fixe en mémoire, sûre entre threads. Un processus par service (voir Dockerfile)."""

    def __init__(self, limit: int, window_seconds: float, max_keys: int = 10_000, clock=time.monotonic):
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max_keys
        self.clock = clock
        self._hits: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def _current(self, key: str, now: float) -> int:
        start, count = self._hits.get(key, (now, 0))
        if now - start >= self.window:
            self._hits.pop(key, None)
            return 0
        return count

    def blocked(self, key: str) -> bool:
        with self._lock:
            return self._current(key, self.clock()) >= self.limit

    def hit(self, key: str) -> bool:
        """Compte un événement. Renvoie False si la limite est dépassée."""
        with self._lock:
            now = self.clock()
            count = self._current(key, now)
            if len(self._hits) >= self.max_keys and key not in self._hits:
                self._purge(now)
            start = self._hits.get(key, (now, 0))[0]
            self._hits[key] = (start, count + 1)
            return count + 1 <= self.limit

    def retry_after(self, key: str) -> int:
        with self._lock:
            start = self._hits.get(key, (self.clock(), 0))[0]
            return max(1, int(self.window - (self.clock() - start)) + 1)

    def _purge(self, now: float):
        for key in [k for k, (start, _) in self._hits.items() if now - start >= self.window]:
            del self._hits[key]
        if len(self._hits) >= self.max_keys:  # saturation : on oublie les plus anciennes fenêtres
            for key in sorted(self._hits, key=lambda k: self._hits[k][0])[: len(self._hits) // 2]:
                del self._hits[key]


# ---------------------------------------------------------------- middleware ASGI

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
# Pour les réponses produites hors de la pile de middlewares (erreurs 500 de Starlette).
ERROR_HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                 "Cache-Control": "no-store", "Content-Security-Policy": API_CSP}


class SecurityHeadersMiddleware:
    def __init__(self, app, hsts: bool = False, page_csp: dict[str, str] | None = None):
        self.app = app
        self.hsts = hsts
        self.page_csp = page_csp or {}  # préfixe de chemin -> CSP (ex. /admin)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"server"]
                present = {k.lower() for k, _ in headers}

                def add(name: str, value: str):
                    if name.encode() not in present:
                        headers.append((name.encode(), value.encode()))

                add("x-content-type-options", "nosniff")
                add("x-frame-options", "DENY")
                add("referrer-policy", "no-referrer")
                add("permissions-policy", "camera=(), microphone=(), geolocation=(), payment=()")
                add("cross-origin-opener-policy", "same-origin")
                if self.hsts:
                    add("strict-transport-security", "max-age=31536000; includeSubDomains")
                page = next((csp for prefix, csp in self.page_csp.items() if path.startswith(prefix)), None)
                if page is not None:
                    add("content-security-policy", page)
                else:
                    add("content-security-policy", API_CSP)
                if page is None:
                    add("cache-control", "no-store")  # réponses d'API : jamais en cache (données personnelles, jetons)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


class _BodyTooLarge(HTTPException):
    # HTTPException : FastAPI la laisse passer telle quelle pendant la lecture du corps -> 413 propre.
    def __init__(self):
        super().__init__(413, "Corps de requête trop volumineux")


class BodySizeLimitMiddleware:
    """Refuse (413) tout corps de requête au-delà de max_bytes, annoncé ou envoyé en flux."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    too_big = int(value) > self.max_bytes
                except ValueError:
                    too_big = True
                if too_big:
                    return await self._reject(send)

        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not started:
                await self._reject(send)

    @staticmethod
    async def _reject(send):
        body = json.dumps({"type": "about:blank", "title": "Content Too Large", "status": 413,
                           "detail": "Corps de requête trop volumineux", "request_id": request_id_var.get()}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/problem+json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class RequestIdMiddleware:
    """Identifiant toujours généré par le serveur (unique, non falsifiable dans le journal d'audit). Celui du client,
    s'il est sûr (8-64 caractères [A-Za-z0-9._-]), est renvoyé à part dans X-Client-Request-ID pour corrélation."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope.get("headers", [])).get(b"x-request-id", b"").decode("latin-1")
        rid = uuid.uuid4().hex
        echo = [(b"x-client-request-id", incoming.encode())] if _CLIENT_REQUEST_ID.match(incoming) else []
        token = request_id_var.set(rid)
        # scope["client"] tient déjà compte de X-Forwarded-For pour les proxys de FORWARDED_ALLOW_IPS (uvicorn).
        ip_token = client_ip_var.set(scope["client"][0] if scope.get("client") else None)
        scope.setdefault("state", {})["request_id"] = rid  # lu par le gestionnaire des 500, hors middlewares

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"x-request-id", rid.encode()), *echo]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)
            client_ip_var.reset(ip_token)
