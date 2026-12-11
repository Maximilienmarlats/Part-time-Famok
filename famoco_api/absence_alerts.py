"""Alertes d'absences : e-mail automatique à l'étudiant qui accumule les absences NON justifiées.

Règle (réglages dans config.py) :
1. décompte = absences non justifiées des appels TERMINÉS dont l'activité a commencé dans les
   ABSENCE_ALERT_WINDOW_DAYS derniers jours (statut effectif : une correction « justifiée » ou « présent » le retire) ;
2. décompte >= ABSENCE_ALERT_THRESHOLD -> une alerte est enregistrée, sauf si l'étudiant en a déjà reçu une
   depuis moins de ABSENCE_ALERT_COOLDOWN_DAYS, ou s'il n'a pas de nouvelle absence depuis la dernière alerte ;
3. vérifié à la fin de chaque appel (étudiants absents) et après une correction « absent » ;
4. l'envoi se fait APRÈS la réponse HTTP (le terminal n'attend jamais le serveur de mail), depuis une file en base :
   une panne SMTP ou EPITECH ne fait rien perdre, l'alerte reste « failed » et sera retentée.

Données personnelles : l'adresse e-mail est lue chez EPITECH au moment de l'envoi et n'est jamais stockée ;
le journal d'audit ne contient ni adresse ni contenu du message.
"""
import logging
import smtplib
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from common.database import connect
from common.errors import DomainError
from common.security import valid_address
from famoco_api.attendance import utc_text

logger = logging.getLogger(__name__)
MAX_AUTO_ATTEMPTS = 5   # au-delà, seul l'admin relance (POST /absence-alerts/dispatch)
SUBJECT = "Absences non justifiées : merci de contacter la pédagogie"


class SmtpMailer:
    """Envoi SMTP (bibliothèque standard). Chiffrement STARTTLS ou SSL avec vérification du certificat."""

    def __init__(self, settings, timeout: float = 15.0):
        self.settings, self.timeout = settings, timeout

    def send(self, to: str, subject: str, body: str, reply_to: str | None = None, html: str | None = None,
             inline_images: tuple = ()) -> None:
        """`html` + `inline_images` [(cid, octets PNG)] : version HTML avec images intégrées (QR-code de démarrage)."""
        s = self.settings
        if not valid_address(to) or (reply_to and not valid_address(reply_to)):
            raise ValueError("adresse e-mail invalide")
        message = EmailMessage()
        message["From"] = s.smtp_from
        message["To"] = to
        message["Subject"] = subject
        message["Message-ID"] = make_msgid(domain=s.smtp_from.rsplit("@", 1)[-1].strip(">"))
        if reply_to:
            message["Reply-To"] = reply_to
        message["Auto-Submitted"] = "auto-generated"  # RFC 3834 : pas de réponse automatique en retour
        message.set_content(body)
        if html:
            message.add_alternative(html, subtype="html")
            for cid, data in inline_images:
                message.get_payload()[-1].add_related(data, maintype="image", subtype="png", cid=f"<{cid}>",
                                                      disposition="inline", filename="qr-code.png")
        context = ssl.create_default_context()
        if s.smtp_security == "ssl":
            client = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=self.timeout, context=context)
        else:
            client = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=self.timeout)
        with client:
            if s.smtp_security == "starttls":
                client.starttls(context=context)
            if s.smtp_user:
                client.login(s.smtp_user, s.smtp_password)
            client.send_message(message)


def tz(name: str):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("ALERT_TIMEZONE inconnu (%s) : dates en UTC dans les e-mails", name)
        return timezone.utc


