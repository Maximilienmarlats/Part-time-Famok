from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from common.api import NO_CONTROL, Input, Name, PositiveId, TerminalDatetime


def examples(*values):
    return ConfigDict(json_schema_extra={"examples": list(values)})


class Room(BaseModel):
    """Salle telle que fournie par EPITECH (contrat attendu de epitech_client)."""
    id: PositiveId
    nom: str


class FamocoCreate(Input):
    nom: Name = Field(description="Nom affiché du terminal")
    room_id: PositiveId = Field(description="Salle d'affectation (identifiant EPITECH)")

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"nom": "Famoco A101 — porte", "room_id": 1}]})


class Famoco(BaseModel):
    id: PositiveId
    nom: str
    room_id: PositiveId
    salle: Room
    device_token_issued_at: datetime | None = Field(None, description="Émission du jeton actuel ; `null` = terminal refusé")
    last_seen_at: datetime | None = Field(None, description="Dernière requête authentifiée du terminal (précision : 1 min)")
    last_seen_ip: str | None = Field(None, description="Adresse IP de cette dernière requête")
    online: bool = Field(False, description="Vu dans les 2 dernières minutes")
    battery_percent: int | None = Field(None, description="Dernière batterie envoyée par le terminal (heartbeat)")
    charging: bool | None = None
    nfc_enabled: bool | None = None
    app_version: str | None = None
    health_at: datetime | None = Field(None, description="Dernier heartbeat reçu")

    model_config = examples({
        "id": 1, "nom": "Famoco Saint-Denis 01", "room_id": 1, "salle": {"id": 1, "nom": "A101"},
        "device_token_issued_at": "2026-10-08T12:40:00Z", "last_seen_at": "2026-10-09T05:31:00Z",
        "last_seen_ip": "10.0.12.41", "online": True})


class DeviceToken(BaseModel):
    """Renvoyé **une seule fois**, à l'émission. Le serveur n'en garde que l'empreinte SHA-256."""
    famoco_id: PositiveId
    token: str = Field(description="À saisir dans les réglages de l'application du terminal")
    issued_at: datetime

    model_config = examples({"famoco_id": 1, "token": "fmc_1_Qm9uam91ciEgQ2VjaSBlc3QgdW4gZXhlbXBsZSBmYWN0aWY",
                             "issued_at": "2026-10-09T05:00:00Z"})


class Me(BaseModel):
    """Qui suis-je pour l'API ? Pratique pour vérifier une clé ou le jeton d'un terminal."""
    role: Literal["admin", "auditor", "device"]
    can_write: bool = Field(description="Peut modifier le parc et les jetons (admin uniquement)")
    famoco_id: PositiveId | None = None
    room_id: PositiveId | None = Field(None, description="Pour un terminal : sa salle, seule visible")
    salle: Room | None = None

    model_config = examples({"role": "device", "can_write": False, "famoco_id": 1, "room_id": 1,
                             "salle": {"id": 1, "nom": "A101"}},
                            {"role": "auditor", "can_write": False, "famoco_id": None, "room_id": None, "salle": None})


# --- Partie 3 : appel -------------------------------------------------------

CardId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=NO_CONTROL)]
SessionStatus = Literal["open", "closed"]
RecordStatus = Literal["pending", "present", "absent"]
ScanStatus = Literal["accepted", "already_scanned", "unknown_card", "not_registered", "session_closed"]


class SessionActivity(BaseModel):
    id: PositiveId
    nom: str
    starts_at: datetime
    ends_at: datetime


class SessionRef(BaseModel):
    id: PositiveId
    status: SessionStatus


class RoomActivity(SessionActivity):
    """Activité de la salle du terminal, telle que proposée sur l'écran de choix."""
    suggested: bool = Field(description="Activité proposée par défaut (en cours ou imminente, appel non terminé)")
    session: SessionRef | None
    exit_scan: bool = Field(False, description="Pointage de sortie activé pour cette activité")
    badge_required: bool = Field(False, description="Ouvrir l'appel exige un badge encadrant")
    qr_required: bool = Field(False, description="L'appel s'ouvre quand le responsable a scanné le QR-code reçu par "
                                                 "e-mail (QR_START_REQUIRED)")

    model_config = examples({"id": 1, "nom": "Atelier Python", "starts_at": "2026-10-05T05:00:00Z",
                             "ends_at": "2026-10-05T07:00:00Z", "suggested": True, "session": None})


