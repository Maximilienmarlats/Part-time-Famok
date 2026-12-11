"""Démarrage de l'appel par QR-code (option QR_START_REQUIRED, v6). Guide : docs/QR_DEMARRAGE.md.

Problème : le terminal ouvrait l'appel tout seul 15 min avant l'activité (connexion automatique). Des étudiants
badgeaient puis repartaient, et une activité « commençait » même si personne n'était là pour la faire.

Fonctionnement :
1. quand l'activité entre dans sa fenêtre (SCAN_EARLY_MINUTES avant le début), la tâche de fond envoie à son
   responsable (adresse fournie par EPITECH, à défaut PEDAGO_EMAIL) un e-mail avec un QR-code personnel ;
2. le responsable le scanne avec son téléphone : une page du serveur Famoco affiche l'activité et un bouton
   « Démarrer l'appel ». Afficher la page ne démarre rien (les antivirus de messagerie qui ouvrent les liens
   ne peuvent donc rien lancer) : seul l'appui sur le bouton (POST) confirme ;
3. seulement ensuite, le terminal de la salle ouvre l'appel (connexion automatique ou COMMENCER). Avant, il affiche
   « En attente du responsable » et ne lit aucune carte : impossible de badger puis de partir avant son arrivée.
   Aucun responsable ne lance l'appel -> aucun appel, donc personne n'est compté absent.

Sécurité : jeton aléatoire de 256 bits ; seule son empreinte SHA-256 est en base ; il ne vaut que pour UNE activité,
de SCAN_EARLY_MINUTES avant le début jusqu'à la fin, et ne sert qu'une fois ; chaque envoi en génère un nouveau
(l'ancien cesse de fonctionner). L'adresse du responsable n'est jamais stockée (relue chez EPITECH à chaque envoi) :
seule sa version masquée l'est, pour l'admin. Le lien est construit avec PUBLIC_URL, jamais avec l'en-tête Host.
"""
import hashlib
import html
import io
import logging
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone
from email.utils import make_msgid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import segno

from common.database import connect
from common.errors import DomainError
from common.security import valid_address

logger = logging.getLogger(__name__)

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")   # secrets.token_urlsafe(32)
MAX_AUTO_ATTEMPTS = 5                                  # envois automatiques ratés avant d'attendre l'admin
RESEND_EVERY = timedelta(minutes=1)                    # « Renvoyer » (admin) : au plus un envoi par minute
STOP_AFTER_FAILURES = 3                                # serveur SMTP en panne : on arrête le tour, reprise au suivant
START_REFUSED = ("L'appel de cette activité s'ouvre quand son responsable a scanné le QR-code reçu par e-mail "
                 "(puis appuyé sur « Démarrer l'appel »).")
PUBLIC_FIELDS = ("id", "activity_id", "room_id", "room_nom", "activity_nom", "activity_starts_at", "activity_ends_at",
                 "recipient_hint",
                 "status", "attempts", "created_at", "sent_at", "confirmed_at", "confirmed_ip", "error")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def mask_address(address: str) -> str:
    """camille.pedago@pedago.example -> c…@pedago.example (assez pour que l'admin reconnaisse le destinataire)."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}…@{domain}"[:120]


def clean(value, limit: int) -> str:
    """Texte venu d'EPITECH placé dans un objet d'e-mail : sans caractère de contrôle, longueur bornée."""
    return _CONTROL.sub(" ", str(value or "")).strip()[:limit]


def zone(name: str):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def invitation(db_path, activity_id: int) -> dict | None:
    """Invitation (QR-code) d'une activité, ou None. Lue par l'appel (attendance.py) avant d'ouvrir une session."""
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM start_invitations WHERE activity_id = ?", (activity_id,)).fetchone()
    return dict(row) if row else None


