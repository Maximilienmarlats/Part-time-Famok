"""Journal d'audit persistant, en ajout seul et chaîné.

Chaque événement contient l'empreinte du précédent : `hash = HMAC-SHA256(AUDIT_KEY, prev_hash + contenu)`
(SHA-256 simple si AUDIT_KEY n'est pas définie). Conséquences :

- modifier, supprimer ou intercaler un événement casse la chaîne -> `verify()` le signale avec l'id fautif ;
- avec AUDIT_KEY, même quelqu'un qui a la base en écriture ne peut pas recalculer une chaîne valide ;
- tronquer la FIN du journal ne se voit que si l'on a noté la tête (`head`) ailleurs : verify() la renvoie.

Aucun secret, numéro de carte ou nom d'étudiant n'est jamais écrit ici (identifiants techniques uniquement).
"""
import hashlib
import hmac
import json
from datetime import datetime, timezone

from common.database import connect
from common.security import RateLimiter, audit, client_ip_var, printable, request_id_var

GENESIS = "0" * 64


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical(row: dict) -> bytes:
    fields = ("at", "action", "actor", "target", "ip", "request_id", "details", "prev_hash")
    return json.dumps([row[k] for k in fields], ensure_ascii=False, separators=(",", ":")).encode()


class AuditLog:
    def __init__(self, db_path, key: str = "", clock=None):
        """`clock` : horloge injectable (jeu de données fictif daté dans le passé) ; par défaut l'heure réelle."""
        self.db_path = db_path
        self.key = key.encode() if key else b""
        self.clock = clock or _now
        # Les échecs d'authentification ne doivent pas remplir la base : 10 par IP et 60 au total par minute,
        # au-delà ils restent dans le journal texte seulement. Le plafond par IP empêche une seule source
        # bruyante de masquer les échecs venus d'ailleurs.
        self.noisy = RateLimiter(60, 60)
        self.noisy_per_ip = RateLimiter(10, 60)

    @property
    def keyed(self) -> bool:
        return bool(self.key)

    def _digest(self, payload: bytes) -> str:
        if self.key:
            return hmac.new(self.key, payload, hashlib.sha256).hexdigest()
        return hashlib.sha256(payload).hexdigest()

    def record(self, action: str, actor: str, target: str | None = None, ip: str | None = None,
               details: dict | None = None, noisy: bool = False) -> None:
        ip = ip or client_ip_var.get()  # adresse de la requête en cours si l'appelant ne l'a pas fournie
        details_text = json.dumps(details or {}, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        # Événements de sécurité (échecs, blocages, IP changée) en WARNING : faciles à alerter en supervision.
        log = audit.warning if action.startswith("auth.") or action.endswith("ip_changed") else audit.info
        log("%s par=%s cible=%s ip=%s %s", action, actor, target or "-", ip or "-", printable(details_text, 300))
        if noisy and (not self.noisy_per_ip.hit(ip or "-") or not self.noisy.hit("global")):
            return
        at = self.clock().astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        row = {"at": at, "action": action[:64], "actor": actor[:64], "target": target[:64] if target else None,
               "ip": ip[:64] if ip else None, "request_id": request_id_var.get()[:64], "details": details_text[:2000]}
        with connect(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")  # sérialise les écritures : la chaîne reste linéaire
            last = connection.execute("SELECT hash FROM audit_events ORDER BY id DESC LIMIT 1").fetchone()
            row["prev_hash"] = last[0] if last else GENESIS
            row["hash"] = self._digest(_canonical(row))
            connection.execute(
                "INSERT INTO audit_events (at, action, actor, target, ip, request_id, details, prev_hash, hash) "
                "VALUES (:at, :action, :actor, :target, :ip, :request_id, :details, :prev_hash, :hash)", row)

    def list(self, action=None, actor=None, target=None, since=None, limit=100, offset=0) -> list[dict]:
        conditions, values = [], []
        # Colonnes fixées ici, jamais issues de la requête.
        for column, value in (("action", action), ("actor", actor), ("target", target)):
            if value is not None:
                conditions.append(f"{column} = ?")
                values.append(value)
        if since is not None:
            conditions.append("at >= ?")
            values.append(since)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        with connect(self.db_path) as connection:
            rows = connection.execute(
                "SELECT id, at, action, actor, target, ip, request_id, details, hash FROM audit_events"
                + where + " ORDER BY id DESC LIMIT ? OFFSET ?", (*values, limit, offset)).fetchall()
        return [{**dict(r), "details": json.loads(r["details"])} for r in rows]

    def verify(self) -> dict:
        expected_prev, count, broken = GENESIS, 0, None
        with connect(self.db_path) as connection:
            for row in connection.execute("SELECT * FROM audit_events ORDER BY id"):
                count += 1
                row = dict(row)
                if row["prev_hash"] != expected_prev or not hmac.compare_digest(self._digest(_canonical(row)), row["hash"]):
                    broken = row["id"]
                    break
                expected_prev = row["hash"]
        return {"valid": broken is None, "events": count, "first_invalid_id": broken,
                "head": expected_prev if broken is None else None, "keyed": self.keyed}