class SessionCreate(Input):
    famoco_id: PositiveId = Field(description="Doit être le Famoco du jeton utilisé")
    activity_id: PositiveId
    supervisor_card: CardId | None = Field(None, description="Badge encadrant lu sur le terminal ; obligatoire pour "
                                                             "OUVRIR un appel si SUPERVISOR_BADGE_REQUIRED=true")

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"famoco_id": 1, "activity_id": 1}]})


class ScanCreate(Input):
    card_id: CardId = Field(description="Identifiant lu sur la carte (UID NFC en hexadécimal en production)")
    scanned_at: TerminalDatetime | None = Field(
        None, description="**Scan hors ligne uniquement** : heure de lecture sur le terminal (avec fuseau). Ramenée entre "
                          "l'ouverture de l'appel et maintenant. Absent = scan en direct, heure du serveur")

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [
        {"card_id": "DEMO-CARD-001"}, {"card_id": "DEMO-CARD-002", "scanned_at": "2026-10-05T05:12:09Z"}]})


class CloseRequest(Input):
    supervisor_card: CardId | None = Field(None, description="Badge encadrant ; obligatoire si SUPERVISOR_BADGE_REQUIRED=true")

    model_config = ConfigDict(extra="forbid")


class ManualCreate(Input):
    student_id: PositiveId = Field(description="Étudiant de la liste de l'appel (carte oubliée ou illisible)")
    supervisor_card: CardId | None = Field(None, description="Badge de l'encadrant qui valide ; obligatoire si "
                                                             "SUPERVISOR_BADGE_REQUIRED=true")

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"student_id": 2, "supervisor_card": "PEDAGO-01"}]})


class ExitScanCreate(ScanCreate):
    pass


class Counts(BaseModel):
    registered: int
    present: int
    absent: int
    pending: int
    late: int = Field(0, description="Présents arrivés en retard (inclus dans `present`)")
    justified: int = Field(0, description="Absences justifiées (incluses dans `absent`)")
    left: int = Field(0, description="Présents qui ont pointé leur sortie")
    early_leave: int = Field(0, description="Départs anticipés (inclus dans `left`)")


CorrectionStatus = Literal["present", "absent", "justified"]


class CorrectionOut(BaseModel):
    id: PositiveId
    status: CorrectionStatus
    reason: str
    author: str
    created_at: datetime


class AttendanceRecord(BaseModel):
    student_id: PositiveId
    nom: str
    status: RecordStatus = Field(description="Statut effectif : celui de l'appel, ou de la dernière correction")
    scanned_at: datetime | None
    late_minutes: int | None = Field(None, description="Minutes après le début de l'activité si arrivé en retard")
    offline: bool = Field(False, description="Carte lue hors ligne, transmise plus tard par le terminal")
    justified: bool = Field(False, description="Absence justifiée")
    initial_status: RecordStatus | None = Field(None, description="Statut tel qu'enregistré par l'appel, avant correction")
    method: Literal["card", "manual"] | None = Field(None, description="Présent : carte lue, ou validé sans carte par un encadrant")
    left_at: datetime | None = Field(None, description="Pointage de sortie")
    early_leave_minutes: int | None = Field(None, description="Départ anticipé : minutes avant la fin de l'activité")
    correction: CorrectionOut | None = Field(None, description="Dernière correction (celle qui fait foi)")


ReasonText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300, pattern=NO_CONTROL)]


class CorrectionCreate(Input):
    status: CorrectionStatus = Field(description="`justified` : absence justifiée ; `present` : présence reconnue (carte "
                                                 "oubliée…) ; `absent` : retour à une absence non justifiée")
    reason: ReasonText = Field(description="Motif (3 à 300 caractères). Conservé dans l'historique de l'appel")

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [
        {"status": "justified", "reason": "Certificat médical reçu le 06/10"},
        {"status": "present", "reason": "Carte oubliée, présence constatée par l'encadrant"}]})


class Correction(CorrectionOut):
    student_id: PositiveId
    nom: str


class SupervisorRef(BaseModel):
    id: PositiveId
    nom: str


class SessionSummary(BaseModel):
    id: PositiveId
    status: SessionStatus
    activity: SessionActivity
    room_id: PositiveId
    famoco_id: PositiveId | None
    started_at: datetime
    ended_at: datetime | None
    counts: Counts
    exit_scan: bool = Field(False, description="Pointage de sortie activé pour l'activité")
    auto_closed: bool = Field(False, description="Appel oublié, terminé par le serveur (AUTO_CLOSE_AFTER_MINUTES)")
    qr_confirmed_at: datetime | None = Field(None, description="Lancé par le responsable avec le QR-code reçu par e-mail, "
                                                               "à cette heure (QR_START_REQUIRED)")
    badge_required: bool = Field(False, description="Badge encadrant exigé pour terminer l'appel et valider sans carte")
    opened_by: SupervisorRef | None = Field(None, description="Encadrant qui a ouvert l'appel avec son badge")
    closed_by: SupervisorRef | None = Field(None, description="Encadrant qui l'a terminé")


