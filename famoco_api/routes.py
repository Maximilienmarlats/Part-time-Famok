"""Routes HTTP du service Famoco. Chaque route déclare explicitement qui peut l'appeler.

| Route                                        | admin | auditeur | terminal                          |
|----------------------------------------------|-------|----------|-----------------------------------|
| GET /me                                      | oui   | oui      | oui                               |
| GET /famocos                                 | oui   | oui      | non                               |
| POST /famocos, PUT/DELETE /famocos/{id}      | oui   | non      | non                               |
| POST/DELETE /famocos/{id}/device-token       | oui   | non      | non                               |
| GET /famocos/{id}, /{id}/activities          | oui   | oui      | seulement son propre id           |
| POST /attendance-sessions                    | non   | non      | pour lui-même                     |
| GET /attendance-sessions[/{id}][/events]     | oui   | oui      | appels de sa salle                |
| GET /attendance-sessions/{id}/export.csv     | oui   | oui      | non                               |
| POST /attendance-sessions/{id}/scan, /close  | non   | non      | appels de sa salle                |
| POST …/{id}/records/{student_id}/corrections | oui   | non      | non                               |
| GET /attendance-sessions/{id}/corrections    | oui   | oui      | non                               |
| GET /stats/overview, /audit-events[/verify]  | oui   | oui      | non                               |
| GET /absence-alerts[/{id}/preview]           | oui   | oui      | non                               |
| POST /absence-alerts/dispatch                | oui   | non      | non                               |
| POST …/{id}/manual, …/{id}/exit-scan         | non   | non      | appels de sa salle                |
| POST /famocos/{id}/heartbeat                 | non   | non      | seulement son propre id           |
| GET /fleet/health, /supervisors, /activity-options | oui | oui   | non                               |
| POST/DELETE /supervisors, PUT /activity-options/{id} | oui | non | non                               |
| GET /fleet/reports[/latest|/preview|/{id}]   | oui   | oui      | non                               |
| POST /fleet/reports, /jobs/run               | oui   | non      | non                               |
| GET /start-invitations                       | oui   | oui      | non                               |
| POST /start-invitations/{id}/resend          | oui   | non      | non                               |
| GET, POST /qr/{jeton} (page du téléphone)    | public : le jeton du QR-code est le secret  |  |

/qr/{jeton} n'est pas dans l'OpenAPI (page HTML, pas une route d'API). Un jeton inconnu compte comme un échec
d'authentification (même limite par IP) ; un jeton valide passe toujours.
"""
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from starlette.background import BackgroundTask

from common.api import PROBLEM_RESPONSES, Limit, Offset, PositiveId as Identifier, UtcDatetime
from common.errors import DomainError
from common.security import client_ip
from famoco_api import insights
from famoco_api.attendance import AttendanceService
from famoco_api.auth import (Admin, Authenticated, Device, Principal, Staff, device_still_valid, ensure_self_or_staff,
                             issue_device_token, revoke_device_token, room_scope)
from famoco_api.live import session_events
from famoco_api import fleet, fleet_report, jobs, qr_pages
from famoco_api.schemas import (AbsenceAlert, ActivityOptionsIn, ActivityOptionsOut, AlertDispatch, AlertPreview, AlertStatus,
                                FleetReport, FleetReportPreview, FleetReportSummary, InvitationStatus, JobsResult,
                                StartInvitation,
                                AutoConnectResult, CloseRequest, ExitScanCreate, ExitScanResult, FleetHealth, Heartbeat,
                                HeartbeatAck, ManualCreate, Supervisor, SupervisorCreate, AuditEvent, AuditVerification, Correction, CorrectionCreate, DeviceToken,
                                Famoco, FamocoCreate, Me, RoomActivity,
                                ScanCreate, ScanResult, SessionCreate, SessionDetail, SessionStatus, SessionSummary,
                                StatsOverview)
from famoco_api.service import FamocoService


def record(request: Request, principal: Principal, action: str, target: str | None = None, details: dict | None = None):
    request.app.state.audit_log.record(action, principal.label(), target, client_ip(request), details)


def famoco_service(request: Request):
    return FamocoService(request.app.state.settings, request.app.state.epitech)


