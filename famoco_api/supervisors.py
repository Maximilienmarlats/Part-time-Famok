"""Encadrants (pédagogie) et options Famoco des activités.

Badge encadrant : un encadrant enregistré par l'admin présente son badge sur le terminal pour ouvrir ou terminer
un appel et pour valider la présence d'un étudiant sans carte. Exigé si SUPERVISOR_BADGE_REQUIRED=true.

Le numéro de badge n'est jamais stocké : empreinte HMAC-SHA256 avec AUDIT_KEY (SHA-256 simple si elle est vide),
et ses 4 derniers caractères pour que l'admin le reconnaisse. Changer AUDIT_KEY oblige à réenregistrer les badges.
Un encadrant n'est jamais supprimé (il est cité par des appels terminés) : on le désactive.
"""
import hashlib
import hmac
from datetime import datetime, timezone

from common.database import connect
from common.errors import DomainError


def utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def card_hash(settings, card_id: str) -> str:
    data = ("supervisor:" + card_id.strip()).encode()
    if settings.audit_key:
        return hmac.new(settings.audit_key.encode(), data, hashlib.sha256).hexdigest()
    return hashlib.sha256(data).hexdigest()


class Supervisors:
    def __init__(self, settings, audit_log=None):
        self.settings, self.audit_log = settings, audit_log

    @staticmethod
    def _public(row) -> dict:
        return {"id": row["id"], "nom": row["nom"], "card_hint": "…" + row["card_hint"], "active": bool(row["active"]),
                "created_at": row["created_at"]}

    def list(self, include_inactive=False):
        sql = "SELECT * FROM supervisors" + ("" if include_inactive else " WHERE active = 1") + " ORDER BY nom COLLATE NOCASE, id"
        with connect(self.settings.db_path) as connection:
            return [self._public(r) for r in connection.execute(sql)]

    def add(self, nom: str, card_id: str, actor: str):
        """Enregistre un badge. Le même badge déjà connu mais désactivé est réactivé (avec le nouveau nom)."""
        digest = card_hash(self.settings, card_id)
        with connect(self.settings.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT * FROM supervisors WHERE card_hash = ?", (digest,)).fetchone()
            if existing is not None and existing["active"]:
                raise DomainError(409, "Ce badge est déjà enregistré pour un encadrant actif")
            if existing is not None:
                connection.execute("UPDATE supervisors SET nom = ?, active = 1 WHERE id = ?", (nom, existing["id"]))
                supervisor_id = existing["id"]
            else:
                supervisor_id = connection.execute(
                    "INSERT INTO supervisors (nom, card_hash, card_hint, created_at) VALUES (?, ?, ?, ?)",
                    (nom, digest, card_id.strip()[-4:], utc_now_text())).lastrowid
            row = connection.execute("SELECT * FROM supervisors WHERE id = ?", (supervisor_id,)).fetchone()
        if self.audit_log:
            self.audit_log.record("supervisor.added", actor, f"supervisor:{supervisor_id}", None)
        return self._public(row)

    def deactivate(self, supervisor_id: int, actor: str):
        with connect(self.settings.db_path) as connection:
            changed = connection.execute("UPDATE supervisors SET active = 0 WHERE id = ? AND active = 1",
                                         (supervisor_id,)).rowcount
        if not changed:
            raise DomainError(404, "Encadrant introuvable (ou déjà désactivé)")
        if self.audit_log:
            self.audit_log.record("supervisor.deactivated", actor, f"supervisor:{supervisor_id}", None)

    def find(self, card_id: str):
        """Encadrant ACTIF correspondant au badge, ou None. Comparaison en temps constant."""
        digest = card_hash(self.settings, card_id)
        with connect(self.settings.db_path) as connection:
            row = connection.execute("SELECT * FROM supervisors WHERE card_hash = ? AND active = 1", (digest,)).fetchone()
        if row is None or not hmac.compare_digest(row["card_hash"], digest):
            return None
        return {"id": row["id"], "nom": row["nom"]}


class ActivityOptions:
    def __init__(self, settings, epitech, audit_log=None):
        self.settings, self.epitech, self.audit_log = settings, epitech, audit_log

    def get(self, activity_id: int) -> dict:
        with connect(self.settings.db_path) as connection:
            row = connection.execute("SELECT * FROM activity_options WHERE activity_id = ?", (activity_id,)).fetchone()
        if row is None:
            return {"activity_id": activity_id, "exit_scan": False, "updated_at": None, "updated_by": None}
        return {**dict(row), "exit_scan": bool(row["exit_scan"])}

    def list(self):
        with connect(self.settings.db_path) as connection:
            return [{**dict(r), "exit_scan": bool(r["exit_scan"])}
                    for r in connection.execute("SELECT * FROM activity_options ORDER BY activity_id")]

    def set(self, activity_id: int, exit_scan: bool, actor: str) -> dict:
        if self.epitech.get_activity(activity_id) is None:
            raise DomainError(404, "Activité introuvable côté EPITECH")
        with connect(self.settings.db_path) as connection:
            connection.execute(
                "INSERT INTO activity_options (activity_id, exit_scan, updated_at, updated_by) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(activity_id) DO UPDATE SET exit_scan = excluded.exit_scan, updated_at = excluded.updated_at, "
                "updated_by = excluded.updated_by", (activity_id, int(exit_scan), utc_now_text(), actor[:64]))
        if self.audit_log:
            self.audit_log.record("activity.options", actor, f"activity:{activity_id}", None, {"exit_scan": exit_scan})
        return self.get(activity_id)
