import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from common.api import install_error_handlers
from common.database import connect, migrate
from common.errors import DomainError
from common.docs import DOCS_CSP, install_docs
from common.security import (BodySizeLimitMiddleware, RateLimiter, RequestIdMiddleware, SecurityHeadersMiddleware,
                             configure_audit_logging, redact_access_log)
from famoco_api.audit_log import AuditLog
from famoco_api.live import StreamSlots
from famoco_api.config import PROJECT_ROOT, ROOT, Settings
from famoco_api.epitech_client import EpitechClient, HttpEpitechClient
from famoco_api.absence_alerts import AbsenceAlerts, SmtpMailer
from famoco_api.routes import (alerts_router, attendance_router, audit_router, fleet_router, jobs_router, me_router,
                               options_router, qr_admin_router, qr_router, router, stats_router, supervisor_router)
from famoco_api.jobs import BackgroundJobs
from famoco_api import qr_pages
from famoco_api.qr_start import QrStart
from famoco_api.supervisors import ActivityOptions, Supervisors
from famoco_api.seed import seed_demo


logger = logging.getLogger(__name__)
VERSION = "2.0.0"
DESCRIPTION = """API du service **Famoco** : parc de terminaux, appel d'une activité depuis un terminal FX200, suivi en
direct, statistiques de présence et journal d'audit infalsifiable.

**Trois rôles**, un secret par appelant :

| Rôle | En-tête | Peut |
|---|---|---|
| Admin | `Authorization: Bearer <ADMIN_API_KEY>` | tout lire, gérer le parc et les jetons |
| Auditeur | `Authorization: Bearer <AUDITOR_API_KEY>` | tout lire, rien modifier |
| Terminal | `X-Device-Token: fmc_<id>_<secret>` | lui-même et les appels de **sa salle** ; seul à pouvoir scanner |

Chaque réponse porte un `X-Request-ID` ; les erreurs sont au format `application/problem+json` (RFC 9457) et
rappellent ce même identifiant. Toutes les dates sont en UTC (`Z`)."""
TAGS = [
    {"name": "Identité", "description": "Vérifier un secret et le périmètre qu'il donne."},
    {"name": "Parc de terminaux", "description": "Terminaux Famoco, salle d'affectation, jetons, présence en ligne."},
    {"name": "Appel", "description": "Démarrer, scanner, terminer, suivre en direct, exporter. Les actions d'appel sont "
                                     "réservées aux terminaux."},
    {"name": "Statistiques", "description": "Taux de présence par période, salle, appel ; étudiants les plus absents."},
    {"name": "Journal d'audit", "description": "Événements de sécurité en ajout seul, chaînés par HMAC-SHA256."},
    {"name": "Système", "description": "Sonde de santé publique, sans données."},
]


def initialize(settings: Settings):
    migrate(settings.db_path, ROOT / "database")
    if settings.seed_demo:
        seed_demo(settings)


