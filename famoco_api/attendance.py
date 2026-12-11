"""Partie 3 : appel d'une activité depuis un terminal Famoco.

Toute la logique métier est ici, côté serveur. Le terminal envoie seulement :
démarrer (famoco + activité), scanner (identifiant de carte), terminer.

Règles appliquées :
1. présent seulement si la carte correspond à un étudiant inscrit à l'activité ;
2. plusieurs scans de la même carte = une seule présence (UNIQUE + transaction) ;
3. à la clôture, tout inscrit non scanné devient absent (une transaction) ;
4. une carte inconnue ne crée rien ;
5. une session clôturée n'est plus modifiable (contrôle ici + triggers SQLite) ;
6. démarrage et scan sont idempotents ;
7. un scan au-delà de LATE_AFTER_MINUTES après le début est une présence « en retard » (minutes figées au scan) ;
8. un scan lu hors ligne arrive avec son heure de lecture (`scanned_at`), bornée entre l'ouverture de l'appel et
   maintenant ; s'il arrive après la clôture mais avait été lu avant, il devient une correction « présent » ;
9. après clôture, l'admin corrige par AJOUT (table attendance_corrections) : la dernière correction fait foi ;
10. badge encadrant (SUPERVISOR_BADGE_REQUIRED) : ouvrir un appel, le terminer et valider une présence sans carte
    exigent le badge d'un encadrant actif (rejoindre un appel déjà ouvert, non) ;
11. présence sans carte (`manual`) : seulement pendant l'appel, pour un étudiant de la liste, tracée dans l'audit ;
12. pointage de sortie (option de l'activité) : 2ᵉ scan d'un présent, départ anticipé au-delà de EARLY_LEAVE_MINUTES ;
13. appel oublié : encore ouvert AUTO_CLOSE_AFTER_MINUTES après la fin de l'activité -> terminé par le serveur
    (mêmes règles que TERMINER, sans badge, `auto_closed`), voir jobs.py ;
14. QR-code de démarrage (QR_START_REQUIRED, v6) : un appel ne s'ouvre qu'après le scan par le responsable du QR-code
    reçu par e-mail (qr_start.py) ; s'il le lance après l'heure prévue, le retard se compte depuis ce lancement.
"""
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from common.database import connect
from common.errors import DomainError, require
from common.repository import Repository
from famoco_api import qr_start
from famoco_api.epitech_client import EpitechClient

