"""Suivi d'un appel en direct (Server-Sent Events).

`GET /attendance-sessions/{id}/events` envoie :
- `snapshot` à la connexion (état complet, comme GET /attendance-sessions/{id}) ;
- `scan` à chaque nouvelle présence (étudiant, heure, compteurs) ;
- `closed` quand l'appel est terminé, puis le flux se ferme ;
- `timeout` quand la durée maximale est atteinte (le client se reconnecte) ;
- `revoked` si l'accès est retiré pendant le flux (jeton révoqué ou renouvelé, terminal déplacé ou supprimé) ;
- un commentaire `: ping` toutes les 15 s pour garder la connexion ouverte à travers les proxys.

Garde-fous : durée bornée, nombre de flux simultanés limité par appelant et au total (429 au-delà),
lecture de la base hors de la boucle d'événements, compteur libéré même si le client coupe brutalement.
"""
import asyncio
import json
import threading
import time

from starlette.concurrency import run_in_threadpool

from common.errors import DomainError
from famoco_api.attendance import COUNT_KEYS

HEARTBEAT_SECONDS = 15


class StreamSlots:
    def __init__(self, per_client: int, total: int):
        self.per_client = per_client
        self.total = total
        self._by_client: dict[str, int] = {}
        self._lock = threading.Lock()

    def acquire(self, client: str) -> "Lease":
        with self._lock:
            if sum(self._by_client.values()) >= self.total or self._by_client.get(client, 0) >= self.per_client:
                raise DomainError(429, "Trop de flux en direct ouverts : fermez-en un avant d'en ouvrir un autre.",
                                  headers={"Retry-After": "5"})
            self._by_client[client] = self._by_client.get(client, 0) + 1
        return Lease(self, client)

    def _release(self, client: str):
        with self._lock:
            remaining = self._by_client.get(client, 1) - 1
            if remaining > 0:
                self._by_client[client] = remaining
            else:
                self._by_client.pop(client, None)

    def open_count(self) -> int:
        with self._lock:
            return sum(self._by_client.values())


class Lease:
    """Place réservée pour un flux. Libérée une seule fois, quel que soit le chemin (fin normale,
    déconnexion pendant l'attente, déconnexion avant le premier octet)."""

    def __init__(self, slots: StreamSlots, client: str):
        self._slots, self._client, self._done = slots, client, False
        self._lock = threading.Lock()

    def release(self):
        with self._lock:
            if self._done:
                return
            self._done = True
        self._slots._release(self._client)


def sse(event: str, data, event_id: int) -> str:
    # json.dumps n'émet jamais de saut de ligne brut : une donnée ne peut pas injecter un faux événement.
    return f"id: {event_id}\nevent: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def local_state(repository, session_id: int, room_scope) -> dict | None:
    """État de l'appel lu dans la base Famoco SEULE (aucun appel à EPITECH dans la boucle du direct)."""
    row = repository.session(session_id)
    if row is None or (room_scope is not None and row["room_id"] != room_scope):
        return None
    counts = {k: row[k] for k in COUNT_KEYS}
    return {"status": row["status"], "ended_at": row["ended_at"], "counts": counts, "records": repository.records(session_id)}


async def session_events(repository, session_id: int, room_scope, lease: Lease, max_seconds: float,
                         poll_seconds: float, snapshot: dict, still_allowed):
    """Générateur SSE. `snapshot` a déjà été lu (et le périmètre vérifié) avant d'ouvrir le flux.
    `still_allowed()` est rappelée à chaque tour : jeton révoqué ou terminal déplacé -> `revoked` et fin du flux."""
    event_id = 0
    try:
        event_id += 1
        yield "retry: 3000\n" + sse("snapshot", snapshot, event_id)
        if snapshot["status"] == "closed":
            event_id += 1
            yield sse("closed", {"counts": snapshot["counts"], "ended_at": snapshot["ended_at"]}, event_id)
            return
        seen = {r["student_id"] for r in snapshot["records"] if r["status"] == "present"}
        started = last_beat = time.monotonic()
        while True:
            await asyncio.sleep(poll_seconds)
            allowed = await run_in_threadpool(still_allowed)
            current = await run_in_threadpool(local_state, repository, session_id, room_scope) if allowed else None
            if current is None:
                event_id += 1
                yield sse("revoked", {"reason": "Accès retiré (jeton révoqué ou terminal déplacé)"}, event_id)
                return
            for record in current["records"]:
                if record["status"] == "present" and record["student_id"] not in seen:
                    seen.add(record["student_id"])
                    event_id += 1
                    yield sse("scan", {"student_id": record["student_id"], "nom": record["nom"],
                                       "scanned_at": record["scanned_at"], "late_minutes": record["late_minutes"],
                                       "offline": record["offline"], "counts": current["counts"]}, event_id)
            if current["status"] == "closed":
                event_id += 1
                yield sse("closed", {"counts": current["counts"], "ended_at": current["ended_at"]}, event_id)
                return
            now = time.monotonic()
            if now - started >= max_seconds:
                event_id += 1
                yield sse("timeout", {"reconnect": True}, event_id)
                return
            if now - last_beat >= HEARTBEAT_SECONDS:
                last_beat = now
                yield ": ping\n\n"
    finally:
        lease.release()  # aussi en cas de déconnexion (annulation du générateur) ; la réponse la libère aussi