def attendance_service(request: Request):
    state = request.app.state
    return AttendanceService(state.settings, state.epitech, getattr(state, "clock", None), state.audit_log,
                             getattr(state, "alerts", None), getattr(state, "supervisors", None),
                             getattr(state, "badge_failures", None))


def send_alerts_later(request: Request, background: BackgroundTasks):
    """Les e-mails partent APRÈS la réponse : le terminal n'attend jamais le serveur de mail."""
    alerts = getattr(request.app.state, "alerts", None)
    if alerts is not None and alerts.enabled:
        background.add_task(alerts.dispatch)


Famocos = Annotated[FamocoService, Depends(famoco_service)]
Attendance = Annotated[AttendanceService, Depends(attendance_service)]


# ============================================================== Identité

me_router = APIRouter(tags=["Identité"], responses=PROBLEM_RESPONSES)


@me_router.get("/me", response_model=Me, summary="Qui suis-je ?")
def whoami(principal: Authenticated, service: Famocos):
    """Rôle et périmètre associés au secret envoyé. Idéal pour vérifier une clé, ou qu'un terminal est bien configuré."""
    salle = service.room(principal.room_id) if principal.room_id else None
    return {"role": principal.role, "can_write": principal.is_admin, "famoco_id": principal.famoco_id,
            "room_id": principal.room_id, "salle": salle}


# ============================================================== Parc

router = APIRouter(prefix="/famocos", tags=["Parc de terminaux"], responses=PROBLEM_RESPONSES)


@router.get("", response_model=list[Famoco], summary="Lister les terminaux")
def list_famocos(_: Staff, service: Famocos, room_id: Annotated[Identifier | None, Query(description="Filtrer par salle")] = None,
                 limit: Limit = 100, offset: Offset = 0):
    """Avec la salle (lue chez EPITECH), l'état du jeton et la présence (`online`, `last_seen_at`)."""
    return service.list(room_id, limit, offset)


@router.get("/{famoco_id}", response_model=Famoco, summary="Lire un terminal")
def get_famoco(famoco_id: Identifier, principal: Authenticated, service: Famocos):
    """Un terminal ne peut lire que lui-même (403 sinon)."""
    ensure_self_or_staff(principal, famoco_id)
    return service.get(famoco_id)


@router.post("", response_model=Famoco, status_code=201, summary="Ajouter un terminal")
def create_famoco(admin: Admin, payload: FamocoCreate, service: Famocos, request: Request):
    """La salle doit exister côté EPITECH (404 sinon). Le terminal n'a pas encore de jeton : en émettre un ensuite."""
    created = service.create(payload)
    record(request, admin, "famoco.created", f"famoco:{created['id']}", {"room_id": created["room_id"]})
    return created


@router.put("/{famoco_id}", response_model=Famoco, summary="Modifier un terminal")
def replace_famoco(admin: Admin, famoco_id: Identifier, payload: FamocoCreate, service: Famocos, request: Request):
    """Remplacement complet. Changer de salle change aussitôt le périmètre du terminal."""
    updated = service.replace(famoco_id, payload)
    record(request, admin, "famoco.updated", f"famoco:{famoco_id}", {"room_id": updated["room_id"]})
    return updated


@router.delete("/{famoco_id}", status_code=204, summary="Retirer un terminal")
def delete_famoco(admin: Admin, famoco_id: Identifier, service: Famocos, request: Request):
    """Son jeton cesse de fonctionner. Ses appels passés sont conservés (`famoco_id` devient `null`)."""
    service.delete(famoco_id)
    record(request, admin, "famoco.deleted", f"famoco:{famoco_id}")
    return Response(status_code=204)


@router.post("/{famoco_id}/device-token", response_model=DeviceToken, status_code=201, summary="Émettre le jeton du terminal")
def create_device_token(admin: Admin, famoco_id: Identifier, request: Request):
    """Émet le jeton (ou le remplace : l'ancien est révoqué **immédiatement**). Il n'est affiché **qu'une fois** :
    le saisir dans les réglages de l'application du terminal."""
    issued = issue_device_token(request.app.state.settings.db_path, famoco_id, request.app.state.audit_log,
                                admin.label(), client_ip(request))
    if issued is None:
        raise DomainError(404, "Famoco introuvable")
    return issued


