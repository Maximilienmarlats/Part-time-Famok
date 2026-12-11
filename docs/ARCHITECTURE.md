# Architecture

## Deux services, une frontière HTTP

```mermaid
flowchart LR
    Nav["Navigateur<br/>(admin)"] -->|/famocos| F
    Nav -->|/rooms /students ...<br/>CORS| E
    subgraph F["famoco_api — déployable"]
        FR[routes] --> FS[FamocoService] --> FRepo[FamocoRepository]
        FS --> C["epitech_client.py<br/>HttpEpitechClient"]
    end
    subgraph E["epitech_api — fictif, dev uniquement"]
        ER[routes] --> ES[EpitechService] --> ERepo[EpitechRepository]
    end
    C -->|HTTP GET /rooms/id| ER
    FRepo --> DF[("famoco.sqlite3")]
    ERepo --> DE[("epitech.sqlite3")]
```

- **`epitech_api`** simule l'API EPITECH. Il ne connaît pas les Famoco (pas de route ni de donnée Famoco).
- **`famoco_api`** possède sa base et obtient les salles uniquement via `EpitechClient`. Il ne lit jamais `epitech.sqlite3` et n'importe pas `epitech_api` (vérifié par `tests/test_separation.py`).
- **`common`** ne contient que de la technique partagée (connexion SQLite, migrations, erreurs, types de validation).

Dans chaque service : `routes/` (HTTP) → `service` (règles, assemblage) → `repository` (SQL paramétré) → `common/database.py`.

## Le contrat EpitechClient

```python
class EpitechClient(Protocol):
    def get_room(self, room_id: int) -> dict | None   # {"id", "nom"} ou None
    def check(self) -> None                            # DomainError(503) si injoignable
    def close(self) -> None
```

`HttpEpitechClient` implémente ce contrat pour l'API fictive. Passer à la vraie API EPITECH :

1. Si la vraie API a le même format : changer `EPITECH_API_URL`, c'est tout.
2. Sinon : adapter `get_room` / `check` et l'authentification (`EPITECH_API_KEY` envoyée en `Authorization: Bearer` ; à adapter dans `HttpEpitechClient` si la vraie API diffère) et l'instancier dans `famoco_api/main.py`. Le reste du service ne change pas.
3. Ne pas déployer `epitech_api` ni le service `epitech` de `compose.yaml`.

`tests/test_famoco_api.py::FakeEpitech` montre qu'une autre implémentation suffit à faire tourner Famoco.

Pour l'appel (partie 3), le contrat contient : `get_room`, `student_by_card`, `get_activity`, `room_activities_between`, `registrations`, `is_registered`, `check`, et `get_student` (adresse e-mail, pour les alertes d'absences). Depuis la v6, une activité porte aussi `responsable_email` (destinataire du QR-code de démarrage, `None` si inconnu). Ce sont exactement les **lectures** que la vraie API EPITECH devra permettre ; Famoco n'écrit jamais chez EPITECH.

## Partie 3 : appel depuis un terminal

```
famoco_app (FX200)  ──HTTP──▶  famoco_api  ──HTTP (lecture seule)──▶  API EPITECH
  lit la carte                  décide, enregistre                     activités, inscrits,
  affiche le résultat           (famoco.sqlite3)                       étudiant d'une carte
```

```mermaid
sequenceDiagram
    participant T as Terminal (famoco_app)
    participant F as famoco_api
    participant E as API EPITECH
    T->>F: GET /famocos/{id}
    T->>F: GET /famocos/{id}/activities?from&to
    F->>E: GET /rooms/{salle}/activities?date= (chaque jour UTC couvert)
    T->>F: POST /attendance-sessions {famoco_id, activity_id}
    F->>E: GET /activities/{id}, GET /registrations?activity_id=
    F->>F: INSERT session + inscrits "pending" (1 transaction)
    loop chaque carte
        T->>F: POST /attendance-sessions/{sid}/scan {card_id}
        F->>E: GET /students?student_card_id=
        F->>F: BEGIN IMMEDIATE : pending → present, ou already_scanned
        F-->>T: {status, student, counts}
    end
    T->>F: POST /attendance-sessions/{sid}/close
    F->>E: GET /registrations?activity_id= (avant toute écriture)
    F->>F: 1 transaction : nouveaux inscrits, pending → absent, closed
    F-->>T: résultat final
```