MESSAGES = {
    "accepted": "Présence enregistrée",
    "already_scanned": "Présence déjà enregistrée",
    "unknown_card": "Cette carte n'est associée à aucun étudiant",
    "not_registered": "Cet étudiant n'est pas inscrit à cette activité",
    "session_closed": "L'appel est terminé : scan non pris en compte",
    "accepted_after_close": "Présence enregistrée (scan hors ligne transmis après la fin de l'appel)",
}
EXIT_MESSAGES = {
    "left": "Sortie enregistrée",
    "already_left": "Sortie déjà enregistrée",
    "not_present": "Cet étudiant n'a pas été marqué présent : sortie non enregistrée",
    "unknown_card": "Cette carte n'est associée à aucun étudiant",
    "not_registered": "Cet étudiant n'est pas inscrit à cette activité",
    "session_closed": "L'appel est terminé : sortie non prise en compte",
    "exit_disabled": "Le pointage de sortie n'est pas activé pour cette activité",
}
MAX_WINDOW = timedelta(days=7)
CLOCK_SKEW = timedelta(minutes=2)          # tolérance sur l'horloge d'un terminal
COUNT_KEYS = ("registered", "present", "absent", "pending", "late", "justified", "left", "early_leave")
logger = logging.getLogger(__name__)
CORRECTION_LABELS = {"present": "présent", "absent": "absent", "justified": "absence justifiée"}


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class AttendanceRepository(Repository):
    tables = frozenset({"attendance_sessions", "famocos"})

    COUNTS_SQL = """
        SELECT s.*,
               COUNT(r.id) AS registered,
               COALESCE(SUM(r.status = 'present'), 0) AS present,
               COALESCE(SUM(r.status = 'absent'), 0) AS absent,
               COALESCE(SUM(r.status = 'pending'), 0) AS pending,
               COALESCE(SUM(r.late_minutes IS NOT NULL), 0) AS late,
               COALESCE(SUM(r.justified), 0) AS justified,
               COALESCE(SUM(r.left_at IS NOT NULL), 0) AS "left",
               COALESCE(SUM(r.early_leave_minutes IS NOT NULL), 0) AS early_leave,
               COALESCE((SELECT o.exit_scan FROM activity_options o WHERE o.activity_id = s.activity_id), 0) AS exit_scan,
               (SELECT v.nom FROM supervisors v WHERE v.id = s.opened_by_supervisor) AS opened_by_nom,
               (SELECT v.nom FROM supervisors v WHERE v.id = s.closed_by_supervisor) AS closed_by_nom
        FROM attendance_sessions s LEFT JOIN attendance_effective r ON r.session_id = s.id
    """

    def session(self, session_id):
        return self.one(self.COUNTS_SQL + " WHERE s.id = ? GROUP BY s.id", (session_id,))

    def session_by_activity(self, activity_id):
        return self.one(self.COUNTS_SQL + " WHERE s.activity_id = ? GROUP BY s.id", (activity_id,))

    def sessions(self, filters: dict, limit, offset, recent_since: str | None = None):
        conditions = [f"s.{column} = ?" for column in filters]
        values = list(filters.values())
        if recent_since is not None:  # terminal : appels en cours, ou terminés récemment (même règle que _recent)
            conditions.append("(s.status = 'open' OR s.activity_ends_at >= ? OR s.ended_at >= ?)")
            values.extend((recent_since, recent_since))
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        return self.all(self.COUNTS_SQL + where + " GROUP BY s.id ORDER BY s.activity_starts_at DESC, s.id DESC LIMIT ? OFFSET ?",
                        (*values, limit, offset))

    def sessions_for_activities(self, activity_ids):
        if not activity_ids:
            return {}
        marks = ", ".join("?" for _ in activity_ids)
        rows = self.all(f"SELECT id, activity_id, status FROM attendance_sessions WHERE activity_id IN ({marks})", tuple(activity_ids))
        return {row["activity_id"]: {"id": row["id"], "status": row["status"]} for row in rows}

    def records(self, session_id):
        rows = self.all("SELECT student_id, student_nom AS nom, status, initial_status, scanned_at, late_minutes, offline, "
                        "method, left_at, early_leave_minutes, justified, correction_id, correction_status, correction_reason, correction_author, correction_at "
                        "FROM attendance_effective WHERE session_id = ? ORDER BY student_nom COLLATE NOCASE, student_id",
                        (session_id,))
        for row in rows:
            row["offline"], row["justified"] = bool(row["offline"]), bool(row["justified"])
            correction = {k: row.pop(f"correction_{k}") for k in ("id", "status", "reason", "author", "at")}
            row["correction"] = None if correction["id"] is None else {
                "id": correction["id"], "status": correction["status"], "reason": correction["reason"],
                "author": correction["author"], "created_at": correction["at"]}
        return rows

    def effective(self, session_id, student_id):
        return self.one("SELECT status, justified FROM attendance_effective WHERE session_id = ? AND student_id = ?",
                        (session_id, student_id))

    def corrections(self, session_id):
        return self.all("SELECT c.id, c.student_id, r.student_nom AS nom, c.status, c.reason, c.author, c.created_at "
                        "FROM attendance_corrections c JOIN attendance_records r "
                        "ON r.session_id = c.session_id AND r.student_id = c.student_id "
                        "WHERE c.session_id = ? ORDER BY c.id", (session_id,))

    def record(self, session_id, student_id):
        return self.one("SELECT * FROM attendance_records WHERE session_id = ? AND student_id = ?", (session_id, student_id))

    def current_session_of(self, famoco_id, room_id, now_text):
        """Appel ouvert lancé par ce terminal, dans sa salle, dont l'activité n'est pas terminée."""
        return self.one("SELECT id FROM attendance_sessions WHERE famoco_id = ? AND room_id = ? AND status = 'open' "
                        "AND activity_ends_at > ? ORDER BY activity_starts_at, id LIMIT 1", (famoco_id, room_id, now_text))