@router.delete("/{famoco_id}/device-token", status_code=204, summary="Révoquer le jeton du terminal")
def delete_device_token(admin: Admin, famoco_id: Identifier, request: Request):
    """Terminal perdu, volé ou mis au rebut : il est refusé jusqu'à l'émission d'un nouveau jeton."""
    if not revoke_device_token(request.app.state.settings.db_path, famoco_id, request.app.state.audit_log,
                               admin.label(), client_ip(request)):
        raise DomainError(404, "Famoco introuvable")
    return Response(status_code=204)


@router.post("/{famoco_id}/heartbeat", response_model=HeartbeatAck, summary="État du terminal (batterie, NFC, version)")
def heartbeat(famoco_id: Identifier, payload: Heartbeat, device: Device, request: Request):
    """Envoyé par l'application toutes les 5 min environ. Un terminal ne renseigne que lui-même."""
    ensure_self_or_staff(device, famoco_id)
    return fleet.record_heartbeat(request.app.state.settings.db_path, famoco_id, payload)


@router.get("/{famoco_id}/activities", response_model=list[RoomActivity], tags=["Appel"],
            summary="Activités de la salle du terminal")
def famoco_activities(famoco_id: Identifier, principal: Authenticated, service: Attendance,
                      start: Annotated[UtcDatetime | None, Query(alias="from", description="Début (avec fuseau) ; défaut : maintenant − 12 h")] = None,
                      end: Annotated[UtcDatetime | None, Query(alias="to", description="Fin (avec fuseau), 7 jours max ; défaut : maintenant + 12 h")] = None):
    """Lues chez EPITECH, avec l'activité suggérée et l'état de son appel. C'est l'écran de choix du terminal."""
    ensure_self_or_staff(principal, famoco_id)
    return service.room_activities(famoco_id, start, end)


@router.post("/{famoco_id}/auto-connect", response_model=AutoConnectResult, tags=["Appel"],
             summary="Connexion automatique à l'activité de la salle")
def auto_connect(famoco_id: Identifier, device: Device, service: Attendance, response: Response):
    """À appeler par le terminal au démarrage puis régulièrement (l'app : toutes les 30 s sur l'écran de choix).
    S'il n'est pas déjà en activité, il est connecté à l'activité de sa salle qui commence dans moins de
    15 minutes (`SCAN_EARLY_MINUTES`) ou qui a commencé sans être finie : l'appel est démarré, ou rejoint s'il
    est déjà ouvert. Un appel **terminé** n'est jamais rouvert. 201 si un appel vient d'être démarré, 200 sinon ;
    lire `status`."""
    ensure_self_or_staff(device, famoco_id)
    result = service.auto_connect(famoco_id)
    if result["status"] == "started":
        response.status_code = 201
    return result


# ============================================================== Appel

attendance_router = APIRouter(prefix="/attendance-sessions", tags=["Appel"], responses=PROBLEM_RESPONSES)


@attendance_router.post("", response_model=SessionDetail, status_code=201, summary="Démarrer l'appel",
                        responses={200: {"model": SessionDetail, "description": "Un appel était déjà ouvert : il est renvoyé"}})
def start_session(device: Device, payload: SessionCreate, service: Attendance, response: Response):
    """201 si créé, 200 si un appel ouvert existait déjà pour cette activité (double clic, 2ᵉ terminal de la salle,
    reprise après coupure). 409 si l'activité est dans une autre salle ou si son appel est terminé."""
    ensure_self_or_staff(device, payload.famoco_id)
    session, created = service.start(payload.famoco_id, payload.activity_id, supervisor_card=payload.supervisor_card)
    response.status_code = 201 if created else 200
    return session


@attendance_router.get("", response_model=list[SessionSummary], summary="Lister les appels")
def list_sessions(principal: Authenticated, service: Attendance,
                  famoco_id: Annotated[Identifier | None, Query(description="Appels lancés par ce terminal")] = None,
                  activity_id: Identifier | None = None, status: SessionStatus | None = None,
                  limit: Limit = 100, offset: Offset = 0):
    """Plus récents d'abord. Un terminal ne voit que les appels de sa salle."""
    return service.list(famoco_id, activity_id, status, limit, offset, room_scope=room_scope(principal))


