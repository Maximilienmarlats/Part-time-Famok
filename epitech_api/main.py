from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from common.api import install_error_handlers
from common.database import connect, migrate
from common.docs import DOCS_CSP, install_docs
from common.security import (BodySizeLimitMiddleware, RateLimiter, RequestIdMiddleware, SecurityHeadersMiddleware,
                             configure_audit_logging)
from epitech_api.auth import require_api_key
from epitech_api.config import ROOT, Settings
from epitech_api.routes import router
from epitech_api.seed import seed_demo


def initialize(settings: Settings):
    migrate(settings.db_path, ROOT / "database")
    if settings.seed_demo:
        seed_demo(settings)


def create_app(settings: Settings | None = None):
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(application):
        configure_audit_logging()
        settings.validate()  # pas de clé solide -> le serveur ne démarre pas
        initialize(settings)
        yield

    docs = settings.api_docs
    application = FastAPI(title="{EPITECH.} fictif", version="2.0.0", lifespan=lifespan,
                          docs_url=None, redoc_url=None, openapi_url="/openapi.json" if docs else None,
                          openapi_tags=[{"name": "EPITECH fictif", "description": "Salles, étudiants, activités, inscriptions. "
                                         "Données inventées, pour le développement uniquement."},
                                        {"name": "Système", "description": "Sonde de santé publique."}],
                          description="Simulation locale de l'API EPITECH, données inventées. Aucun lien avec un service officiel."
                                      "\n\n**Authentification** : `Authorization: Bearer <clé>` sur toutes les routes sauf `/health`.")
    application.state.settings = settings
    application.state.auth_failures = RateLimiter(settings.auth_failures_per_window, settings.auth_failure_window_seconds)
    install_error_handlers(application)
    application.add_middleware(BodySizeLimitMiddleware)
    application.add_middleware(SecurityHeadersMiddleware, page_csp={"/docs": DOCS_CSP})
    application.add_middleware(RequestIdMiddleware)
    if settings.cors_origins:
        # Uniquement pour l'admin de démonstration, servie par le service Famoco sur une autre origine.
        # Plus externe que les en-têtes de sécurité : les réponses préliminaires (OPTIONS) sont traitées ici.
        application.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=False,
                                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization"], expose_headers=["X-Request-ID"],
                                   max_age=600)

    @application.get("/health", tags=["Système"])
    def health():
        with connect(settings.db_path) as connection:
            connection.execute("SELECT id FROM rooms LIMIT 1").fetchone()
        return {"status": "ok", "service": "epitech-fictif"}

    application.include_router(router, dependencies=[Depends(require_api_key)],
                               responses={401: {"description": "Authentification requise"},
                                          403: {"description": "Clé en lecture seule"}, 429: {"description": "Trop de tentatives"}})
    if docs:
        install_docs(application, service="epitech", title="EPITECH fictif", version="2.0.0",
                     tagline="Simulation locale de l'API EPITECH : salles, étudiants, activités et inscriptions. "
                             "Données inventées, aucun lien avec un service officiel.",
                     links=[("openapi.json", "/openapi.json"), ("État", "/health")],
                     check_url="/rooms?limit=1",
                     steps=["<strong>Authorize</strong> → <em>Bearer</em> : <code>ADMIN_API_KEY</code> (lecture et écriture) "
                            "ou <code>EPITECH_API_KEY</code> (lecture seule).",
                            "Créer une activité <strong>en ce moment</strong> avec <code>POST /activities</code>.",
                            "Y inscrire des étudiants avec <code>POST /registrations</code>, puis faire l'appel côté Famoco."])
    return application


app = create_app()