class AttendanceService:
    def __init__(self, settings, epitech: EpitechClient, clock=None, audit_log=None, alerts=None,
                 supervisors=None, badge_failures=None):
        self.audit_log = audit_log
        self.supervisors = supervisors        # Supervisors : badges encadrants
        self.badge_failures = badge_failures  # RateLimiter : badges refusés par terminal
        self.alerts = alerts  # AbsenceAlerts : e-mail à l'étudiant qui accumule les absences non justifiées
        self.settings = settings
        self.repository = AttendanceRepository(settings.db_path)
        self.epitech = epitech
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    # ------------------------------------------------------------------ lecture

    def _famoco_and_room(self, famoco_id):
        famoco = require(self.repository.get("famocos", famoco_id), "Famoco")
        room = self.epitech.get_room(famoco["room_id"])
        if room is None:
            raise DomainError(409, "Famoco associé à une salle absente côté EPITECH")
        return famoco, room

    def room_activities(self, famoco_id, start=None, end=None):
        """Activités de la salle du terminal sur une fenêtre (par défaut : maintenant ± 12 h)."""
        now = self.clock()
        start = start or now - timedelta(hours=12)
        end = end or now + timedelta(hours=12)
        if end <= start or end - start > MAX_WINDOW:
            raise DomainError(422, "Fenêtre invalide : from < to et 7 jours maximum")
        _, room = self._famoco_and_room(famoco_id)
        activities = self.epitech.room_activities_between(room["id"], start, end)
        sessions = self.repository.sessions_for_activities([a["id"] for a in activities])
        early = timedelta(minutes=self.settings.scan_early_minutes)
        suggested = next((a["id"] for a in activities
                          if datetime.fromisoformat(a["starts_at"]) - early <= now < datetime.fromisoformat(a["ends_at"])
                          and sessions.get(a["id"], {}).get("status") != "closed"), None)
        options = self._exit_scan_options([a["id"] for a in activities])
        qr = self.settings.qr_start_required  # le QR-code remplace alors le badge pour OUVRIR l'appel
        return [{**a, "suggested": a["id"] == suggested, "session": sessions.get(a["id"]),
                 "exit_scan": a["id"] in options, "badge_required": self.settings.supervisor_badge_required and not qr,
                 "qr_required": qr}
                for a in activities]

    def _exit_scan_options(self, activity_ids):
        if not activity_ids:
            return set()
        marks = ", ".join("?" for _ in activity_ids)
        rows = self.repository.all(f"SELECT activity_id FROM activity_options WHERE exit_scan = 1 AND activity_id IN ({marks})",
                                   tuple(activity_ids))
        return {r["activity_id"] for r in rows}

    # ------------------------------------------------------------------ badge encadrant

    def _badge(self, supervisor_card, famoco_id, action):
        """Encadrant du badge présenté, ou None s'il n'est pas exigé et pas fourni. 403 si exigé et absent ou inconnu ;
        429 après trop de badges refusés sur ce terminal (on ne devine pas un badge par essais successifs)."""
        if not supervisor_card:
            if self.settings.supervisor_badge_required:
                raise DomainError(403, f"Badge encadrant requis pour {action}")
            return None
        key = f"famoco:{famoco_id}"
        limiter = self.badge_failures
        if limiter is not None and limiter.blocked(key):
            raise DomainError(429, "Trop de badges refusés : patientez avant de réessayer.",
                              headers={"Retry-After": str(limiter.retry_after(key))})
        supervisor = self.supervisors.find(supervisor_card) if self.supervisors else None
        if supervisor is None:
            if limiter is not None:
                limiter.hit(key)
            if self.audit_log:
                self.audit_log.record("supervisor.badge_refused", key, None, None, {"action": action[:40]})
            raise DomainError(403, "Badge encadrant non reconnu")
        return supervisor

    def _summary(self, row):
        return {
            "id": row["id"], "status": row["status"], "room_id": row["room_id"], "famoco_id": row["famoco_id"],
            "started_at": row["started_at"], "ended_at": row["ended_at"],
            "activity": {"id": row["activity_id"], "nom": row["activity_nom"],
                         "starts_at": row["activity_starts_at"], "ends_at": row["activity_ends_at"]},
            "counts": {k: row[k] for k in COUNT_KEYS},
            "exit_scan": bool(row["exit_scan"]),
            "auto_closed": bool(row["auto_closed"]),
            "qr_confirmed_at": row["qr_confirmed_at"],
            "badge_required": self.settings.supervisor_badge_required,
            "opened_by": {"id": row["opened_by_supervisor"], "nom": row["opened_by_nom"]} if row["opened_by_supervisor"] else None,
            "closed_by": {"id": row["closed_by_supervisor"], "nom": row["closed_by_nom"]} if row["closed_by_supervisor"] else None,
        }

    def _counts(self, session_id):
        row = self.repository.session(session_id)
        return {k: row[k] for k in COUNT_KEYS}

    def _device_window_start(self) -> datetime:
        """v6 (audit) : un terminal ne lit que les appels RÉCENTS de sa salle (en cours, ou activité / appel terminés
        depuis moins de max(24 h, OFFLINE_GRACE_HOURS + 1 h)). Un jeton de terminal volé ne donne plus tout l'historique."""
        return self.clock() - timedelta(hours=max(24, self.settings.offline_grace_hours + 1))

    def _recent(self, row) -> bool:
        since = self._device_window_start()
        return (row["status"] == "open" or datetime.fromisoformat(row["activity_ends_at"]) >= since
                or (row["ended_at"] is not None and datetime.fromisoformat(row["ended_at"]) >= since))

    def _scoped_session(self, session_id, room_scope):
        """Session visible pour l'appelant. room_scope = salle du terminal (None pour l'admin).
        Hors périmètre (autre salle, ou appel ancien pour un terminal) : 404, sans révéler que la session existe."""
        row = self.repository.session(session_id)
        if row is None or (room_scope is not None and (row["room_id"] != room_scope or not self._recent(row))):
            raise DomainError(404, "Session d'appel introuvable")
        return row

    def get(self, session_id, room_scope=None):
        row = self._scoped_session(session_id, room_scope)
        try:  # lire une session ne doit jamais dépendre de la disponibilité d'EPITECH
            room = self.epitech.get_room(row["room_id"])
        except DomainError:
            room = None
        room = room or {"id": row["room_id"], "nom": f"Salle {row['room_id']}"}
        records = self.repository.records(session_id)
        if room_scope is not None:  # terminal : jamais le motif d'une correction (parfois médical) ni son auteur
            for record in records:
                record["correction"] = None
        return {**self._summary(row), "salle": room, "records": records}

    def list(self, famoco_id=None, activity_id=None, status=None, limit=100, offset=0, room_scope=None):
        # Clés de filtre fixées ici (jamais issues de la requête) : elles deviennent des noms de colonnes SQL.
        filters = {k: v for k, v in (("famoco_id", famoco_id), ("activity_id", activity_id), ("status", status),
                                     ("room_id", room_scope)) if v is not None}
        recent = utc_text(self._device_window_start()) if room_scope is not None else None
        return [self._summary(row) for row in self.repository.sessions(filters, limit, offset, recent)]

    # ------------------------------------------------------------------ démarrer

    # ------------------------------------------------------------------ connexion automatique

    AUTO_LOOKAHEAD = timedelta(hours=12)

    def auto_connect(self, famoco_id):
        """Connecte le terminal à l'activité de sa salle s'il n'est pas déjà en activité.

        1. Le terminal a un appel ouvert dont l'activité n'est pas finie -> il y reste (`already_in_session`).
        2. Sinon, première activité de sa salle qui commence dans moins de SCAN_EARLY_MINUTES (15 min) ou qui a
           déjà commencé sans être finie, et dont l'appel n'est pas terminé -> appel démarré (`started`) ou
           rejoint s'il a été ouvert par un autre terminal de la salle (`joined`).
        3. Sinon `none`, avec la prochaine activité et l'heure à laquelle la connexion se fera.
        Les appels réseau vers EPITECH sont faits avant toute écriture (comme pour start)."""
        now = self.clock()
        early = timedelta(minutes=self.settings.scan_early_minutes)
        _, room = self._famoco_and_room(famoco_id)
        current = self.repository.current_session_of(famoco_id, room["id"], utc_text(now))
        if current is not None:
            return self._auto("already_in_session", "Appel déjà en cours sur ce terminal",
                              self.get(current["id"], room_scope=room["id"]))
        activities = self.epitech.room_activities_between(room["id"], now, now + self.AUTO_LOOKAHEAD)
        sessions = self.repository.sessions_for_activities([a["id"] for a in activities])
        open_to_call = [a for a in activities if sessions.get(a["id"], {}).get("status") != "closed"]
        due = [a for a in open_to_call
               if datetime.fromisoformat(a["starts_at"]) - early <= now < datetime.fromisoformat(a["ends_at"])]
        if due and self.settings.qr_start_required and sessions.get(due[0]["id"], {}).get("status") != "open":
            # L'appel s'ouvre seulement quand le responsable a scanné son QR-code : d'ici là, le terminal attend.
            activity = due[0]
            invitation = qr_start.invitation(self.repository.path, activity["id"])
            if invitation is None or invitation["status"] != "confirmed":
                return {**self._auto("qr_required", qr_start.waiting_message(invitation, activity["nom"])),
                        "next_activity": {k: activity[k] for k in ("id", "nom", "starts_at", "ends_at")}}
        elif due and self.settings.supervisor_badge_required and sessions.get(due[0]["id"], {}).get("status") != "open":
            # Ouvrir un appel exige un encadrant : le terminal l'annonce, l'encadrant badge pour commencer.
            activity = due[0]
            return {**self._auto("badge_required", f"Badgez votre carte encadrant pour ouvrir « {activity['nom']} »"),
                    "next_activity": {k: activity[k] for k in ("id", "nom", "starts_at", "ends_at")}}
        if due:
            activity = due[0]
            try:
                session, created = self.start(famoco_id, activity["id"], auto=True)
            except DomainError as error:
                if error.status != 409:  # appel terminé entre-temps par un autre terminal : rien à rejoindre
                    raise
            else:
                return self._auto("started" if created else "joined",
                                  f"Connecté automatiquement à « {activity['nom']} »", session)
        upcoming = next((a for a in open_to_call if datetime.fromisoformat(a["starts_at"]) > now), None)
        if upcoming is None:
            return self._auto("none", "Aucune activité à venir dans cette salle")
        connect_at = datetime.fromisoformat(upcoming["starts_at"]) - early
        return {**self._auto("none", f"Prochaine activité : « {upcoming['nom']} »"),
                "next_activity": {k: upcoming[k] for k in ("id", "nom", "starts_at", "ends_at")},
                "connect_at": utc_text(connect_at)}

    @staticmethod
    def _auto(status, message, session=None):
        return {"status": status, "message": message, "session": session, "next_activity": None, "connect_at": None}

    # ------------------------------------------------------------------ démarrer (suite)

    def start(self, famoco_id, activity_id, auto=False, supervisor_card=None):
        """Renvoie (session, créée ?). Idempotent : une session ouverte existante est renvoyée telle quelle
        (la rejoindre n'exige pas de badge ; l'ouvrir, si SUPERVISOR_BADGE_REQUIRED)."""
        famoco, room = self._famoco_and_room(famoco_id)
        existing = self.repository.session_by_activity(activity_id)
        if existing is not None:
            return self._existing(existing, room["id"]), False
        qr = self.settings.qr_start_required
        # Avec le QR-code, c'est lui qui autorise l'ouverture (un badge présenté reste vérifié).
        supervisor = None if qr and not supervisor_card else self._badge(supervisor_card, famoco_id, "ouvrir l'appel")
        activity = self.epitech.get_activity(activity_id)
        if activity is None:
            raise DomainError(404, "Activité introuvable")
        if activity["room_id"] != room["id"]:
            raise DomainError(409, "Cette activité a lieu dans une autre salle que ce terminal")
        self._check_call_window(activity)
        qr_confirmed_at = None
        if qr:  # vérifié APRÈS la salle : un terminal n'apprend rien des QR-codes des autres salles
            invitation = qr_start.invitation(self.repository.path, activity_id)
            if invitation is None or invitation["status"] != "confirmed":
                raise DomainError(409, qr_start.START_REFUSED)
            qr_confirmed_at = invitation["confirmed_at"]
        students = self.epitech.registrations(activity_id)  # appel réseau AVANT la transaction
        try:
            with connect(self.repository.path) as connection:
                connection.execute("BEGIN IMMEDIATE")
                cursor = connection.execute(
                    "INSERT INTO attendance_sessions (activity_id, activity_nom, activity_starts_at, activity_ends_at, "
                    "room_id, famoco_id, started_at, opened_by_supervisor, qr_confirmed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (activity["id"], activity["nom"], activity["starts_at"], activity["ends_at"],
                     room["id"], famoco["id"], utc_text(self.clock()), supervisor["id"] if supervisor else None,
                     qr_confirmed_at))
                connection.executemany(
                    "INSERT INTO attendance_records (session_id, student_id, student_nom) VALUES (?, ?, ?)",
                    [(cursor.lastrowid, s["student_id"], s["nom"]) for s in students])
                session_id = cursor.lastrowid
        except sqlite3.IntegrityError:
            # Un autre terminal a démarré le même appel au même moment : on le rejoint.
            existing = self.repository.session_by_activity(activity_id)
            if existing is None:
                raise
            return self._existing(existing, room["id"]), False
        if self.audit_log:
            self.audit_log.record("session.started", f"famoco:{famoco['id']}", f"session:{session_id}", None,
                                  {"activity_id": activity_id, "room_id": room["id"], "registered": len(students),
                                   "auto": auto, "supervisor_id": supervisor["id"] if supervisor else None,
                                   **({"qr": True} if qr else {})})
        return self.get(session_id, room_scope=room["id"]), True

    def _check_call_window(self, activity):
        """Un appel ne s'OUVRE que dans la fenêtre de l'activité : de SCAN_EARLY_MINUTES avant son début jusqu'à sa fin
        (même fenêtre que la connexion automatique et le QR-code). Sans cette règle, l'écran de choix (jours précédents /
        suivants) permettait d'ouvrir l'appel d'hier — aussitôt fermé par la tâche de fond, tous les inscrits absents et
        alertés par e-mail — ou celui de la semaine prochaine, où l'on pouvait badger des jours à l'avance."""
        now = self.clock()
        opens = datetime.fromisoformat(activity["starts_at"]) - timedelta(minutes=self.settings.scan_early_minutes)
        if now >= datetime.fromisoformat(activity["ends_at"]):
            raise DomainError(409, "Cette activité est terminée : son appel ne peut plus être ouvert "
                                   "(les présences se corrigent depuis l'administration)")
        if now < opens:
            local = opens.astimezone(qr_start.zone(self.settings.alert_timezone))
            day = "" if local.date() == now.astimezone(local.tzinfo).date() else f"le {local:%d/%m} "
            raise DomainError(409, f"Trop tôt : l'appel de « {activity['nom']} » s'ouvre {day}à {local:%H:%M} "
                                   f"({self.settings.scan_early_minutes} min avant le début)")

    def _existing(self, row, room_id):
        # Même réponse que pour une activité d'une autre salle sans appel : un terminal n'apprend
        # rien (ni contenu, ni existence, ni statut) des appels d'une autre salle.
        if row["room_id"] != room_id:
            raise DomainError(409, "Cette activité a lieu dans une autre salle que ce terminal")
        if row["status"] == "closed":
            raise DomainError(409, "L'appel de cette activité est déjà terminé")
        return self.get(row["id"], room_scope=room_id)

    # ------------------------------------------------------------------ scanner

    def _scan_result(self, status, card_id, session_id, student=None, scanned_at=None, late_minutes=None, offline=False):
        message = MESSAGES[status]
        if late_minutes and status in ("accepted", "already_scanned"):
            message += f" — en retard ({late_minutes} min)"
        return {"status": "accepted" if status == "accepted_after_close" else status, "message": message,
                "card_id": card_id, "student": {"id": student["id"], "nom": student["nom"]} if student else None,
                "scanned_at": scanned_at, "late_minutes": late_minutes, "offline": offline,
                "counts": self._counts(session_id)}

    def _read_time(self, session, read_at):
        """Heure retenue pour la présence. En ligne : l'heure du serveur. Hors ligne : l'heure de lecture donnée par le
        terminal, ramenée entre l'ouverture de l'appel et maintenant (une horloge de terminal décalée ne peut ni
        antidater un scan avant l'appel, ni le dater dans le futur)."""
        now = self.clock()
        if read_at is None:
            return now
        started = datetime.fromisoformat(session["started_at"])
        return min(max(read_at.astimezone(timezone.utc), started), now)

    @staticmethod
    def _late_reference(session) -> str:
        """Début retenu pour le retard : l'heure prévue, ou celle où le responsable a lancé l'appel (QR-code) s'il
        est arrivé après : les étudiants qui l'attendaient ne sont pas « en retard »."""
        starts, confirmed = session["activity_starts_at"], session.get("qr_confirmed_at")
        if confirmed and datetime.fromisoformat(confirmed) > datetime.fromisoformat(starts):
            return confirmed
        return starts

    def _late_minutes(self, starts_at_text, scanned: datetime):
        delay = scanned - datetime.fromisoformat(starts_at_text)
        if delay <= timedelta(minutes=self.settings.late_after_minutes):
            return None
        return max(1, int(delay.total_seconds() // 60))

    def _late_sync_allowed(self, session, read_at) -> bool:
        """Scan hors ligne arrivé après la clôture : accepté s'il a été lu AVANT la fin de l'appel et transmis
        moins de OFFLINE_GRACE_HOURS après (sinon `session_closed`, à corriger à la main)."""
        if read_at is None or session["status"] != "closed" or not session["ended_at"]:
            return False
        ended = datetime.fromisoformat(session["ended_at"])
        return (read_at.astimezone(timezone.utc) <= ended + CLOCK_SKEW
                and self.clock() - ended <= timedelta(hours=self.settings.offline_grace_hours))

    def scan(self, session_id, card_id, room_scope=None, read_at=None, actor="admin"):
        session = self._scoped_session(session_id, room_scope)
        offline = read_at is not None
        if session["status"] == "closed" and not self._late_sync_allowed(session, read_at):
            return self._scan_result("session_closed", card_id, session_id, offline=offline)
        student = self.epitech.student_by_card(card_id)
        if student is None:
            return self._scan_result("unknown_card", card_id, session_id, offline=offline)  # règle 4 : rien n'est créé
        if self.repository.record(session_id, student["id"]) is None:
            # Pas dans la liste du démarrage : inscription tardive ? On vérifie auprès d'EPITECH (hors transaction).
            if not self.epitech.is_registered(student["id"], session["activity_id"]):
                return self._scan_result("not_registered", card_id, session_id, student, offline=offline)
        when = self._read_time(session, read_at)
        late = self._late_minutes(self._late_reference(session), when)
        now = utc_text(when)
        with connect(self.repository.path) as connection:
            connection.execute("BEGIN IMMEDIATE")  # sérialise scans, clôture et corrections
            current = dict(connection.execute("SELECT status, started_at, ended_at FROM attendance_sessions WHERE id = ?",
                                              (session_id,)).fetchone())
            if current["status"] == "closed":
                if self._late_sync_allowed(current, read_at):
                    result, now, late = self._sync_after_close(connection, session_id, student, now, actor)
                else:
                    result = "session_closed"
            else:
                record = connection.execute("SELECT status, scanned_at, late_minutes FROM attendance_records "
                                            "WHERE session_id = ? AND student_id = ?", (session_id, student["id"])).fetchone()
                if record is None:
                    connection.execute("INSERT INTO attendance_records (session_id, student_id, student_nom, status, scanned_at, "
                                       "late_minutes, offline) VALUES (?, ?, ?, 'present', ?, ?, ?)",
                                       (session_id, student["id"], student["nom"], now, late, int(offline)))
                    result = "accepted"
                elif record["status"] == "present":
                    result, now, late = "already_scanned", record["scanned_at"], record["late_minutes"]
                else:
                    connection.execute("UPDATE attendance_records SET status = 'present', scanned_at = ?, late_minutes = ?, "
                                       "offline = ? WHERE session_id = ? AND student_id = ? AND status = 'pending'",
                                       (now, late, int(offline), session_id, student["id"]))
                    result = "accepted"
        if result == "accepted_after_close" and self.audit_log:
            self.audit_log.record("attendance.corrected", actor, f"session:{session_id}", None,
                                  {"student_id": student["id"], "status": "present", "offline": True})
        if result == "session_closed":
            return self._scan_result(result, card_id, session_id, offline=offline)
        return self._scan_result(result, card_id, session_id, student, now, late, offline)

    def _sync_after_close(self, connection, session_id, student, read_text, actor):
        """Dans la transaction du scan : transforme un scan hors ligne tardif en correction « présent »."""
        record = connection.execute("SELECT status, scanned_at, late_minutes, correction_at FROM attendance_effective "
                                    "WHERE session_id = ? AND student_id = ?", (session_id, student["id"])).fetchone()
        if record is None:  # inscrit après la clôture : rien à corriger automatiquement
            return "session_closed", None, None
        if record["status"] == "present":
            return "already_scanned", record["scanned_at"] or record["correction_at"], record["late_minutes"]
        connection.execute("INSERT INTO attendance_corrections (session_id, student_id, status, reason, author, created_at) "
                           "VALUES (?, ?, 'present', ?, ?, ?)",
                           (session_id, student["id"], f"Scan hors ligne lu à {read_text[11:16]} UTC, transmis après la fin "
                            "de l'appel", actor[:64], utc_text(self.clock())))
        return "accepted_after_close", read_text, None

    # ------------------------------------------------------------------ présence sans carte

    def manual(self, session_id, student_id, room_scope, actor, famoco_id, supervisor_card=None):
        """Carte oubliée ou illisible : l'encadrant valide la présence d'un étudiant de la liste, depuis le terminal.
        Pendant l'appel seulement (après : correction depuis l'admin). Méthode « manual », tracée dans l'audit."""
        session = self._scoped_session(session_id, room_scope)
        if session["status"] == "closed":
            raise DomainError(409, "L'appel est terminé : corriger la présence depuis l'administration")
        supervisor = self._badge(supervisor_card, famoco_id, "valider une présence sans carte")
        now_dt = self.clock()
        now = utc_text(now_dt)
        late = self._late_minutes(self._late_reference(session), now_dt)
        with connect(self.repository.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT status FROM attendance_sessions WHERE id = ?", (session_id,)).fetchone()[0] == "closed":
                raise DomainError(409, "L'appel est terminé : corriger la présence depuis l'administration")
            record = connection.execute("SELECT student_nom, status, scanned_at, late_minutes FROM attendance_records "
                                        "WHERE session_id = ? AND student_id = ?", (session_id, student_id)).fetchone()
            if record is None:
                raise DomainError(404, "Cet étudiant ne fait pas partie de la liste de cet appel")
            if record["status"] == "present":
                result, now, late = "already_scanned", record["scanned_at"], record["late_minutes"]
            else:
                connection.execute("UPDATE attendance_records SET status = 'present', scanned_at = ?, late_minutes = ?, "
                                   "method = 'manual', manual_by = ? WHERE session_id = ? AND student_id = ? AND status = 'pending'",
                                   (now, late, supervisor["id"] if supervisor else None, session_id, student_id))
                result = "accepted"
        if result == "accepted" and self.audit_log:
            self.audit_log.record("attendance.manual", actor, f"session:{session_id}", None,
                                  {"student_id": student_id, "supervisor_id": supervisor["id"] if supervisor else None})
        out = self._scan_result(result, "", session_id, {"id": student_id, "nom": record["student_nom"]}, now, late)
        if result == "accepted":
            out["message"] = out["message"].replace("Présence enregistrée", "Présence validée sans carte", 1)
        return {**out, "method": "manual"}

    # ------------------------------------------------------------------ pointage de sortie

    def _exit_result(self, status, card_id, session_id, student=None, left_at=None, early=None):
        message = EXIT_MESSAGES[status]
        if status == "left" and early:
            message = f"Départ anticipé : {early} min avant la fin"
        return {"status": status, "message": message, "card_id": card_id,
                "student": {"id": student["id"], "nom": student["nom"]} if student else None,
                "left_at": left_at, "early_leave_minutes": early, "counts": self._counts(session_id)}

    def exit_scan(self, session_id, card_id, room_scope=None, read_at=None):
        """2ᵉ scan d'un étudiant présent, si l'option « pointage de sortie » de l'activité est activée."""
        session = self._scoped_session(session_id, room_scope)
        if session["status"] == "closed":
            return self._exit_result("session_closed", card_id, session_id)
        if not session["exit_scan"]:
            return self._exit_result("exit_disabled", card_id, session_id)
        student = self.epitech.student_by_card(card_id)
        if student is None:
            return self._exit_result("unknown_card", card_id, session_id)
        when = self._read_time(session, read_at)
        ends = datetime.fromisoformat(session["activity_ends_at"])
        early_delta = ends - when
        early = (max(1, int(early_delta.total_seconds() // 60))
                 if early_delta > timedelta(minutes=self.settings.early_leave_minutes) else None)
        with connect(self.repository.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT status FROM attendance_sessions WHERE id = ?", (session_id,)).fetchone()[0] == "closed":
                return self._exit_result("session_closed", card_id, session_id)
            record = connection.execute("SELECT status, left_at, early_leave_minutes FROM attendance_records "
                                        "WHERE session_id = ? AND student_id = ?", (session_id, student["id"])).fetchone()
            if record is None:
                result = "not_registered"
            elif record["status"] != "present":
                result = "not_present"
            elif record["left_at"]:
                return self._exit_result("already_left", card_id, session_id, student, record["left_at"],
                                         record["early_leave_minutes"])
            else:
                connection.execute("UPDATE attendance_records SET left_at = ?, early_leave_minutes = ? "
                                   "WHERE session_id = ? AND student_id = ?", (utc_text(when), early, session_id, student["id"]))
                result = "left"
        if result != "left":
            return self._exit_result(result, card_id, session_id, student)
        return self._exit_result("left", card_id, session_id, student, utc_text(when), early)

    # ------------------------------------------------------------------ corriger (après clôture)

    @staticmethod
    def _correction_conflict(current, target):
        if target == "present" and current["status"] == "present":
            return "Cet étudiant est déjà présent"
        if target == "justified" and current["status"] == "present":
            return "Cet étudiant est présent : il n'y a pas d'absence à justifier"
        if target == "justified" and current["justified"]:
            return "Cette absence est déjà justifiée"
        if target == "absent" and current["status"] == "absent" and not current["justified"]:
            return "Cet étudiant est déjà absent (non justifié)"
        return None

    def correct(self, session_id, student_id, status, reason, author):
        """Ajoute une correction sur un appel TERMINÉ. Rien n'est modifié ni supprimé : la dernière correction fait foi.
        409 si l'appel est en cours ou si la correction ne change rien ; 404 si l'étudiant n'est pas dans l'appel."""
        session = self._scoped_session(session_id, None)
        if session["status"] != "closed":
            raise DomainError(409, "Appel en cours : scanner la carte, la correction se fait après la fin de l'appel")
        with connect(self.repository.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("SELECT status, justified FROM attendance_effective WHERE session_id = ? "
                                         "AND student_id = ?", (session_id, student_id)).fetchone()
            if current is None:
                raise DomainError(404, "Cet étudiant ne fait pas partie de cet appel")
            conflict = self._correction_conflict(current, status)
            if conflict:
                raise DomainError(409, conflict)
            previous = "justified" if current["justified"] else current["status"]
            connection.execute("INSERT INTO attendance_corrections (session_id, student_id, status, reason, author, created_at) "
                               "VALUES (?, ?, ?, ?, ?, ?)",
                               (session_id, student_id, status, reason, author[:64], utc_text(self.clock())))
        if self.audit_log:  # le motif (parfois médical) reste dans la table, pas dans le journal
            self.audit_log.record("attendance.corrected", author, f"session:{session_id}", None,
                                  {"student_id": student_id, "from": previous, "status": status})
        if status == "absent":
            self._check_alerts([student_id], author)
        return self.get(session_id)

    def corrections(self, session_id, room_scope=None):
        self._scoped_session(session_id, room_scope)
        return self.repository.corrections(session_id)

    # ------------------------------------------------------------------ terminer

    def close(self, session_id, room_scope=None, closed_by="admin", supervisor_card=None, famoco_id=None, auto=False):
        """Clôture atomique et idempotente. Renvoie (session, déjà_clôturée ?).
        Un appel déjà terminé est renvoyé tel quel, sans badge (relance après une réponse perdue).
        `auto=True` : fermeture d'un appel oublié par le serveur (jamais exposé aux clients HTTP : pas de badge)."""
        session = self._scoped_session(session_id, room_scope)
        if session["status"] == "closed":
            return self.get(session_id, room_scope=room_scope), True
        supervisor = None if auto else self._badge(supervisor_card, famoco_id or session["famoco_id"], "terminer l'appel")
        # Liste à jour des inscrits (lecture seule, hors transaction). Si EPITECH ne répond pas : 503, rien ne change.
        students = self.epitech.registrations(session["activity_id"])
        with connect(self.repository.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            status = connection.execute("SELECT status FROM attendance_sessions WHERE id = ?", (session_id,)).fetchone()[0]
            if status == "closed":
                already = True
            else:
                already = False
                connection.executemany(
                    "INSERT OR IGNORE INTO attendance_records (session_id, student_id, student_nom) VALUES (?, ?, ?)",
                    [(session_id, s["student_id"], s["nom"]) for s in students])
                connection.execute("UPDATE attendance_records SET status = 'absent' WHERE session_id = ? AND status = 'pending'",
                                   (session_id,))
                connection.execute("UPDATE attendance_sessions SET status = 'closed', ended_at = ?, closed_by_supervisor = ?, "
                                   "auto_closed = ? WHERE id = ?",
                                   (utc_text(self.clock()), supervisor["id"] if supervisor else None, int(auto), session_id))
        if not already:
            if self.audit_log:
                details = {"supervisor_id": supervisor["id"]} if supervisor else {}
                if auto:
                    details["auto"] = True
                self.audit_log.record("session.closed", closed_by, f"session:{session_id}", None, details or None)
            absent = [r["student_id"] for r in self.repository.records(session_id) if r["status"] == "absent"]
            self._check_alerts(absent, closed_by)
        return self.get(session_id, room_scope=room_scope), already

    def auto_close_overdue(self) -> dict:
        """Termine les appels encore ouverts AUTO_CLOSE_AFTER_MINUTES après la fin de leur activité.
        EPITECH injoignable pour un appel : il reste ouvert, nouvel essai au tour suivant (rien n'est à moitié écrit)."""
        result = {"closed": [], "failed": []}
        delay = self.settings.auto_close_after_minutes
        if delay <= 0:
            return result
        limit = self.clock() - timedelta(minutes=delay)
        rows = self.repository.all("SELECT id, activity_ends_at FROM attendance_sessions WHERE status = 'open' ORDER BY id")
        for row in rows:
            if datetime.fromisoformat(row["activity_ends_at"]) > limit:
                continue
            try:
                _, already = self.close(row["id"], closed_by="system", auto=True)
            except DomainError as error:
                logger.warning("Fermeture automatique de l'appel %s impossible : %s", row["id"], error.detail)
                result["failed"].append(row["id"])
                continue
            if not already:
                result["closed"].append(row["id"])
        return result

    def _check_alerts(self, student_ids, triggered_by):
        """Après l'écriture : une erreur ici ne doit jamais annuler ni faire échouer la clôture ou la correction."""
        if self.alerts is None or not student_ids:
            return
        try:
            self.alerts.evaluate(student_ids, triggered_by)
        except Exception:  # noqa: BLE001
            logger.exception("Alertes d'absences : évaluation impossible (session non affectée)")