class SessionDetail(SessionSummary):
    salle: Room
    records: list[AttendanceRecord]

    model_config = examples({
        "id": 3, "status": "open", "room_id": 1, "famoco_id": 1, "started_at": "2026-10-05T05:01:12Z", "ended_at": None,
        "activity": {"id": 1, "nom": "Atelier Python", "starts_at": "2026-10-05T05:00:00Z", "ends_at": "2026-10-05T07:00:00Z"},
        "salle": {"id": 1, "nom": "A101"}, "counts": {"registered": 2, "present": 1, "absent": 0, "pending": 1},
        "records": [{"student_id": 1, "nom": "Alice Exemple", "status": "present", "scanned_at": "2026-10-05T05:03:40Z"},
                    {"student_id": 2, "nom": "Noé Fictif", "status": "pending", "scanned_at": None}]})


AutoStatus = Literal["started", "joined", "already_in_session", "badge_required", "qr_required", "none"]


class AutoConnectResult(BaseModel):
    """Résultat de la connexion automatique d'un terminal à l'activité de sa salle."""
    status: AutoStatus = Field(description="`started` : appel démarré ; `joined` : appel ouvert par un autre terminal "
                                           "de la salle, rejoint ; `already_in_session` : ce terminal fait déjà l'appel "
                                           "d'une activité en cours ; `badge_required` : un encadrant doit badger ; "
                                           "`qr_required` : en attente du responsable (QR-code reçu par e-mail) ; "
                                           "`none` : rien à rejoindre pour l'instant")
    message: str = Field(description="Texte prêt à afficher sur le terminal")
    session: SessionDetail | None = Field(description="L'appel à afficher (sauf `none`)")
    next_activity: SessionActivity | None = Field(description="Si `none` : prochaine activité de la salle (12 h)")
    connect_at: datetime | None = Field(description="Si `none` : heure à partir de laquelle elle sera rejointe")

    model_config = examples(
        {"status": "started", "message": "Connecté automatiquement à « Atelier Python »", "session": {"id": 3, "...": "…"},
         "next_activity": None, "connect_at": None},
        {"status": "none", "message": "Prochaine activité : « Projet Web »", "session": None,
         "next_activity": {"id": 2, "nom": "Projet Web", "starts_at": "2026-10-05T07:00:00Z", "ends_at": "2026-10-05T08:00:00Z"},
         "connect_at": "2026-10-05T06:45:00Z"})


class ScanStudentOut(BaseModel):
    id: PositiveId
    nom: str


class ScanResult(BaseModel):
    status: ScanStatus
    message: str = Field(description="Texte prêt à afficher sur le terminal")
    card_id: str
    student: ScanStudentOut | None
    scanned_at: datetime | None
    late_minutes: int | None = Field(None, description="Si la présence est en retard : minutes après le début")
    offline: bool = Field(False, description="Le terminal a transmis ce scan avec son heure de lecture (hors ligne)")
    method: Literal["card", "manual"] = "card"
    counts: Counts

    model_config = examples({"status": "accepted", "message": "Présence enregistrée", "card_id": "DEMO-CARD-001",
                             "student": {"id": 1, "nom": "Alice Exemple"}, "scanned_at": "2026-10-05T05:03:40Z",
                             "counts": {"registered": 2, "present": 1, "absent": 0, "pending": 1}})


# --- Statistiques -----------------------------------------------------------

class StatsCounts(BaseModel):
    registered: int
    present: int
    absent: int
    pending: int
    late: int = 0
    justified: int = Field(0, description="Absences justifiées (incluses dans `absent`)")
    early_leave: int = Field(0, description="Départs anticipés (pointage de sortie)")
    manual: int = Field(0, description="Présences validées sans carte par un encadrant")
    presence_rate: float | None = Field(description="présents / (présents + absences non justifiées) ; `null` si rien "
                                                    "de décidé")


class StatsTotals(StatsCounts):
    sessions: int
    open_sessions: int


class StatsRoom(StatsCounts):
    room_id: PositiveId
    sessions: int


class StatsActivity(StatsCounts):
    session_id: PositiveId
    activity_id: PositiveId
    nom: str
    starts_at: datetime
    room_id: PositiveId
    status: SessionStatus


