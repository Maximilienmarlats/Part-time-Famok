# Famoco / {EPITECH.} fictif — Vue d'ensemble dev

Doc courte pour s'y retrouver. Le détail est dans `ARCHITECTURE.md`, `API.md`, `DATABASE.md`.

## 1. Principe

Deux services séparés + une app terminal. **Famoco** (serveur + app FX200) est ce qu'on déploiera chez EPITECH. **EPITECH fictif** simule leur API parce qu'on n'y a pas accès.

```mermaid
flowchart LR
    Device["Terminal FX200<br/>famoco_app"] -->|/attendance-sessions| FAPI
    Admin["Admin web<br/>:8000/admin"] -->|famocos, appels| FAPI
    Admin -->|salles, étudiants,<br/>activités, inscriptions| EAPI

    subgraph Famoco["famoco_api :8000 — déployable"]
        FAPI["routes /famocos<br/>/attendance-sessions"] --> FS["FamocoService<br/>AttendanceService"]
        FS --> Client["epitech_client.py"]
        FS --> FDB[("famoco.sqlite3")]
    end

    subgraph Epitech["epitech_api :8001 — fictif"]
        EAPI["routes /rooms /students<br/>/activities /registrations"] --> ES["EpitechService"]
        ES --> EDB[("epitech.sqlite3")]
    end

    Client -->|HTTP| EAPI
    Client -.->|"plus tard : même contrat"| Real["Vraie API EPITECH"]
```

Règle : **Famoco ne touche jamais à la base EPITECH**, uniquement à l'API via `epitech_client.py`. Un test casse si quelqu'un importe `epitech_api` depuis `famoco_api`.

## 2. Les données

```mermaid
erDiagram
    FAMOCOS {
        int id PK
        text nom
        int room_id "salle côté EPITECH (via API)"
    }
    ROOMS {
        int id PK
        text nom UK
    }
    STUDENTS {
        int id PK
        text student_card_id UK
        text nom
    }
    ACTIVITIES {
        int id PK
        text nom
        int room_id FK
        text starts_at "UTC"
        text ends_at "UTC"
    }
    REGISTRATIONS {
        int id PK
        int student_id FK
        int activity_id FK
    }
    FAMOCOS }o..|| ROOMS : "GET /rooms/id"
    ROOMS ||--o{ ACTIVITIES : accueille
    STUDENTS ||--o{ REGISTRATIONS : ""
    ACTIVITIES ||--o{ REGISTRATIONS : ""
```

- `famoco.sqlite3` : `famocos` + `attendance_sessions` / `attendance_records` (appels, partie 3). `epitech.sqlite3` : le reste.
- Salle + horaire sont portés par l'**activité** ; une inscription = (étudiant, activité).

## 3. Exemple : `GET /famocos/1`

```mermaid
sequenceDiagram
    participant C as Client
    participant F as famoco_api
    participant E as epitech_api
    C->>F: GET /famocos/1
    F->>F: SELECT famocos (famoco.sqlite3)
    F->>E: GET /rooms/1
    E-->>F: {id:1, nom:"A101"}
    F-->>C: {id, nom, room_id, salle:{id, nom}}
```

EPITECH down → 503. Salle inconnue → 404 (création) / 409 (lecture d'un Famoco orphelin).

## 4. Endpoints

| Service | Routes |
|---|---|
| Famoco :8000 | `GET/POST /famocos` (`?room_id=`), `GET/PUT/DELETE /famocos/{id}`, `GET /famocos/{id}/activities`, `/attendance-sessions` (+ `/{id}`, `/{id}/scan`, `/{id}/close`), `/health`, `/admin` |
| EPITECH :8001 | `/rooms`, `/rooms/{id}`, `/rooms/{id}/activities`, `/students`, `/students/{id}/registrations`, `/activities`, `/registrations` (GET + POST) |

Appel : choisir l'activité → démarrer (inscrits `pending`) → scans (`accepted`, `already_scanned`, `not_registered`, `unknown_card`, `session_closed`) → clôture atomique (`pending` → `absent`). Détails : `API.md`, app : `FAMOCO_APP.md`.

## 5. Démarrer

```bash
python3 scripts/init_env.py && docker compose up --build   # admin : http://localhost:8000/admin (clé : ADMIN_API_KEY du .env)
python -m pytest                                    # les 2 services reliés en HTTP, en mémoire
```

Sans Docker : voir README (un terminal par service).

## 6. Modifier

- **Colonne/table** : nouvelle migration `<service>/database/002_xxx.sql`, jamais modifier `001`.
- **Route** : route → service → repository, dans le bon service.
- **Famoco a besoin d'une nouvelle info EPITECH** : ajouter une méthode dans `EpitechClient` (Protocol) + `HttpEpitechClient`. Jamais d'accès direct.
- **Brancher la vraie API** : `EPITECH_API_URL` + adapter le mapping dans `epitech_client.py` si le format diffère ; ne pas déployer `epitech_api`.