@attendance_router.get("/{session_id}", response_model=SessionDetail, summary="Détail d'un appel")
def get_session(session_id: Identifier, principal: Authenticated, service: Attendance):
    """Compteurs et liste des étudiants (`pending`, `present`, `absent`)."""
    return service.get(session_id, room_scope=room_scope(principal))


@attendance_router.post("/{session_id}/scan", response_model=ScanResult, summary="Scanner une carte")
def scan_card(session_id: Identifier, device: Device, payload: ScanCreate, service: Attendance, request: Request):
    """Toujours **200** pour un résultat métier ; le terminal affiche `message`. `status` vaut `accepted`,
    `already_scanned`, `not_registered`, `unknown_card` ou `session_closed`. Débit limité par terminal.

    `late_minutes` est renseigné si la carte est lue plus de `LATE_AFTER_MINUTES` (10) après le début.
    **Hors ligne** : le terminal renvoie plus tard les cartes lues pendant une coupure, avec `scanned_at` (heure de
    lecture). Si l'appel a été terminé entre-temps mais que la carte avait été lue avant la fin, la présence est
    ajoutée comme correction (`accepted`), jusqu'à `OFFLINE_GRACE_HOURS` (24 h) après la fin."""
    limiter = request.app.state.scan_rate
    key = f"famoco:{device.famoco_id}"
    if not limiter.hit(key):
        raise DomainError(429, "Trop de scans en peu de temps : patientez un instant.",
                          headers={"Retry-After": str(limiter.retry_after(key))})
    return service.scan(session_id, payload.card_id, room_scope=device.room_id, read_at=payload.scanned_at,
                        actor=device.label())


@attendance_router.post("/{session_id}/close", response_model=SessionDetail, summary="Terminer l'appel")
def close_session(session_id: Identifier, device: Device, service: Attendance, request: Request,
                  background: BackgroundTasks, payload: CloseRequest | None = None):
    """Atomique et idempotent : les non-scannés deviennent absents. Un second appel renvoie exactement le même résultat.
    Les étudiants qui atteignent le seuil d'absences non justifiées reçoivent ensuite un e-mail (voir `/absence-alerts`)."""
    session, _ = service.close(session_id, room_scope=device.room_id, closed_by=device.label(),
                               supervisor_card=payload.supervisor_card if payload else None, famoco_id=device.famoco_id)
    send_alerts_later(request, background)
    return session


@attendance_router.post("/{session_id}/manual", response_model=ScanResult, summary="Valider une présence sans carte")
def manual_presence(session_id: Identifier, payload: ManualCreate, device: Device, service: Attendance):
    """Carte oubliée ou illisible : l'encadrant choisit l'étudiant dans la liste de l'appel sur le terminal.
    Pendant l'appel seulement (409 après : corriger depuis l'admin). Badge encadrant exigé si
    `SUPERVISOR_BADGE_REQUIRED=true` (403 sinon). Réponse `accepted` ou `already_scanned`, `method: manual`.
    Inscrit au journal d'audit (`attendance.manual`, avec l'encadrant)."""
    return service.manual(session_id, payload.student_id, device.room_id, device.label(), device.famoco_id,
                          payload.supervisor_card)


@attendance_router.post("/{session_id}/exit-scan", response_model=ExitScanResult, summary="Pointer une sortie")
def exit_scan(session_id: Identifier, payload: ExitScanCreate, device: Device, service: Attendance, request: Request):
    """2ᵉ scan, si l'activité a l'option « pointage de sortie » (`PUT /activity-options/{id}`). Toujours 200 pour un
    résultat métier : `left` (avec `early_leave_minutes` si plus de `EARLY_LEAVE_MINUTES` avant la fin),
    `already_left`, `not_present`, `unknown_card`, `not_registered`, `session_closed`, `exit_disabled`.
    Même limite de débit que les scans d'entrée ; `scanned_at` accepté (lecture hors ligne)."""
    limiter = request.app.state.scan_rate
    key = f"famoco:{device.famoco_id}"
    if not limiter.hit(key):
        raise DomainError(429, "Trop de scans en peu de temps : patientez un instant.",
                          headers={"Retry-After": str(limiter.retry_after(key))})
    return service.exit_scan(session_id, payload.card_id, room_scope=device.room_id, read_at=payload.scanned_at)