class StatsStudent(BaseModel):
    student_id: PositiveId
    nom: str
    sessions: int
    present: int
    absent: int
    late: int = 0
    justified: int = 0
    early_leave: int = 0
    presence_rate: float | None


class StatsOverview(BaseModel):
    from_: datetime = Field(alias="from")
    to: datetime
    room_id: PositiveId | None
    totals: StatsTotals
    rooms: list[StatsRoom]
    activities: list[StatsActivity] = Field(description="50 appels les plus récents de la période")
    students_at_risk: list[StatsStudent] = Field(description="Jusqu'à 10 étudiants au taux de présence le plus bas "
                                                             "(au moins 2 appels décidés)")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


# --- Journal d'audit ----------------------------------------------------------

class AuditEvent(BaseModel):
    id: PositiveId
    at: datetime
    action: str = Field(description="Ex. `auth.failed`, `device_token.issued`, `session.closed`, `export.csv`")
    actor: str = Field(description="`admin`, `auditor`, `famoco:<id>` ou `anonyme`")
    target: str | None
    ip: str | None
    request_id: str | None = Field(description="Même valeur que l'en-tête `X-Request-ID` de la réponse")
    details: dict
    hash: str = Field(description="Maillon de la chaîne (HMAC-SHA256)")

    model_config = examples({"id": 42, "at": "2026-10-09T05:12:03.120Z", "action": "device_token.issued", "actor": "admin",
                             "target": "famoco:1", "ip": "10.0.0.5", "request_id": "3f2b9c0e8a1d4e6f9b7c5a3d1e0f2a4b",
                             "details": {}, "hash": "9c1f…"})


class AuditVerification(BaseModel):
    valid: bool = Field(description="La chaîne est intacte du premier au dernier événement")
    events: int
    first_invalid_id: int | None = Field(description="Premier événement modifié, supprimé ou intercalé")
    head: str | None = Field(description="Empreinte du dernier événement : la noter ailleurs permet de détecter "
                                         "une troncature de la fin du journal")
    keyed: bool = Field(description="Chaîne signée avec AUDIT_KEY (sinon SHA-256 simple)")


# --- Alertes d'absences ----------------------------------------------------------

AlertStatus = Literal["pending", "sent", "failed", "skipped"]


class AbsenceAlert(BaseModel):
    id: PositiveId
    student_id: PositiveId
    nom: str
    absences: int = Field(description="Absences non justifiées sur la fenêtre, au moment de l'alerte")
    window_start: datetime = Field(description="Début de la fenêtre de décompte")
    triggered_by: str = Field(description="Qui a déclenché la vérification : `famoco:<id>` (fin d'appel) ou `admin`")
    created_at: datetime
    status: AlertStatus
    attempts: int
    sent_at: datetime | None
    error: str | None = Field(description="Raison d'un échec ou d'un non-envoi (jamais l'adresse e-mail)")

    model_config = examples({"id": 1, "student_id": 1, "nom": "Alice Exemple", "absences": 3,
                             "window_start": "2026-09-06T07:00:00Z", "triggered_by": "famoco:1",
                             "created_at": "2026-10-06T07:00:00Z", "status": "sent", "attempts": 1,
                             "sent_at": "2026-10-06T07:00:01Z", "error": None})


class AlertPreview(BaseModel):
    id: PositiveId
    subject: str
    body: str
    reply_to: str | None = Field(description="Adresse de la pédagogie (PEDAGO_EMAIL), en Reply-To")


class AlertDispatch(BaseModel):
    sent: int
    failed: int
    skipped: int


# --- v4 : encadrants, sortie, options, santé du parc -----------------------------------

class SupervisorCreate(Input):
    nom: Name = Field(description="Nom affiché de l'encadrant")
    card_id: CardId = Field(description="Identifiant de son badge, tel que lu par le terminal (UID NFC). Stocké haché")

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"nom": "Camille Pédago", "card_id": "PEDAGO-01"}]})


class Supervisor(BaseModel):
    id: PositiveId
    nom: str
    card_hint: str = Field(description="4 derniers caractères du badge (le badge complet n'est jamais stocké)")
    active: bool
    created_at: datetime


ExitStatus = Literal["left", "already_left", "not_present", "unknown_card", "not_registered", "session_closed", "exit_disabled"]


class ExitScanResult(BaseModel):
    status: ExitStatus
    message: str
    card_id: str
    student: ScanStudentOut | None
    left_at: datetime | None
    early_leave_minutes: int | None
    counts: Counts