def admin_csp(settings: Settings) -> str:
    # Polices auto-hébergées (admin/fonts) : plus aucun tiers (Google Fonts) dans la page qui détient la clé admin.
    connect_src = " ".join(filter(None, ("'self'", settings.admin_epitech_origin)))
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
            f"img-src 'self' data:; connect-src {connect_src}; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def create_app(settings: Settings | None = None, epitech: EpitechClient | None = None, clock=None, mailer=None):
    """`mailer` : objet avec send(to, subject, body, reply_to) ; par défaut SMTP si SMTP_HOST est défini (tests : faux)."""
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(application):
        configure_audit_logging()
        redact_access_log()  # le jeton d'un QR-code (/qr/<jeton>) n'apparaît jamais dans les journaux d'accès
        settings.validate()  # pas de clé d'administration solide -> le serveur ne démarre pas
        initialize(settings)
        client = epitech or HttpEpitechClient(settings.epitech_api_url, settings.epitech_timeout,
                                              api_key=settings.epitech_api_key)
        application.state.epitech = client
        smtp = mailer or (SmtpMailer(settings) if settings.smtp_host else None)
        application.state.alerts = AbsenceAlerts(settings, client, smtp, application.state.audit_log, clock)
        application.state.qr_start = QrStart(settings, client, smtp, application.state.audit_log, clock)
        application.state.activity_options = ActivityOptions(settings, client, application.state.audit_log)
        jobs = BackgroundJobs(application.state, settings.jobs_interval_seconds) if settings.jobs_interval_seconds else None
        if jobs:
            jobs.start()
        try:
            yield
        finally:
            if jobs:
                jobs.stop()
            client.close()

    docs = settings.api_docs
    application = FastAPI(title="Famoco", version=VERSION, lifespan=lifespan, summary="Appel en salle par carte étudiante",
                          docs_url=None, redoc_url=None, openapi_url="/openapi.json" if docs else None,
                          description=DESCRIPTION, openapi_tags=TAGS, swagger_ui_parameters=None,
                          license_info={"name": "Projet EPITECH — usage interne"})
    application.state.settings = settings
    application.state.audit_log = AuditLog(settings.db_path, settings.audit_key)
    application.state.live_slots = StreamSlots(settings.live_streams_per_client, settings.live_streams_total)
    application.state.ip_changes = RateLimiter(1, 60)  # changements d'IP d'un terminal pris en compte : 1 / min
    application.state.clock = clock  # injectable par les tests
    application.state.auth_failures = RateLimiter(settings.auth_failures_per_window, settings.auth_failure_window_seconds)
    application.state.scan_rate = RateLimiter(settings.scans_per_minute, 60)
    application.state.supervisors = Supervisors(settings, application.state.audit_log)
    application.state.badge_failures = RateLimiter(5, 300)  # badges encadrant refusés : 5 par terminal / 5 min
    install_error_handlers(application)

    # Ordre : le dernier ajouté est le plus externe.
    application.add_middleware(BodySizeLimitMiddleware)
    if settings.allowed_hosts:
        # localhost reste accepté : la sonde de santé du conteneur appelle http://127.0.0.1:8000/health.
        hosts = list(dict.fromkeys((*settings.allowed_hosts, "127.0.0.1", "localhost")))
        application.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    application.add_middleware(SecurityHeadersMiddleware, hsts=settings.hsts,
                               page_csp={"/admin": admin_csp(settings), "/docs": DOCS_CSP, "/qr/": qr_pages.CSP})
    application.add_middleware(RequestIdMiddleware)  # le plus externe : l'identifiant couvre aussi 413, 400, 500

    health_cache = {"at": -1e9, "error": None}

    @application.get("/health", tags=["Système"])
    def health():
        """Public (sonde Docker / supervision). Ne renvoie aucune donnée ni détail de configuration.
        La vérification d'EPITECH est mise en cache 10 s : un anonyme ne peut pas en faire un amplificateur."""
        with connect(settings.db_path) as connection:
            connection.execute("SELECT id FROM famocos LIMIT 1").fetchone()
        now = time.monotonic()
        if now - health_cache["at"] > 10:
            try:
                application.state.epitech.check()
                health_cache["error"] = None
            except DomainError as error:
                logger.warning("health : %s", error.detail)  # le détail reste dans les journaux
                health_cache["error"] = error.status
            health_cache["at"] = now
        if health_cache["error"]:
            raise DomainError(health_cache["error"], "API EPITECH indisponible")
        return {"status": "ok", "service": "famoco", "epitech": "ok"}

    application.include_router(me_router)
    application.include_router(router)
    application.include_router(attendance_router)
    application.include_router(stats_router)
    application.include_router(audit_router)
    application.include_router(alerts_router)
    application.include_router(fleet_router)
    application.include_router(supervisor_router)
    application.include_router(options_router)
    application.include_router(jobs_router)
    application.include_router(qr_admin_router)
    application.include_router(qr_router)  # page publique du téléphone (hors OpenAPI)
    if docs:
        install_docs(application, service="famoco", title="Famoco", version=VERSION,
                     tagline="Parc de terminaux FX200 et appel en salle par carte étudiante. Les salles, activités "
                             "et inscriptions viennent de l'API EPITECH, en lecture seule.",
                     links=[("Administration", "/admin/"), ("openapi.json", "/openapi.json"), ("État", "/health")],
                     identity_url="/me",
                     steps=["<strong>Authorize</strong> → champ <em>Bearer</em> : la valeur <code>ADMIN_API_KEY</code> du "
                            "<code>.env</code>. Le badge en haut à droite confirme le rôle.",
                            "Pour jouer un terminal : <code>POST /famocos/1/device-token</code>, puis coller "
                            "<code>token</code> dans le champ <em>DeviceToken</em>.",
                            "Démarrer un appel, scanner <code>DEMO-CARD-001</code>, suivre en direct avec "
                            "<code>/events?max_seconds=5</code>, terminer, exporter en CSV."])

    # Déclarée avant le montage de /admin pour ne pas être masquée par les fichiers statiques.
    # Publique : ne contient aucun secret, seulement l'URL d'EPITECH vue par le navigateur (et si le QR-code est actif).
    @application.get("/admin/config.json", include_in_schema=False)
    def admin_config():
        return {"epitechUrl": settings.admin_epitech_url, "qrStart": settings.qr_start_required}

    # Les fichiers de l'admin sont publics (aucune donnée) ; toutes les données passent par l'API authentifiée.
    application.mount("/admin", StaticFiles(directory=PROJECT_ROOT / "admin", html=True), name="admin")

    @application.get("/", include_in_schema=False)
    def admin_home():
        return RedirectResponse(url="/admin/")

    return application


app = create_app()