@attendance_router.post("/{session_id}/records/{student_id}/corrections", response_model=SessionDetail, status_code=201,
                        summary="Corriger une présence après l'appel")
def correct_record(session_id: Identifier, student_id: Identifier, payload: CorrectionCreate, admin: Admin,
                   service: Attendance, request: Request, background: BackgroundTasks):
    """Sur un appel **terminé** : absence justifiée (`justified`), présence reconnue (`present`, carte oubliée…), ou
    retour à `absent`. Rien n'est modifié ni effacé : la correction s'ajoute à l'historique et la plus récente fait foi.
    409 si l'appel est en cours ou si la correction ne change rien. Inscrit au journal d'audit (sans le motif)."""
    session = service.correct(session_id, student_id, payload.status, payload.reason, admin.label())
    send_alerts_later(request, background)
    return session


@attendance_router.get("/{session_id}/corrections", response_model=list[Correction],
                       summary="Historique des corrections d'un appel")
def list_corrections(session_id: Identifier, _: Staff, service: Attendance):
    """Toutes les corrections, de la plus ancienne à la plus récente (y compris celles remplacées depuis)."""
    return service.corrections(session_id)


@attendance_router.get("/{session_id}/events", summary="Suivre l'appel en direct (SSE)",
                       response_class=StreamingResponse,
                       responses={200: {"content": {"text/event-stream": {"example":
                           'event: snapshot\ndata: {"id":3,"status":"open",...}\n\n'
                           'event: scan\ndata: {"student_id":1,"nom":"Alice Exemple","scanned_at":"…","counts":{…}}\n\n'
                           'event: closed\ndata: {"counts":{…},"ended_at":"…"}\n\n'}},
                           "description": "Flux Server-Sent Events"}})
def session_live(session_id: Identifier, principal: Authenticated, service: Attendance, request: Request,
                 max_seconds: Annotated[int | None, Query(ge=1, le=3600, description="Durée du flux. Dans Swagger, mettre 5 : "
                                                          "la réponse s'affiche à la fin du flux")] = None):
    """Événements `snapshot`, puis `scan` à chaque présence, `closed` à la fin de l'appel, `timeout` à la durée
    maximale, `revoked` si le jeton du terminal est révoqué ou s'il change de salle pendant le flux. 3 flux simultanés par appelant, 50 au total (429 au-delà). Côté navigateur : `fetch` + lecture du flux
    (EventSource ne permet pas d'envoyer l'en-tête d'authentification)."""
    settings = request.app.state.settings
    scope = room_scope(principal)
    snapshot = service.get(session_id, room_scope=scope)  # 404 / périmètre vérifiés AVANT d'ouvrir le flux
    lease = request.app.state.live_slots.acquire(principal.label())
    duration = min(max_seconds or settings.live_max_seconds, settings.live_max_seconds)
    stream = session_events(service.repository, session_id, scope, lease, duration, settings.live_poll_seconds,
                            insights_jsonable(snapshot), lambda: device_still_valid(settings.db_path, principal))
    return StreamingResponse(stream, media_type="text/event-stream", background=BackgroundTask(lease.release),
                             headers={"X-Accel-Buffering": "no"})


def insights_jsonable(snapshot: dict) -> dict:
    return SessionDetail.model_validate(snapshot).model_dump(mode="json")


@attendance_router.get("/{session_id}/export.csv", summary="Exporter l'appel en CSV",
                       response_class=Response,
                       responses={200: {"content": {"text/csv": {"example": "session_id;activite;…\r\n3;Atelier Python;…"}},
                                        "description": "CSV `;`, UTF-8 avec BOM (Excel)"}})
