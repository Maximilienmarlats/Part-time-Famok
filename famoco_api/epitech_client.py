"""Seul point de contact entre Famoco et EPITECH.

Pour brancher la vraie API EPITECH : écrire une classe qui respecte `EpitechClient`
(mêmes méthodes, même format de retour) et l'instancier dans main.py. Rien d'autre à changer.
"""
from datetime import datetime, timedelta, timezone
from typing import Protocol

import httpx

from common.errors import DomainError


class EpitechClient(Protocol):
    def get_room(self, room_id: int) -> dict | None:
        """Renvoie {"id": int, "nom": str}, ou None si la salle n'existe pas."""

    def student_by_card(self, card_id: str) -> dict | None:
        """Renvoie {"id", "nom", "student_card_id"}, ou None si la carte est inconnue."""

    def get_activity(self, activity_id: int) -> dict | None:
        """{"id", "nom", "room_id", "starts_at", "ends_at", "responsable_email"} ou None si l'activité n'existe pas.
        `responsable_email` (None si inconnu) : destinataire du QR-code de démarrage (QR_START_REQUIRED)."""

    def get_student(self, student_id: int) -> dict | None:
        """{"id", "nom", "email"} (email : None si inconnu) ou None si l'étudiant n'existe pas. Alertes d'absences."""

    def room_activities_between(self, room_id: int, start: datetime, end: datetime) -> list[dict]:
        """Activités de la salle qui chevauchent [start, end[, même format que get_activity."""

    def registrations(self, activity_id: int) -> list[dict]:
        """Étudiants inscrits à l'activité : [{"student_id", "nom"}]."""

    def is_registered(self, student_id: int, activity_id: int) -> bool:
        """True si l'étudiant est inscrit à l'activité."""

    def check(self) -> None:
        """Lève DomainError(503) si EPITECH est injoignable."""

    def close(self) -> None: ...


class HttpEpitechClient:
    """Client de l'API {EPITECH.} fictive (epitech_api)."""

    def __init__(self, base_url: str, timeout: float = 5.0, http: httpx.Client | None = None, api_key: str = ""):
        # `http` permet aux tests d'injecter un client branché directement sur l'app fictive.
        self._owns_http = http is None
        # Pas de redirection suivie : la clé ne doit jamais partir vers un autre hôte.
        self.http = http or httpx.Client(base_url=base_url, timeout=timeout, follow_redirects=False)
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            response = self.http.get(path, params=params, headers=self._headers)
        except httpx.HTTPError as error:
            raise DomainError(503, "API EPITECH injoignable") from error
        if response.status_code in (401, 403):
            # Erreur de configuration côté serveur (EPITECH_API_KEY), pas la faute du client de Famoco.
            raise DomainError(502, "API EPITECH : authentification refusée (vérifier EPITECH_API_KEY)")
        return response

    @staticmethod
    def _decode(response: httpx.Response):
        try:
            return response.json()
        except ValueError as error:
            raise DomainError(502, "API EPITECH : réponse illisible") from error

    def _json(self, path: str, params: dict | None = None):
        response = self._get(path, params)
        if response.status_code != 200:
            raise DomainError(502, f"API EPITECH : réponse inattendue ({response.status_code})")
        return self._decode(response)

    def _one(self, path: str, mapping) -> dict | None:
        """Ressource unique : None si 404 ; 502 si la réponse n'a pas le format attendu (jamais une erreur 500)."""
        response = self._get(path)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise DomainError(502, f"API EPITECH : réponse inattendue ({response.status_code})")
        try:
            return mapping(self._decode(response))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise DomainError(502, "API EPITECH : format de réponse inattendu") from error

    def get_room(self, room_id: int) -> dict | None:
        # Mapping format EPITECH -> format Famoco. C'est ici qu'on adaptera le format de la vraie API.
        return self._one(f"/rooms/{room_id}", lambda data: {"id": data["id"], "nom": data["nom"]})

    def student_by_card(self, card_id: str) -> dict | None:
        rows = self._json("/students", {"student_card_id": card_id, "limit": 1})
        if not rows:
            return None
        return {"id": rows[0]["id"], "nom": rows[0]["nom"], "student_card_id": rows[0]["student_card_id"]}

    def get_student(self, student_id: int) -> dict | None:
        return self._one(f"/students/{student_id}",
                         lambda data: {"id": data["id"], "nom": data["nom"], "email": data.get("email") or None})

    @staticmethod
    def _activity(row) -> dict:
        activity = {key: row[key] for key in ("id", "nom", "room_id")}
        # Dates ramenées au format de la base Famoco (UTC, microsecondes, « Z ») : Famoco compare ces textes en SQL
        # (appels récents, fenêtres de statistiques). Une vraie API qui renverrait « +04:00 » ou des secondes seules
        # fausserait sinon ces comparaisons sans erreur visible.
        for key in ("starts_at", "ends_at"):
            moment = datetime.fromisoformat(row[key])
            if moment.tzinfo is None:
                raise ValueError(f"{key} sans fuseau horaire")
            activity[key] = moment.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        # Responsable de l'activité (QR-code de démarrage). À adapter ici si la vraie API le nomme autrement.
        activity["responsable_email"] = row.get("responsable_email") or None
        return activity

    def _activities(self, rows) -> list[dict]:
        try:
            return [self._activity(row) for row in rows]
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise DomainError(502, "API EPITECH : format d'activité inattendu") from error

    def get_activity(self, activity_id: int) -> dict | None:
        return self._one(f"/activities/{activity_id}", self._activity)

    def room_activities_between(self, room_id: int, start: datetime, end: datetime) -> list[dict]:
        # L'API fictive filtre par journée UTC : on interroge chaque journée couverte puis on filtre.
        found, day = {}, start.astimezone(timezone.utc).date()
        last = (end.astimezone(timezone.utc) - timedelta(microseconds=1)).date()
        while day <= last:
            for activity in self._activities(self._paged(f"/rooms/{room_id}/activities", {"date": day.isoformat()})):
                found[activity["id"]] = activity
            day += timedelta(days=1)
        def overlaps(a):
            return datetime.fromisoformat(a["starts_at"]) < end and datetime.fromisoformat(a["ends_at"]) > start
        return sorted((a for a in found.values() if overlaps(a)), key=lambda a: (a["starts_at"], a["id"]))

    def registrations(self, activity_id: int) -> list[dict]:
        rows = self._paged("/registrations", {"activity_id": activity_id})
        return [{"student_id": row["student"]["id"], "nom": row["student"]["nom"]} for row in rows]

    def _paged(self, path: str, params: dict) -> list:
        rows, page_size = [], 500
        while True:
            page = self._json(path, {**params, "limit": page_size, "offset": len(rows)})
            rows.extend(page)
            if len(page) < page_size:
                return rows

    def is_registered(self, student_id: int, activity_id: int) -> bool:
        return bool(self._json("/registrations", {"student_id": student_id, "activity_id": activity_id, "limit": 1}))

    def check(self) -> None:
        if self._get("/health").status_code != 200:
            raise DomainError(503, "API EPITECH indisponible")
        self._json("/rooms", {"limit": 1})  # vérifie aussi que la clé est acceptée

    def close(self) -> None:
        if self._owns_http:
            self.http.close()