def waiting_message(row: dict | None, activity_nom: str) -> str:
    """Texte affiché par le terminal tant que le responsable n'a pas lancé l'appel."""
    status = row["status"] if row else "pending"
    if status == "failed":
        return (f"« {activity_nom} » : l'e-mail du QR-code n'a pas pu partir (nouvel essai en cours). "
                "Prévenez la pédagogie si cela dure.")
    if status == "skipped":
        return f"« {activity_nom} » : aucun responsable renseigné, le QR-code ne peut pas partir. Prévenez la pédagogie."
    return (f"En attente du responsable : l'appel de « {activity_nom} » s'ouvre dès qu'il a scanné "
            "le QR-code reçu par e-mail.")


class QrStart:
    def __init__(self, settings, epitech, mailer=None, audit_log=None, clock=None):
        self.settings, self.epitech, self.mailer, self.audit_log = settings, epitech, mailer, audit_log
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()  # tâche de fond et « Renvoyer » (admin) : un seul envoi à la fois

    @property
    def enabled(self) -> bool:
        return self.settings.qr_start_required

    @property
    def _early(self) -> timedelta:
        return timedelta(minutes=self.settings.scan_early_minutes)

    def _audit(self, action, actor, row, ip=None, details=None):
        if self.audit_log:
            self.audit_log.record(action, actor, f"activity:{row['activity_id']}", ip,
                                  {"invitation_id": row["id"], **(details or {})})

    def _row(self, invitation_id: int) -> dict | None:
        with connect(self.settings.db_path) as connection:
            row = connection.execute("SELECT * FROM start_invitations WHERE id = ?", (invitation_id,)).fetchone()
        return dict(row) if row else None

    UPDATABLE = frozenset({"room_id", "room_nom", "activity_nom", "activity_starts_at", "activity_ends_at", "token_hash",
                           "recipient_hint", "status", "attempts", "sent_at", "error"})

    def _update(self, invitation_id: int, **fields) -> int:
        # Noms de colonnes fixés dans ce module, vérifiés sur une liste blanche (jamais issus d'une requête HTTP).
        unknown = set(fields) - self.UPDATABLE
        if unknown:
            raise ValueError(f"colonnes non autorisées : {sorted(unknown)}")
        assignments = ", ".join(f"{name} = ?" for name in fields)
        with connect(self.settings.db_path) as connection:
            return connection.execute(f"UPDATE start_invitations SET {assignments} WHERE id = ? AND status != 'confirmed'",
                                      (*fields.values(), invitation_id)).rowcount

    # ------------------------------------------------------------------ envoi (tâche de fond)

    def _recipient(self, activity: dict) -> str | None:
        for address in (activity.get("responsable_email"), self.settings.pedago_email):
            if address and valid_address(address):
                return address
        return None

    def _rooms_in_use(self) -> list[int]:
        """Salles équipées d'au moins un terminal en service (avec jeton) : ailleurs, aucun appel n'est possible."""
        with connect(self.settings.db_path) as connection:
            return [r[0] for r in connection.execute(
                "SELECT DISTINCT room_id FROM famocos WHERE device_token_hash IS NOT NULL ORDER BY room_id")]

    def dispatch_due(self) -> dict:
        """Un tour : QR-code envoyé pour chaque activité qui entre dans sa fenêtre d'appel (salle équipée, pas encore
        d'appel), et nouvel essai des envois ratés. Ne lève pas d'exception pour une panne EPITECH ou SMTP."""
        counts = {"sent": 0, "failed": 0, "skipped": 0}
        if not self.enabled:
            return counts
        now = self.clock()
        with self._lock:
            failures = 0
            for room_id in self._rooms_in_use():
                try:  # +1 s : une activité qui commence exactement dans SCAN_EARLY_MINUTES est due (borne incluse)
                    activities = self.epitech.room_activities_between(room_id, now, now + self._early + timedelta(seconds=1))
                except DomainError as error:
                    logger.warning("QR-codes : activités de la salle %s illisibles (%s)", room_id, error.detail)
                    continue
                room_name = None
                for activity in activities:
                    if not _parse(activity["starts_at"]) - self._early <= now < _parse(activity["ends_at"]):
                        continue
                    row = self._ensure(activity)
                    if row is None or not self._should_send(row, activity):
                        continue
                    if room_name is None:
                        room_name = self._room_name(room_id)
                    status = self._send(row, activity, room_name)
                    if status:
                        counts[status] += 1
                    failures = failures + 1 if status == "failed" else 0
                    if failures >= STOP_AFTER_FAILURES:
                        logger.warning("QR-codes : %s échecs SMTP de suite, reprise au prochain tour", failures)
                        return counts
        return counts

    def _ensure(self, activity: dict) -> dict | None:
        """Invitation de l'activité (créée au premier passage). None si un appel existe déjà pour elle."""
        with connect(self.settings.db_path) as connection:
            if connection.execute("SELECT 1 FROM attendance_sessions WHERE activity_id = ?", (activity["id"],)).fetchone():
                return None
            connection.execute(
                "INSERT OR IGNORE INTO start_invitations (activity_id, room_id, activity_nom, activity_starts_at, "
                "activity_ends_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (activity["id"], activity["room_id"], activity["nom"], activity["starts_at"], activity["ends_at"],
                 _utc_text(self.clock())))
            row = connection.execute("SELECT * FROM start_invitations WHERE activity_id = ?", (activity["id"],)).fetchone()
        return dict(row)

    def _should_send(self, row: dict, activity: dict) -> bool:
        if row["status"] == "pending":
            return True
        if row["status"] == "failed":
            return row["attempts"] < MAX_AUTO_ATTEMPTS
        if row["status"] == "skipped":  # un responsable a peut-être été renseigné depuis
            return self.mailer is not None and self._recipient(activity) is not None
        return False  # sent, confirmed

    def _room_name(self, room_id: int) -> str:
        try:
            room = self.epitech.get_room(room_id)
        except DomainError:
            room = None
        return room["nom"] if room else f"Salle {room_id}"

    def _send(self, row: dict, activity: dict, room_name: str, actor: str = "system") -> str | None:
        """Nouveau jeton, enregistré AVANT l'envoi (le lien marche dès que l'e-mail arrive), puis e-mail.
        Renvoie sent / failed / skipped, ou None si l'appel a été lancé entre-temps."""
        refreshed = {"room_id": activity["room_id"], "room_nom": room_name, "activity_nom": activity["nom"],
                     "activity_starts_at": activity["starts_at"], "activity_ends_at": activity["ends_at"]}
        recipient = self._recipient(activity)
        if self.mailer is None or recipient is None:
            if self.mailer is None:
                reason = "Envoi impossible : SMTP_HOST n'est pas configuré"
            elif activity.get("responsable_email"):
                reason = "Adresse du responsable invalide chez EPITECH (et PEDAGO_EMAIL vide)"
            else:
                reason = "Aucun responsable renseigné chez EPITECH (et PEDAGO_EMAIL vide)"
            if self._update(row["id"], status="skipped", error=reason, **refreshed) and row["status"] != "skipped":
                self._audit("qr_start.skipped", actor, row)
            return "skipped"
        token = secrets.token_urlsafe(32)
        if not self._update(row["id"], token_hash=token_hash(token), recipient_hint=mask_address(recipient),
                            attempts=row["attempts"] + 1, **refreshed):
            return None
        subject, text, page, png, cid = self.email({**row, **refreshed}, room_name, f"{self.settings.public_url}/qr/{token}")
        try:
            self.mailer.send(recipient, subject, text, reply_to=self.settings.pedago_email or None, html=page,
                             inline_images=((cid, png),))
        except Exception as error:  # noqa: BLE001 — toute panne d'envoi est enregistrée, jamais propagée
            logger.warning("QR-code de l'activité %s : envoi impossible (%s)", activity["id"], type(error).__name__)
            detail = str(error).replace(recipient, "<adresse du responsable>")  # l'adresse n'est jamais stockée
            self._update(row["id"], status="failed", error=f"Envoi impossible : {type(error).__name__}: {detail}"[:300])
            self._audit("qr_start.failed", actor, row, details={"attempt": row["attempts"] + 1})
            return "failed"
        self._update(row["id"], status="sent", sent_at=_utc_text(self.clock()), error=None)
        self._audit("qr_start.sent", actor, row, details={"attempt": row["attempts"] + 1})
        return "sent"

    # ------------------------------------------------------------------ contenu de l'e-mail

    def email(self, row: dict, room_name: str, url: str):
        """(objet, texte, html, png du QR-code, cid). Tout texte venu d'EPITECH est nettoyé ou échappé."""
        local = zone(self.settings.alert_timezone)
        starts, ends = _parse(row["activity_starts_at"]).astimezone(local), _parse(row["activity_ends_at"]).astimezone(local)
        nom, salle = clean(row["activity_nom"], 120), clean(room_name, 60)
        when = f"le {starts:%d/%m} de {starts:%H:%M} à {ends:%H:%M}"
        opens = (starts - self._early).strftime("%H:%M")
        subject = clean(f"Lancer l'appel : {nom} ({salle}, {starts:%H:%M})", 180)
        text = "\n".join([
            "Bonjour,",
            "",
            f"L'appel de « {nom} » (salle {salle}, {when}) ne démarre que lorsque vous le lancez.",
            "",
            "Une fois dans la salle, scannez le QR-code de cet e-mail avec l'appareil photo de votre téléphone, "
            "puis appuyez sur « Démarrer l'appel ». Les étudiants pourront alors badger sur le Famoco de la salle.",
            "",
            f"Lien (si le QR-code ne s'affiche pas) : {url}",
            "",
            f"Ce lien est personnel : ne le transférez pas. Il ne sert qu'à cette activité, de {opens} à {ends:%H:%M}.",
            "Si vous n'êtes pas responsable de cette activité, ignorez ce message et prévenez la pédagogie.",
            f"La page de démarrage ({self.settings.public_url}) ne vous demandera jamais de mot de passe.",
            "",
            "Message envoyé automatiquement par le système d'appel Famoco.",
        ])
        cid = make_msgid(domain="qr.famoco")[1:-1]
        e = html.escape
        page = f"""<!doctype html><html lang="fr"><body style="margin:0;padding:24px;background:#f5f7fa;font-family:Arial,sans-serif;color:#19243a">
<div style="max-width:520px;margin:auto;background:#fff;border:1px solid #e6eaf0;border-radius:10px;padding:24px">
<p style="margin:0 0 6px;font-size:11px;letter-spacing:1.5px;color:#7d899c">FAMOCO · APPEL</p>
<h1 style="margin:0 0 14px;font-size:22px">Lancer l'appel</h1>
<p style="margin:0 0 4px;font-size:17px;font-weight:bold">{e(nom)}</p>
<p style="margin:0 0 18px;color:#526079">Salle {e(salle)} · {e(when)}</p>
<p style="margin:0 0 12px">Une fois dans la salle, <strong>scannez ce QR-code avec votre téléphone</strong> puis appuyez sur
« Démarrer l'appel ». Les étudiants pourront alors badger sur le Famoco.</p>
<p style="text-align:center;margin:18px 0"><img src="cid:{e(cid)}" width="240" height="240" alt="QR-code de démarrage de l'appel"></p>
<p style="text-align:center;margin:0 0 18px"><a href="{e(url)}" style="display:inline-block;background:#101c32;color:#fff;padding:12px 18px;border-radius:7px;text-decoration:none;font-weight:bold">Ouvrir la page de démarrage</a></p>
<p style="margin:0;font-size:12px;color:#7d899c">Lien personnel : ne le transférez pas. Il ne sert qu'à cette activité, de {e(opens)} à {ends:%H:%M}.
Si vous n'êtes pas responsable de cette activité, ignorez ce message et prévenez la pédagogie.
La page de démarrage ({e(self.settings.public_url)}) ne vous demandera jamais de mot de passe.</p>
</div></body></html>"""
        buffer = io.BytesIO()
        segno.make(url, error="m").save(buffer, kind="png", scale=8, border=4)
        return subject, text, page, buffer.getvalue(), cid

    # ------------------------------------------------------------------ page du téléphone

    def lookup(self, token: str) -> dict:
        """État du lien, sans rien modifier (GET). `state` : invalid, early, ready, expired, confirmed."""
        if not self.enabled or not TOKEN_PATTERN.fullmatch(token or ""):
            return {"state": "invalid", "invitation": None}
        with connect(self.settings.db_path) as connection:
            row = connection.execute("SELECT * FROM start_invitations WHERE token_hash = ?", (token_hash(token),)).fetchone()
        if row is None:
            return {"state": "invalid", "invitation": None}
        row = dict(row)
        if row["status"] == "confirmed":
            return {"state": "confirmed", "invitation": row}
        now = self.clock()
        if now >= _parse(row["activity_ends_at"]):
            return {"state": "expired", "invitation": row}
        if now < _parse(row["activity_starts_at"]) - self._early:
            return {"state": "early", "invitation": row}
        return {"state": "ready", "invitation": row}

    def confirm(self, token: str, ip: str | None) -> dict:
        """Appui sur « Démarrer l'appel » (POST). Une seule fois ; le terminal ouvre ensuite l'appel."""
        found = self.lookup(token)
        if found["state"] != "ready":
            return found
        row = found["invitation"]
        now = _utc_text(self.clock())
        with connect(self.settings.db_path) as connection:
            changed = connection.execute(
                "UPDATE start_invitations SET status = 'confirmed', confirmed_at = ?, confirmed_ip = ?, error = NULL "
                "WHERE id = ? AND token_hash = ? AND status != 'confirmed'",
                (now, (ip or "")[:64] or None, row["id"], token_hash(token))).rowcount
        if not changed:  # lancé entre-temps (double appui), ou remplacé par un QR-code plus récent
            return self.lookup(token)
        self._audit("qr_start.confirmed", f"qr:{row['id']}", row, ip, {"room_id": row["room_id"]})
        return {"state": "started", "invitation": {**row, "status": "confirmed", "confirmed_at": now}}

    def opens_at(self, row: dict) -> datetime:
        return _parse(row["activity_starts_at"]) - self._early

    # ------------------------------------------------------------------ administration

    def public(self, row: dict) -> dict:
        out = {k: row[k] for k in PUBLIC_FIELDS}
        out["expired"] = row["status"] != "confirmed" and self.clock() >= _parse(row["activity_ends_at"])
        return out

    def list(self, activity_id=None, status=None, limit=100, offset=0) -> list[dict]:
        where, values = [], []
        for column, value in (("activity_id", activity_id), ("status", status)):  # colonnes fixées ici
            if value is not None:
                where.append(f"{column} = ?")
                values.append(value)
        sql = ("SELECT * FROM start_invitations" + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY activity_starts_at DESC, id DESC LIMIT ? OFFSET ?")
        with connect(self.settings.db_path) as connection:
            return [self.public(dict(r)) for r in connection.execute(sql, (*values, limit, offset))]

    def resend(self, invitation_id: int, actor: str) -> dict:
        """« Renvoyer le QR-code » (admin) : nouveau jeton, l'ancien cesse de fonctionner. Adresse relue chez EPITECH."""
        if not self.enabled:
            raise DomainError(409, "Le démarrage par QR-code n'est pas activé (QR_START_REQUIRED=false)")
        with self._lock:
            row = self._row(invitation_id)
            if row is None:
                raise DomainError(404, "QR-code introuvable")
            now = self.clock()
            if row["status"] == "confirmed":
                raise DomainError(409, "L'appel a déjà été lancé par le responsable")
            if now >= _parse(row["activity_ends_at"]):
                raise DomainError(409, "L'activité est terminée : le QR-code ne peut plus servir")
            if row["sent_at"] and now - _parse(row["sent_at"]) < RESEND_EVERY:
                raise DomainError(429, "Un QR-code vient d'être envoyé : patientez une minute.", headers={"Retry-After": "60"})
            activity = self.epitech.get_activity(row["activity_id"])
            if activity is None:
                raise DomainError(404, "Activité introuvable côté EPITECH")
            self._send(row, activity, self._room_name(activity["room_id"]), actor=actor)
            self._audit("qr_start.resent", actor, row)
            return self.public(self._row(invitation_id))