def export_session(session_id: Identifier, staff: Staff, service: Attendance, request: Request):
    """Une ligne par étudiant. Les cellules qui ressembleraient à une formule (`=`, `+`, `-`, `@`…) sont neutralisées.
    Chaque export est inscrit au journal d'audit (données personnelles)."""
    session = service.get(session_id)
    record(request, staff, "export.csv", f"session:{session_id}", {"rows": len(session["records"])})
    return Response(insights.session_csv(session), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="appel-{session_id}.csv"'})


# ============================================================== Statistiques

stats_router = APIRouter(prefix="/stats", tags=["Statistiques"], responses=PROBLEM_RESPONSES)


@stats_router.get("/overview", response_model=StatsOverview, summary="Tableau de bord de présence")
def stats_overview(_: Staff, request: Request,
                   start: Annotated[UtcDatetime | None, Query(alias="from", description="Défaut : il y a 30 jours")] = None,
                   end: Annotated[UtcDatetime | None, Query(alias="to", description="Défaut : maintenant ; 366 jours max")] = None,
                   room_id: Identifier | None = None):
    """Taux de présence global, par salle et par appel, et les étudiants les plus absents sur la période
    (date de début des activités). Le taux = présents / (présents + absents) : un appel en cours ne fait pas baisser le taux."""
    now = datetime.now(timezone.utc)
    end = end or now
    start = start or end - timedelta(days=30)
    return insights.overview(request.app.state.settings.db_path, start, end, room_id)


# ============================================================== Journal d'audit

audit_router = APIRouter(prefix="/audit-events", tags=["Journal d'audit"], responses=PROBLEM_RESPONSES)


@audit_router.get("", response_model=list[AuditEvent], summary="Consulter le journal d'audit")
def audit_events(_: Staff, request: Request,
                 action: Annotated[str | None, Query(max_length=64, description="Ex. `auth.failed`, `export.csv`")] = None,
                 actor: Annotated[str | None, Query(max_length=64, description="Ex. `admin`, `famoco:1`")] = None,
                 target: Annotated[str | None, Query(max_length=64, description="Ex. `famoco:1`, `session:3`")] = None,
                 since: UtcDatetime | None = None, limit: Limit = 100, offset: Offset = 0):
    """Plus récents d'abord. Connexions refusées, jetons émis et révoqués, modifications du parc, appels démarrés et
    terminés, exports, changements d'IP d'un terminal. Aucun secret ni numéro de carte n'y figure."""
    since_text = since.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z") if since else None
    return request.app.state.audit_log.list(action, actor, target, since_text, limit, offset)


@audit_router.get("/verify", response_model=AuditVerification, summary="Vérifier l'intégrité du journal")
def audit_verify(_: Staff, request: Request):
    """Recalcule toute la chaîne. `valid: false` + `first_invalid_id` = un événement a été modifié, supprimé ou intercalé.
    Noter `head` régulièrement (supervision) permet aussi de détecter qu'on a tronqué la fin du journal."""
    return request.app.state.audit_log.verify()


# ============================================================== Alertes d'absences

alerts_router = APIRouter(prefix="/absence-alerts", tags=["Alertes d'absences"], responses=PROBLEM_RESPONSES)


@alerts_router.get("", response_model=list[AbsenceAlert], summary="Lister les alertes d'absences")
def list_alerts(_: Staff, request: Request, status: AlertStatus | None = None, student_id: Identifier | None = None,
                limit: Limit = 100, offset: Offset = 0):
    """Plus récentes d'abord. Une alerte est créée quand un étudiant atteint `ABSENCE_ALERT_THRESHOLD` absences non
    justifiées sur `ABSENCE_ALERT_WINDOW_DAYS` jours ; l'e-mail part juste après. `status` : `pending` (à envoyer),
    `sent`, `failed` (retentée automatiquement), `skipped` (pas de SMTP, pas d'adresse, ou absences justifiées depuis)."""
    return request.app.state.alerts.list(status, student_id, limit, offset)


@alerts_router.get("/{alert_id}/preview", response_model=AlertPreview, summary="Voir le contenu de l'e-mail")
def preview_alert(alert_id: Identifier, _: Staff, request: Request):
    """Objet et texte tels qu'ils sont (ou seraient) envoyés, recalculés sur les absences actuelles."""
    return request.app.state.alerts.preview(alert_id)


@alerts_router.post("/dispatch", response_model=AlertDispatch, summary="Envoyer maintenant / relancer les échecs")
def dispatch_alerts(_: Admin, request: Request):
    """Envoie les alertes en attente et relance **tous** les échecs (après une panne SMTP, une adresse corrigée…).
    L'envoi automatique, lui, s'arrête après 5 essais."""
    return request.app.state.alerts.dispatch(retry_all_failed=True)


# ============================================================== Santé du parc

fleet_router = APIRouter(prefix="/fleet", tags=["Parc de terminaux"], responses=PROBLEM_RESPONSES)


@fleet_router.get("/health", response_model=FleetHealth, summary="Santé du parc et alertes")
def fleet_health(_: Staff, request: Request):
    """Pour chaque terminal : batterie, NFC, version, dernière présence, prochaine activité de sa salle, et alertes
    (`silent`, `battery_low` avant une activité, `battery_critical`, `nfc_off`, `outdated_app`, `no_token`)."""
    state = request.app.state
    return fleet.health(state.settings, state.epitech, getattr(state, "clock", None))


@fleet_router.get("/reports", response_model=list[FleetReportSummary], summary="Historique des récaps hebdomadaires du parc")
def fleet_reports(_: Staff, request: Request):
    """20 derniers récaps publiés sur le tableau de bord (automatiques et à la demande), sans le détail."""
    return fleet_report.history(request.app.state.settings.db_path)


@fleet_router.get("/reports/latest", response_model=FleetReport, summary="Dernier récap du parc")
def fleet_report_latest(_: Staff, request: Request):
    """Celui qu'affiche le tableau de bord. 404 si aucun n'a encore été publié."""
    return fleet_report.latest(request.app.state.settings.db_path)


@fleet_router.get("/reports/preview", response_model=FleetReportPreview, summary="Aperçu du récap des 7 derniers jours")
def fleet_report_preview(_: Staff, request: Request):
    """Récap tel qu'il serait publié maintenant (rien n'est enregistré)."""
    state = request.app.state
    return fleet_report.build(state.settings, state.epitech, getattr(state, "clock", None))


@fleet_router.get("/reports/{report_id}", response_model=FleetReport, summary="Lire un récap")
def fleet_report_get(report_id: Identifier, _: Staff, request: Request):
    return fleet_report.get(request.app.state.settings.db_path, report_id)


@fleet_router.post("/reports", response_model=FleetReport, status_code=201, summary="Publier un récap maintenant")
def fleet_report_publish(admin: Admin, request: Request):
    """Publie sur le tableau de bord le récap des 7 derniers jours, en plus de la publication automatique
    hebdomadaire. Aucun e-mail n'est envoyé."""
    state = request.app.state
    return fleet_report.publish(state.settings, state.epitech, state.audit_log, getattr(state, "clock", None),
                                trigger="manual", actor=admin.label())


jobs_router = APIRouter(prefix="/jobs", tags=["Système"], responses=PROBLEM_RESPONSES)


@jobs_router.post("/run", response_model=JobsResult, summary="Lancer les tâches de fond maintenant")
def run_jobs(_: Admin, request: Request):
    """Exécute immédiatement un tour des tâches de fond (fermeture des appels oubliés, e-mails d'alerte d'absences en
    attente, publication du récap du parc s'il est dû). Le serveur le fait seul toutes les `JOBS_INTERVAL_SECONDS` (60 s)."""
    return jobs.run_once(request.app.state)


# ============================================================== Encadrants et options d'activité

supervisor_router = APIRouter(prefix="/supervisors", tags=["Encadrants"], responses=PROBLEM_RESPONSES)


@supervisor_router.get("", response_model=list[Supervisor], summary="Lister les encadrants")
def list_supervisors(_: Staff, request: Request, include_inactive: bool = False):
    """Badges autorisés à ouvrir / terminer un appel et à valider une présence sans carte. Le badge complet n'est
    jamais renvoyé (ni stocké) : seulement ses 4 derniers caractères."""
    return request.app.state.supervisors.list(include_inactive)


@supervisor_router.post("", response_model=Supervisor, status_code=201, summary="Enregistrer un badge encadrant")
def add_supervisor(payload: SupervisorCreate, admin: Admin, request: Request):
    """409 si ce badge est déjà actif. Un badge désactivé est réactivé."""
    return request.app.state.supervisors.add(payload.nom, payload.card_id, admin.label())


@supervisor_router.delete("/{supervisor_id}", status_code=204, summary="Désactiver un badge encadrant")
def deactivate_supervisor(supervisor_id: Identifier, admin: Admin, request: Request):
    """Effet immédiat. L'encadrant reste cité par les appels passés (jamais supprimé)."""
    request.app.state.supervisors.deactivate(supervisor_id, admin.label())
    return Response(status_code=204)


options_router = APIRouter(prefix="/activity-options", tags=["Appel"], responses=PROBLEM_RESPONSES)


@options_router.get("", response_model=list[ActivityOptionsOut], summary="Options Famoco des activités")
def list_activity_options(_: Staff, request: Request):
    return request.app.state.activity_options.list()


@options_router.get("/{activity_id}", response_model=ActivityOptionsOut, summary="Options d'une activité")
def get_activity_options(activity_id: Identifier, _: Staff, request: Request):
    return request.app.state.activity_options.get(activity_id)


@options_router.put("/{activity_id}", response_model=ActivityOptionsOut, summary="Activer / désactiver le pointage de sortie")
def set_activity_options(activity_id: Identifier, payload: ActivityOptionsIn, admin: Admin, request: Request):
    """L'activité doit exister chez EPITECH (404). Effet immédiat, y compris sur un appel en cours."""
    return request.app.state.activity_options.set(activity_id, payload.exit_scan, admin.label())


# ============================================================== Démarrage par QR-code (v6)

qr_admin_router = APIRouter(prefix="/start-invitations", tags=["Appel"], responses=PROBLEM_RESPONSES)


@qr_admin_router.get("", response_model=list[StartInvitation], summary="QR-codes de démarrage envoyés aux responsables")
def list_start_invitations(_: Staff, request: Request, activity_id: Identifier | None = None,
                           status: InvitationStatus | None = None, limit: Limit = 100, offset: Offset = 0):
    """Avec `QR_START_REQUIRED=true`, un QR-code part au responsable de chaque activité qui commence (salle équipée
    d'un Famoco) : l'appel ne s'ouvre qu'après son scan. Ni le jeton ni l'adresse complète ne sont renvoyés."""
    return request.app.state.qr_start.list(activity_id, status, limit, offset)


@qr_admin_router.post("/{invitation_id}/resend", response_model=StartInvitation, summary="Renvoyer le QR-code au responsable")
def resend_start_invitation(invitation_id: Identifier, admin: Admin, request: Request):
    """Nouveau QR-code (l'ancien cesse de fonctionner), adresse relue chez EPITECH. 409 si l'appel est déjà lancé ou
    l'activité terminée ; 429 si un QR-code est parti il y a moins d'une minute."""
    return request.app.state.qr_start.resend(invitation_id, admin.label())


# Page ouverte par le téléphone du responsable. Publique : le jeton du QR-code est le secret. Hors OpenAPI.
qr_router = APIRouter(include_in_schema=False)


def _qr_page(request: Request, found: dict) -> HTMLResponse:
    state = request.app.state
    row = found["invitation"]
    if found["state"] == "invalid":
        # Jeton inconnu : compté comme un échec d'authentification (un jeton valide, lui, passe toujours).
        ip = client_ip(request)
        if not state.auth_failures.hit(ip):
            found = {"state": "locked", "invitation": None}
        state.audit_log.record("qr_start.refused", "anonyme", None, ip, {"method": request.method}, noisy=True)
    room = (row.get("room_nom") or f"Salle {row['room_id']}") if row else ""
    code, page = qr_pages.render(found["state"], row, room, state.settings.alert_timezone,
                                 state.qr_start.opens_at(row) if row else None)
    return HTMLResponse(page, status_code=code, headers=qr_pages.HEADERS)


@qr_router.get("/qr/{token}")
def qr_start_page(token: str, request: Request):
    """Affiche l'activité et le bouton « Démarrer l'appel ». N'ouvre RIEN : les antivirus de messagerie qui visitent
    les liens ne peuvent donc pas lancer un appel."""
    return _qr_page(request, request.app.state.qr_start.lookup(token))


@qr_router.post("/qr/{token}")
def qr_start_confirm(token: str, request: Request):
    """Appui sur « Démarrer l'appel » : l'invitation est confirmée (une fois), le terminal de la salle ouvre l'appel."""
    return _qr_page(request, request.app.state.qr_start.confirm(token, client_ip(request)))