class ActivityOptionsIn(Input):
    exit_scan: bool = Field(description="Pointage de sortie (2ᵉ scan) pour cette activité")

    model_config = ConfigDict(extra="forbid")


class ActivityOptionsOut(BaseModel):
    activity_id: PositiveId
    exit_scan: bool
    updated_at: datetime | None
    updated_by: str | None


AppVersion = Annotated[str, StringConstraints(strip_whitespace=True, max_length=32, pattern=r"^[0-9A-Za-z._+-]+$")]


class Heartbeat(Input):
    battery_percent: int | None = Field(None, ge=0, le=100)
    charging: bool | None = None
    nfc_enabled: bool | None = None
    app_version: AppVersion | None = None

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [
        {"battery_percent": 64, "charging": False, "nfc_enabled": True, "app_version": "0.3.0"}]})


class HeartbeatAck(BaseModel):
    famoco_id: PositiveId
    received_at: datetime


class FleetIssue(BaseModel):
    code: Literal["silent", "battery_low", "battery_critical", "nfc_off", "outdated_app", "no_token"]
    severity: Literal["info", "warning", "critical"]
    message: str


class FleetActivity(BaseModel):
    id: PositiveId
    nom: str
    starts_at: datetime


class FleetTerminal(BaseModel):
    id: PositiveId
    nom: str
    room_id: PositiveId
    last_seen_at: datetime | None
    battery_percent: int | None
    charging: bool | None
    nfc_enabled: bool | None
    app_version: str | None
    health_at: datetime | None
    next_activity: FleetActivity | None = Field(description="Prochaine activité de sa salle (FLEET_LOOKAHEAD_HOURS)")
    issues: list[FleetIssue]


class FleetHealth(BaseModel):
    generated_at: datetime
    epitech_available: bool = Field(description="false : alertes batterie avant activité incomplètes (EPITECH injoignable)")
    terminals: list[FleetTerminal]
    issues: int = Field(description="Nombre d'alertes (hors simples informations)")


# --- v5 : récap du parc, tâches de fond ---------------------------------------------

class FleetReportSummary(BaseModel):
    id: PositiveId
    week: str = Field(description="Semaine ISO locale de la publication, ex. 2026-W44")
    period_start: datetime
    period_end: datetime
    created_at: datetime
    trigger: Literal["schedule", "manual"]
    created_by: str = Field(description="`system` (publication automatique) ou `admin`")
    issues: int = Field(description="Alertes du parc au moment du récap")
    title: str


class FleetReport(FleetReportSummary):
    body: str = Field(description="Version texte (copier, imprimer)")
    data: dict = Field(description="Version structurée : `summary`, `to_fix`, `terminals` (état + activité de la semaine)")


class FleetReportPreview(BaseModel):
    title: str
    body: str
    period_start: datetime
    period_end: datetime
    issues: int
    week: str
    data: dict


class JobsResult(BaseModel):
    auto_closed: list[int] = Field(description="Appels oubliés fermés pendant ce tour")
    auto_close_failed: list[int] = Field(description="Appels à fermer mais EPITECH injoignable : nouvel essai au tour suivant")
    alerts: AlertDispatch | None
    fleet_report: dict | None = Field(description="Récap hebdomadaire publié pendant ce tour (sinon null)")
    qr_start: AlertDispatch | None = Field(None, description="QR-codes de démarrage envoyés pendant ce tour "
                                                             "(null si QR_START_REQUIRED=false)")


# --- v6 : démarrage de l'appel par QR-code ------------------------------------------------

InvitationStatus = Literal["pending", "sent", "failed", "skipped", "confirmed"]


class StartInvitation(BaseModel):
    """QR-code de démarrage envoyé au responsable d'une activité. Ni le jeton ni l'adresse complète ne sont stockés."""
    id: PositiveId
    activity_id: PositiveId
    room_id: PositiveId
    room_nom: str | None
    activity_nom: str
    activity_starts_at: datetime
    activity_ends_at: datetime
    recipient_hint: str | None = Field(description="Destinataire masqué, ex. `c…@pedago.example`")
    status: InvitationStatus = Field(description="`pending` (à envoyer), `sent`, `failed` (retenté), `skipped` (aucun "
                                                 "destinataire), `confirmed` (appel lancé par le responsable)")
    attempts: int
    created_at: datetime
    sent_at: datetime | None
    confirmed_at: datetime | None
    confirmed_ip: str | None = Field(description="Adresse IP du téléphone qui a lancé l'appel")
    error: str | None
    expired: bool = Field(description="Activité terminée sans que l'appel ait été lancé")