- Toute la logique est dans `famoco_api/attendance.py` (`AttendanceService`), testée à travers l'API HTTP réelle avec une horloge injectée (`create_app(..., clock=...)`).
- Les appels réseau vers EPITECH sont faits **avant** d'ouvrir une transaction d'écriture : une transaction SQLite ne reste jamais bloquée pendant qu'on attend le réseau, et une panne EPITECH ne laisse rien à moitié écrit.
- `BEGIN IMMEDIATE` sérialise scans et clôture : un scan arrivé pendant la clôture est soit compté avant, soit refusé (`session_closed`), jamais perdu entre les deux.
- L'application terminal est décrite dans `docs/FAMOCO_APP.md`.

## Modules ajoutés en v2

| Module | Rôle |
|---|---|
| `common/security.py` | `X-Request-ID`, en-têtes, limite de corps, limitation de débit, IP et identifiant de requête en contexte |
| `common/api.py` | erreurs RFC 9457 pour toutes les exceptions |
| `common/docs.py` + `docs_static/` | Swagger UI auto-hébergé et thémé, partagé par les deux services |
| `famoco_api/auth.py` | rôles admin / auditeur / terminal, jetons, présence des terminaux |
| `famoco_api/audit_log.py` | journal d'audit en ajout seul, chaîné HMAC-SHA256 |
| `famoco_api/live.py` | flux SSE d'un appel, places limitées et toujours libérées |
| `famoco_api/insights.py` | statistiques de présence et export CSV |
| `famoco_api/absence_alerts.py` | alertes d'absences : décision, file d'envoi, SMTP (après la réponse HTTP) |
| `famoco_api/supervisors.py` | badges encadrants (hachés, désactivation) et options d'activité (pointage de sortie) |
| `famoco_api/fleet.py` | santé du parc : heartbeat des terminaux, alertes |
| `famoco_api/fleet_report.py` | récap hebdomadaire du parc : contenu, envoi, historique |
| `famoco_api/jobs.py` | tâches de fond (un thread) : fermeture des appels oubliés, e-mails en attente, récap dû |

Les statistiques et l'export ne lisent que la base Famoco (les noms sont copiés au démarrage de l'appel) : ils fonctionnent même si EPITECH est arrêté.

## Pannes et cohérence

| Situation | Réponse Famoco |
|---|---|
| EPITECH injoignable / timeout | 503 (`/health`, lectures et écritures qui ont besoin d'une salle) |
| EPITECH répond un code inattendu | 502 |
| Salle inconnue à la création / modification | 404 |
| Famoco dont la salle n'existe plus côté EPITECH | 409 à la lecture |

La suppression d'un Famoco ne dépend pas d'EPITECH. Aucune transaction ne couvre les deux services : la référence `famocos.room_id` est vérifiée à l'écriture, et contrôlée à chaque lecture. L'API fictive ne permet pas de supprimer une salle.

Les salles sont mises en cache le temps d'**une** requête (une liste de 50 Famoco dans 3 salles = 3 appels HTTP). Pas de cache persistant : la donnée EPITECH reste la source de vérité.

## Démarrage

Chaque `create_app(settings)` applique ses migrations (`<service>/database/NNN_*.sql`, suivi par `PRAGMA user_version`) puis charge `demo.json` une fois si `SEED_DEMO=true`. Le seed Famoco ne vérifie pas les salles (EPITECH peut ne pas être prêt) ; un Famoco orphelin est signalé en 409.

Un processus par service, SQLite synchrone exécuté dans le pool de threads de FastAPI, une connexion par opération. Les tests injectent un dossier temporaire et, pour Famoco, un `HttpEpitechClient` branché sur l'app EPITECH en mémoire.

## Admin

L'admin est servie par `famoco_api` sur `/admin`. Elle lit `/admin/config.json` pour connaître l'URL publique d'EPITECH, puis appelle `/famocos` sur sa propre origine et les ressources EPITECH directement (CORS activé côté EPITECH fictif via `CORS_ORIGINS`). Elle sert à gérer l'environnement fictif ; avec la vraie API EPITECH, seule la partie Famoco reste pertinente : laisser `EPITECH_PUBLIC_URL` vide, l'admin n'appelle alors plus EPITECH et sa clé ne sort pas du serveur Famoco. Toutes les requêtes portent la clé d'administration (`docs/SECURITE.md`).