class AbsenceAlerts:
    def __init__(self, settings, epitech, mailer=None, audit_log=None, clock=None):
        self.settings = settings
        self.epitech = epitech
        self.mailer = mailer
        self.audit_log = audit_log
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._dispatch_lock = threading.Lock()  # un seul envoi à la fois : jamais deux e-mails pour la même alerte

    @property
    def enabled(self) -> bool:
        return self.settings.absence_alert_threshold > 0

    def _window_start(self, now):
        return now - timedelta(days=self.settings.absence_alert_window_days)

    @staticmethod
    def _absences(connection, student_id, since_text):
        return [dict(row) for row in connection.execute(
            "SELECT s.id AS session_id, s.activity_nom AS nom, s.activity_starts_at AS starts_at, "
            "s.ended_at, r.correction_at FROM attendance_effective r JOIN attendance_sessions s ON s.id = r.session_id "
            "WHERE r.student_id = ? AND s.status = 'closed' AND r.status = 'absent' AND r.justified = 0 "
            "AND s.activity_starts_at >= ? ORDER BY s.activity_starts_at, s.id", (student_id, since_text))]

    @staticmethod
    def _known_since(absence) -> datetime:
        """Moment où cette absence a été constatée : fin de l'appel, ou correction « absent » faite après.
        (Comparer seulement les nombres d'absences ratait le cas où une ancienne absence sort de la fenêtre pendant
        qu'une nouvelle arrive : même total, mais une absence nouvelle, donc une nouvelle alerte due.)"""
        moments = [absence["ended_at"], absence["correction_at"]]
        return max(datetime.fromisoformat(m) for m in moments if m)

    # ------------------------------------------------------------------ décision

    def evaluate(self, student_ids, triggered_by: str) -> list[int]:
        """Enregistre une alerte pour chaque étudiant qui atteint le seuil. Base Famoco seule (aucun réseau) :
        appelée juste après la clôture d'un appel, elle ne la ralentit pas. Renvoie les alertes créées."""
        if not self.enabled or not student_ids:
            return []
        now = self.clock()
        since_text = utc_text(self._window_start(now))
        cooldown = timedelta(days=self.settings.absence_alert_cooldown_days)
        created = []
        with connect(self.settings.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")  # deux clôtures simultanées ne créent pas deux alertes
            for student_id in sorted(set(student_ids)):
                absences = self._absences(connection, student_id, since_text)
                if len(absences) < self.settings.absence_alert_threshold:
                    continue
                last = connection.execute("SELECT absences, created_at FROM absence_alerts WHERE student_id = ? "
                                          "ORDER BY id DESC LIMIT 1", (student_id,)).fetchone()
                if last is not None:
                    last_at = datetime.fromisoformat(last["created_at"])
                    if now - last_at < cooldown:
                        continue  # déjà prévenu récemment
                    if not any(self._known_since(a) > last_at for a in absences):
                        continue  # aucune absence nouvelle depuis la dernière alerte
                nom = connection.execute("SELECT student_nom FROM attendance_records WHERE student_id = ? "
                                         "ORDER BY id DESC LIMIT 1", (student_id,)).fetchone()[0]
                cursor = connection.execute(
                    "INSERT INTO absence_alerts (student_id, student_nom, absences, window_start, triggered_by, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)", (student_id, nom, len(absences), since_text, triggered_by[:64], utc_text(now)))
                created.append(cursor.lastrowid)
        for alert_id in created:
            if self.audit_log:
                self.audit_log.record("absence_alert.created", triggered_by, f"alert:{alert_id}", None)
        return created

    # ------------------------------------------------------------------ message

    def message(self, alert: dict, absences: list[dict]) -> tuple[str, str]:
        zone = tz(self.settings.alert_timezone)
        lines = []
        for a in absences:
            start = datetime.fromisoformat(a["starts_at"]).astimezone(zone)
            lines.append(f"  - {a['nom']} : {start.strftime('%d/%m/%Y à %H:%M')}")
        pedago = self.settings.pedago_email
        contact = f"l'équipe pédagogique ({pedago})" if pedago else "l'équipe pédagogique"
        body = "\n".join([
            f"Bonjour {alert['student_nom']},",
            "",
            f"Tu as {len(absences)} absences non justifiées sur les {self.settings.absence_alert_window_days} derniers jours :",
            *lines,
            "",
            f"Nous aimerions en parler avec toi : merci de te rapprocher de {contact} dès que possible.",
            "",
            "Si l'une de ces absences est justifiée (certificat médical, convocation…), transmets le justificatif "
            "à la pédagogie : elle sera retirée du décompte.",
            "",
            "Ce message est envoyé automatiquement par le système d'appel Famoco." +
            (" Pour répondre, écris à la pédagogie : la réponse à ce message lui est adressée." if pedago else ""),
        ])
        return SUBJECT, body

    def preview(self, alert_id: int) -> dict:
        alert = self._alert(alert_id)
        with connect(self.settings.db_path) as connection:
            absences = self._absences(connection, alert["student_id"], alert["window_start"])
        subject, body = self.message(alert, absences)
        return {"id": alert_id, "subject": subject, "body": body, "reply_to": self.settings.pedago_email or None}

    def _alert(self, alert_id):
        with connect(self.settings.db_path) as connection:
            row = connection.execute("SELECT * FROM absence_alerts WHERE id = ?", (alert_id,)).fetchone()
        if row is None:
            raise DomainError(404, "Alerte introuvable")
        return dict(row)

    # ------------------------------------------------------------------ envoi

    def _finish(self, alert_id, status, error=None, attempted=True):
        with connect(self.settings.db_path) as connection:
            connection.execute(
                "UPDATE absence_alerts SET status = ?, error = ?, sent_at = ?, attempts = attempts + ? WHERE id = ?",
                (status, error[:300] if error else None, utc_text(self.clock()) if status == "sent" else None,
                 1 if attempted else 0, alert_id))
        if self.audit_log and status in ("sent", "failed"):
            self.audit_log.record(f"absence_alert.{status}", "system", f"alert:{alert_id}", None)

    def dispatch(self, retry_all_failed: bool = False) -> dict:
        """Envoie les alertes en attente (et retente les échecs : automatiquement jusqu'à MAX_AUTO_ATTEMPTS essais,
        sans limite quand l'admin le demande). Ne lève jamais d'exception : chaque alerte porte son résultat."""
        counts = {"sent": 0, "failed": 0, "skipped": 0}
        with self._dispatch_lock:
            with connect(self.settings.db_path) as connection:
                rows = [dict(r) for r in connection.execute(
                    "SELECT * FROM absence_alerts WHERE status = 'pending' OR (status = 'failed' AND (? OR attempts < ?)) "
                    "ORDER BY id", (int(retry_all_failed), MAX_AUTO_ATTEMPTS))]
            for alert in rows:
                status = self._send_one(alert)
                counts[status] += 1
        return counts

    def _send_one(self, alert) -> str:
        if self.mailer is None:
            self._finish(alert["id"], "skipped", "Envoi désactivé : SMTP_HOST n'est pas configuré", attempted=False)
            return "skipped"
        with connect(self.settings.db_path) as connection:
            absences = self._absences(connection, alert["student_id"], alert["window_start"])
        if len(absences) < self.settings.absence_alert_threshold:
            self._finish(alert["id"], "skipped", "Absences justifiées depuis : sous le seuil, e-mail non envoyé", attempted=False)
            return "skipped"
        try:
            student = self.epitech.get_student(alert["student_id"])
        except DomainError as error:
            self._finish(alert["id"], "failed", f"EPITECH : {error.detail}")
            return "failed"
        if not student or not student.get("email"):
            self._finish(alert["id"], "skipped", "Aucune adresse e-mail connue chez EPITECH pour cet étudiant", attempted=False)
            return "skipped"
        subject, body = self.message(alert, absences)
        try:
            self.mailer.send(student["email"], subject, body, reply_to=self.settings.pedago_email or None)
        except Exception as error:  # noqa: BLE001 — toute panne d'envoi est enregistrée, jamais propagée
            logger.warning("alerte %s : envoi impossible (%s)", alert["id"], type(error).__name__)
            detail = str(error).replace(student["email"], "<adresse de l'étudiant>")  # l'adresse n'est jamais stockée
            self._finish(alert["id"], "failed", f"Envoi impossible : {type(error).__name__}: {detail}")
            return "failed"
        self._finish(alert["id"], "sent")
        return "sent"

    # ------------------------------------------------------------------ lecture

    def list(self, status=None, student_id=None, limit=100, offset=0):
        where, values = [], []
        if status:
            where.append("status = ?")
            values.append(status)
        if student_id:
            where.append("student_id = ?")
            values.append(student_id)
        sql = ("SELECT id, student_id, student_nom AS nom, absences, window_start, triggered_by, created_at, status, "
               "attempts, sent_at, error FROM absence_alerts" + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY id DESC LIMIT ? OFFSET ?")
        with connect(self.settings.db_path) as connection:
            return [dict(r) for r in connection.execute(sql, (*values, limit, offset))]
