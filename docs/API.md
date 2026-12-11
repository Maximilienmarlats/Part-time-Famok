# API REST

Deux racines locales : **Famoco** `http://localhost:8000` (routes `/famocos`) et **EPITECH fictif** `http://localhost:8001` (toutes les autres). Chaque service a son `/health`, `/docs` (Swagger thémé, auto-hébergé) et `/openapi.json`. Corps et réponses en JSON. **Toutes les routes sauf `/health` sont authentifiées** (voir plus bas). La documentation interactive `/docs` et le schéma `/openapi.json` sont générés depuis les mêmes schémas que l’API. L’interface Swagger est servie par le service lui-même (aucun CDN) ; `/openapi.json` reste utilisable seul.

## Routes et filtres

| Méthode | Route | Paramètres de filtre / corps |
|---|---|---|
| GET | `/health` | Famoco : sa base + joignabilité EPITECH. EPITECH : sa base |
| GET | `/famocos` | `room_id` |
| POST | `/famocos` | `nom`, `room_id` |
| GET | `/famocos/{id}` | — |
| PUT | `/famocos/{id}` | `nom`, `room_id` : remplacement complet, les deux sont requis |
| DELETE | `/famocos/{id}` | — (les appels déjà faits sont conservés, leur `famoco_id` passe à `null`) |
| GET | `/famocos/{id}/activities` | `from`, `to` (avec fuseau) — activités de la salle du terminal, partie 3 |
| POST | `/attendance-sessions` | `famoco_id`, `activity_id` — démarrer un appel (201 créé, 200 déjà ouvert) |
| GET | `/attendance-sessions` | filtres `famoco_id`, `activity_id`, `status`, `limit`, `offset` |
| GET | `/attendance-sessions/{id}` | détail : compteurs + liste des étudiants |
| POST | `/attendance-sessions/{id}/scan` | `card_id` — résultat du scan |
| POST | `/attendance-sessions/{id}/close` | — clôture atomique et idempotente |
| GET | `/rooms` | — |
| POST | `/rooms` | `nom` |
| GET | `/rooms/{id}` | Détail de la salle (les Famoco d'une salle : `GET :8000/famocos?room_id={id}`) |
| GET | `/rooms/{id}/activities` | `date` ou `at` |
| GET | `/students` | `student_card_id` |
| POST | `/students` | `nom`, `student_card_id` |
| GET | `/students/{id}` | — |
| GET | `/students/{id}/registrations` | — |
| GET | `/activities` | `room_id`, `date` ou `at` |
| POST | `/activities` | `nom`, `room_id`, `starts_at`, `ends_at` |
| GET | `/activities/{id}` | — |
| GET | `/registrations` | `student_id`, `student_card_id`, `activity_id` |
| POST | `/registrations` | `student_id`, `activity_id` |

Toutes les routes de liste acceptent `limit=100` (1–500) et `offset=0` (positif ou nul). Elles renvoient un tableau, sans total. Ordre par identifiant croissant, sauf les activités triées par début puis identifiant. Exemple de deuxième page : `GET /students?limit=100&offset=100`.

Les paramètres présents se combinent par **ET**. Un identifiant de salle, étudiant ou activité fourni dans les filtres correspondants doit exister, sinon 404. Une recherche de carte sans résultat renvoie `[]`.

## Exemples d’écriture

Créer une salle :

```json
{"nom": "C301"}
```

Créer un étudiant :

```json
{"nom": "Camille Exemple", "student_card_id": "DEMO-CARD-005"}
```

Créer un Famoco :

```json
{"nom": "Famoco fictif C301", "room_id": 1}
```

Créer une séance :

```json
{
  "nom": "Atelier C fictif",
  "room_id": 1,
  "starts_at": "2026-10-07T09:00:00+04:00",
  "ends_at": "2026-10-07T11:00:00+04:00"
}
```

Créer une inscription (utiliser les identifiants retournés lors des créations) :

```json
{"student_id": 1, "activity_id": 3}
```

Les écritures ne reçoivent pas de champ `id`. Les propriétés de corps non prévues sont rejetées. Les créations renvoient 201 et la ressource créée. La suppression d’un Famoco renvoie 204 sans corps ; supprimer une seconde fois le même identifiant renvoie 404.

## Exemples de lecture

`GET /famocos/1` :

```json
{
  "id": 1,
  "nom": "Famoco Saint-Denis 01 — fictif",
  "room_id": 1,
  "salle": {"id": 1, "nom": "A101"}
}
```

`GET /registrations?student_card_id=DEMO-CARD-001` renvoie les inscriptions enrichies. Chaque élément contient `id`, `student_id`, `activity_id`, puis les objets `student`, `activity` et `salle`. L’activité porte le nom et les horaires ; l’étudiant porte son nom et sa carte. Ces informations sont assemblées à la lecture, sans duplication en stockage.

## Dates et instants

- `date=2026-10-05` signifie la journée UTC du 5 octobre, de minuit inclus à minuit suivant exclu.
- `at=2026-10-05T09:00:00%2B04:00` signifie l’instant 09 h à UTC+4, donc 05 h UTC.
- Dans une URL, encoder `+` en `%2B` ou utiliser `curl --data-urlencode`.
- Une date-heure sans fuseau est refusée. Les réponses sont normalisées en UTC, suffixe `Z`.
- `date` et `at` ensemble renvoient 422 pour éviter un filtre ambigu.
- `date=9999-12-31` est refusée car le calcul du lendemain dépasse le calendrier Python.
- Toute date-heure reçue en paramètre (`at`, `from`, `to`, `since`) ou pour créer une activité doit tomber entre **2000 et 2099** une fois ramenée en UTC : **422** sinon (avant l'audit du 19/11/2026, « an 1 +05:00 » provoquait une erreur 500).
- Exception voulue : l'heure de lecture `scanned_at` d'un terminal n'est **jamais refusée** (l'app jette un scan hors ligne refusé) : une horloge remise à zéro (1970) ou extrême est ramenée entre l'ouverture de l'appel et maintenant, comme toute heure de lecture.
- Identifiants et `offset` : au plus 2⁶³ − 1, la limite de SQLite (**422** au-delà, au lieu d'une erreur 500).
- Une séance de 09 h à 11 h est active à 09 h et ne l’est plus à 11 h.
- Les journées incluent les séances à cheval sur minuit, pas seulement celles qui débutent ce jour-là.

## Erreurs

| Code | Sens |
|---|---|
| 404 | Ressource / référence inexistante |
| 409 | Carte ou salle déjà présente, double inscription, contrainte SQL, Famoco dont la salle n'existe plus côté EPITECH, appel ouvert hors de la fenêtre de son activité |
| 422 | Corps invalide, champ supplémentaire, horaire incohérent, fuseau absent ou filtre invalide |
| 502 | (Famoco) réponse inattendue de l'API EPITECH |
| 503 | Base inaccessible, verrou SQLite persistant, ou (Famoco) API EPITECH injoignable |
| 401 | Authentification absente ou invalide (en-tête `WWW-Authenticate: Bearer`) |
| 403 | Authentifié mais hors périmètre (terminal sur un autre Famoco, admin qui tente de scanner, clé EPITECH en lecture seule qui écrit) |
| 413 | Corps de requête > 64 Kio |
| 429 | Trop d'échecs d'authentification depuis cette IP, ou trop de scans pour ce terminal (en-tête `Retry-After`) |
| 500 | Erreur inattendue ; message générique, détail uniquement dans les journaux serveur |

Les erreurs suivent la RFC 9457 (`application/problem+json`, voir « Format des réponses ») ; leur champ `detail` porte le message. Les erreurs de validation FastAPI renvoient un tableau `detail` qui indique les champs concernés. Les erreurs SQL internes ne sont pas exposées au client ; les erreurs opérationnelles sont journalisées côté serveur.

## Authentification

Toutes les routes sauf `/health` (et l'admin statique) exigent un secret. Détails, matrice complète et checklist de production : [SECURITE.md](SECURITE.md).

- **Famoco, administration** : `Authorization: Bearer <ADMIN_API_KEY>`.
- **Famoco, terminal** : `X-Device-Token: fmc_<id>_<secret>` (ou `Authorization: Bearer fmc_…`). Un terminal ne lit que lui-même et n'agit que sur les appels de sa salle. Si `X-Device-Token` est présent, `Authorization` est ignoré (jamais d'élévation de droits).
- **Swagger** (`/docs`) : bouton *Authorize*, mode d'emploi dans [SECURITE.md](SECURITE.md#tester-avec-swagger).
- **EPITECH fictif** : `Authorization: Bearer <clé>` ; clé de `API_KEYS` = lecture + écriture, de `READONLY_API_KEYS` = `GET` seulement.

### Jeton d'un terminal

| Méthode | Route | |
|---|---|---|
| POST | `/famocos/{id}/device-token` | Admin. Émet (ou remplace) le jeton, **201**, renvoyé une seule fois : `{"famoco_id": 1, "token": "fmc_1_…", "issued_at": "…Z"}` |
| DELETE | `/famocos/{id}/device-token` | Admin. Révoque, **204** |

`GET /famocos/{id}` renvoie `device_token_issued_at` (date d'émission, ou `null` si le terminal n'a pas de jeton) ; jamais le jeton ni son empreinte.

## Appel (partie 3, service Famoco)

Utilisé par l'application terminal (`docs/FAMOCO_APP.md`). Les sessions d'appel sont stockées dans la base Famoco ; EPITECH est seulement **lu** (activité, inscrits, étudiant d'une carte).

`POST /attendance-sessions`, `…/scan` et `…/close` sont réservés aux **terminaux** (jeton du terminal) : l'admin reçoit 403. Les lectures (`GET`) sont ouvertes à l'admin (tous les appels) et aux terminaux (appels de leur salle). Un appel d'une autre salle répond 404 au terminal.

### Activités proposées au terminal

`GET /famocos/{id}/activities?from=2026-10-04T20:00:00Z&to=2026-10-05T20:00:00Z`

Sans `from`/`to` : maintenant ± 12 h. `from < to`, 7 jours maximum, fuseau obligatoire (422 sinon). Le terminal envoie sa journée locale convertie en UTC.

```json
[{"id": 1, "nom": "Atelier Python fictif", "starts_at": "2026-10-05T05:00:00Z", "ends_at": "2026-10-05T07:00:00Z",
  "suggested": true, "session": null},
 {"id": 2, "nom": "Projet Web fictif", "starts_at": "2026-10-05T07:00:00Z", "ends_at": "2026-10-05T08:00:00Z",
  "suggested": false, "session": {"id": 4, "status": "closed"}}]
```

`suggested` : la première activité en cours (ou qui commence dans `SCAN_EARLY_MINUTES`) dont l'appel n'est pas terminé. C'est une proposition : le terminal demande toujours confirmation.

### Connexion automatique : `POST /famocos/{id}/auto-connect`

Réservé au terminal lui-même (403 sinon, 403 aussi pour l'admin). L'app l'appelle au démarrage puis toutes les 30 s sur l'écran de choix. Décision, dans l'ordre :

1. le terminal a un appel ouvert, dans sa salle, dont l'activité n'est pas finie → `already_in_session` (il n'en change pas) ;
2. sinon, première activité de sa salle telle que `début − 15 min ≤ maintenant < fin` et dont l'appel n'est pas terminé → appel démarré (`started`, **201**) ou rejoint s'il a été ouvert par un autre terminal de la salle (`joined`) ;
3. sinon `none`, avec `next_activity` (prochaine activité dans les 12 h) et `connect_at` (heure de la connexion automatique).

```json
{"status": "none", "message": "Prochaine activité : « Projet Web »", "session": null,
 "next_activity": {"id": 2, "nom": "Projet Web", "starts_at": "2026-10-05T07:00:00Z", "ends_at": "2026-10-05T08:00:00Z"},
 "connect_at": "2026-10-05T06:45:00Z"}
```

Les 15 minutes suivent `SCAN_EARLY_MINUTES`. Un appel terminé n'est jamais rouvert. Un appel resté ouvert d'une activité **déjà finie** ne bloque pas la connexion à la suivante (il reste à terminer). Le démarrage automatique est inscrit au journal d'audit (`session.started`, `details.auto = true`).

### Démarrer : `POST /attendance-sessions`

```json
{"famoco_id": 1, "activity_id": 1}
```

- L'activité doit se dérouler dans la salle du terminal, sinon **409**.
- **Fenêtre d'ouverture** : de `SCAN_EARLY_MINUTES` (15 min) avant le début de l'activité jusqu'à sa fin, comme la
  connexion automatique et le QR-code. Avant : **409** « Trop tôt : l'appel de « … » s'ouvre à 08:45 » (date précisée
  si ce n'est pas le jour même) ; après la fin : **409** « Cette activité est terminée… » (les présences se corrigent
  depuis l'administration). L'écran de choix du terminal permet de naviguer vers hier ou demain : sans cette règle, un
  appel d'hier était aussitôt fermé par la tâche de fond (tous les inscrits absents, e-mails d'alerte), et un appel de
  la semaine suivante laissait badger des jours à l'avance. Rejoindre un appel **déjà ouvert** reste toujours possible.
- Crée la session et une ligne `pending` par inscrit (liste lue chez EPITECH) → **201**.
- Un appel **ouvert** existe déjà pour cette activité → il est renvoyé tel quel, **200** (double clic, deuxième terminal de la même salle, relance après coupure).
- Un appel **terminé** existe → **409** « L'appel de cette activité est déjà terminé ».

Réponse (`SessionDetail`, aussi renvoyée par `GET /attendance-sessions/{id}` et `…/close`) :

```json
{
  "id": 3, "status": "open", "room_id": 1, "famoco_id": 1,
  "started_at": "2026-10-05T05:01:12Z", "ended_at": null,
  "activity": {"id": 1, "nom": "Atelier Python fictif", "starts_at": "2026-10-05T05:00:00Z", "ends_at": "2026-10-05T07:00:00Z"},
  "salle": {"id": 1, "nom": "A101"},
  "counts": {"registered": 2, "present": 0, "absent": 0, "pending": 2},
  "records": [
    {"student_id": 1, "nom": "Alice Exemple", "status": "pending", "scanned_at": null},
    {"student_id": 2, "nom": "Noé Fictif", "status": "pending", "scanned_at": null}
  ]
}
```

### Scanner : `POST /attendance-sessions/{id}/scan`

```json
{"card_id": "DEMO-CARD-001"}
```

Réponse **toujours 200** pour un résultat métier (le terminal affiche `status`) ; 404 si la session n'existe pas, 422 si `card_id` est vide, 503 si EPITECH ne répond pas (rien n'est enregistré).

| `status` | Cas | Écrit en base |
|---|---|---|
| `accepted` | Étudiant inscrit, premier scan | ligne passée à `present` + `scanned_at` |
| `already_scanned` | Étudiant déjà présent dans cet appel | rien |
| `not_registered` | Étudiant connu, non inscrit à l'activité | rien |
| `unknown_card` | Aucun étudiant avec cette carte | rien (aucun étudiant créé) |
| `session_closed` | Appel déjà terminé | rien (sauf scan hors ligne lu avant la fin, voir v3) |

```json
{"status": "accepted", "message": "Présence enregistrée", "card_id": "DEMO-CARD-001",
 "student": {"id": 1, "nom": "Alice Exemple"}, "scanned_at": "2026-10-05T05:30:00Z",
 "counts": {"registered": 2, "present": 1, "absent": 0, "pending": 1}}
```

Inscription faite **après** le démarrage : l'étudiant n'a pas de ligne ; le serveur vérifie alors l'inscription auprès d'EPITECH et, si elle existe, l'ajoute directement `present`.

Deux scans simultanés de la même carte : la transaction `BEGIN IMMEDIATE` les sérialise, le second voit la ligne `present` et répond `already_scanned` ; la contrainte `UNIQUE(session_id, student_id)` empêche de toute façon un doublon.

### Terminer : `POST /attendance-sessions/{id}/close`

1. Lecture de la liste **actuelle** des inscrits chez EPITECH, avant toute écriture. EPITECH injoignable → **503**, rien n'est modifié, l'appel reste ouvert.
2. Une seule transaction SQLite : ajout en `pending` des inscrits apparus depuis le démarrage, `pending → absent`, session `closed` + `ended_at`.
3. Réponse : le `SessionDetail` final.

Idempotent : sur un appel déjà terminé, renvoie le même résultat (même `ended_at`, mêmes statuts), 200.

Après clôture, la base refuse elle-même toute modification des lignes et toute réouverture (triggers, voir `docs/DATABASE.md`).

### Liste : `GET /attendance-sessions`

Résumés (`SessionDetail` sans `salle` ni `records`), plus récents d'abord. Filtres : `famoco_id`, `activity_id`, `status` (`open`/`closed`). Le terminal l'utilise pour reprendre un appel resté ouvert après un redémarrage.

## Format des réponses (v2)

- **`X-Request-ID`** sur chaque réponse, toujours généré par le serveur. Un client peut envoyer le sien (8 à 64 caractères `[A-Za-z0-9._-]`) : il revient dans `X-Client-Request-ID` pour faire le lien. Il figure aussi dans chaque erreur et chaque événement d'audit.
- **Erreurs RFC 9457** : `Content-Type: application/problem+json`,
  ```json
  {"type": "about:blank", "title": "Forbidden", "status": 403, "detail": "Ce terminal ne peut agir que pour lui-même",
   "instance": "/famocos/2", "request_id": "3f2b9c0e8a1d4e6f9b7c5a3d1e0f2a4b"}
  ```
  `detail` est inchangé (chaîne, ou liste `{loc, msg, type}` pour un 422) : l'app Android et l'admin l'affichent comme avant. Les valeurs saisies ne sont jamais renvoyées dans un 422.

## Nouveautés v2 (service Famoco)

| Méthode | Route | Qui | Réponse |
|---|---|---|---|
| GET | `/me` | tous | `{role, can_write, famoco_id, room_id, salle}` |
| GET | `/attendance-sessions/{id}/events?max_seconds=` | admin, auditeur, terminal de la salle | flux `text/event-stream` |
| GET | `/attendance-sessions/{id}/export.csv` | admin, auditeur | CSV `;`, UTF-8 avec BOM, `Content-Disposition: attachment` |
| GET | `/stats/overview?from=&to=&room_id=` | admin, auditeur | totaux, par salle, 50 derniers appels, 10 étudiants les plus absents |
| GET | `/audit-events?action=&actor=&target=&since=` | admin, auditeur | événements, plus récents d'abord |
| GET | `/audit-events/verify` | admin, auditeur | `{valid, events, first_invalid_id, head, keyed}` |

`GET /famocos` et `GET /famocos/{id}` ajoutent `last_seen_at`, `last_seen_ip` et `online` (vu dans les 2 dernières minutes).

### Direct : `GET /attendance-sessions/{id}/events`

```text
retry: 3000
id: 1
event: snapshot
data: {"id": 3, "status": "open", "counts": {...}, "records": [...], ...}

id: 2
event: scan
data: {"student_id": 1, "nom": "Alice Exemple", "scanned_at": "2026-10-05T05:03:40Z", "counts": {...}}

id: 3
event: closed
data: {"counts": {...}, "ended_at": "2026-10-05T07:00:00Z"}
```

`timeout` à la durée maximale (15 min par défaut, `max_seconds` pour moins) : le client se reconnecte. `revoked` si, pendant le flux, le jeton du terminal est révoqué ou renouvelé, ou s'il change de salle : le flux s'arrête aussitôt. La boucle du direct ne lit que la base Famoco (aucun appel à EPITECH). Commentaire `: ping` toutes les 15 s. 3 flux simultanés par appelant, 50 au total (429 + `Retry-After`). Le périmètre est vérifié **avant** d'ouvrir le flux (404 hors de sa salle). Dans un navigateur, lire le flux avec `fetch` : `EventSource` ne permet pas d'envoyer l'en-tête d'authentification (voir `admin/data.js`, `streamSession`).

### Statistiques : `GET /stats/overview`

Période sur la date de **début des activités**, 30 derniers jours par défaut, 366 jours au plus. `presence_rate = présents / (présents + absents)` : les « non scannés » d'un appel encore ouvert ne comptent pas comme absences. `students_at_risk` : au plus 10 étudiants, au moins 2 appels décidés, taux < 100 %, du plus bas au plus haut.

## Nouveautés v3

### Retard

Une carte lue plus de `LATE_AFTER_MINUTES` (10 par défaut) après le **début de l'activité** est une présence en retard : `status: "accepted"`, `late_minutes: 23`, message « Présence enregistrée — en retard (23 min) ». La valeur est figée au scan (changer le réglage ne réécrit pas les appels passés). Compteur `counts.late` (inclus dans `present`), champ `late_minutes` sur chaque étudiant, colonne `retard_min` de l'export CSV.

### Scans hors ligne

Le terminal renvoie une carte lue pendant une coupure avec son heure de lecture :

```json
{"card_id": "DEMO-CARD-002", "scanned_at": "2026-10-05T05:12:09Z"}
```

- L'heure est **ramenée** entre l'ouverture de l'appel et maintenant : une horloge de terminal décalée ne peut ni antidater un scan avant l'appel, ni le dater dans le futur. Le retard est calculé sur cette heure.
- Réponse `offline: true` ; l'étudiant porte `offline: true` (colonne `hors_ligne` du CSV).
- **Appel terminé entre-temps** (par un autre terminal) : si la carte a été lue avant `ended_at` (+ 2 min de tolérance) et transmise moins de `OFFLINE_GRACE_HOURS` (24 h) après la fin, la présence est ajoutée comme **correction** `present` (auteur `famoco:<id>`, motif « Scan hors ligne lu à HH:MM UTC… ») et la réponse est `accepted`. Sinon `session_closed`.
- Sans `scanned_at`, rien ne change : scan en direct à l'heure du serveur.

### Corriger après l'appel : `POST /attendance-sessions/{id}/records/{student_id}/corrections`

Admin uniquement, sur un appel **terminé** (409 sinon).

```json
{"status": "justified", "reason": "Certificat médical reçu le 06/10"}
```

| `status` | Effet | Refusé (409) si |
|---|---|---|
| `justified` | absence justifiée (reste `absent`, `justified: true`) | l'étudiant est présent, ou déjà justifié |
| `present` | présence reconnue (carte oubliée…) | déjà présent |
| `absent` | retour à une absence non justifiée (annule une erreur) | déjà absent non justifié |

`reason` : 3 à 300 caractères. Réponse 201 : le `SessionDetail` à jour. Chaque étudiant porte alors `status` (effectif), `initial_status` (celui de l'appel), `justified` et `correction` (la dernière : `status`, `reason`, `author`, `created_at`). Les compteurs `present` / `absent` / `justified` suivent le statut effectif. Journal d'audit : `attendance.corrected` avec `{student_id, from, status}`, **sans le motif** (il peut être médical).

`GET /attendance-sessions/{id}/corrections` (admin, auditeur) : toutes les corrections dans l'ordre, y compris celles remplacées depuis.

### Statistiques

`late` et `justified` s'ajoutent aux compteurs de `/stats/overview`. Le taux devient `présents / (présents + absences non justifiées)` : une absence justifiée ne compte ni pour ni contre. `students_at_risk` ignore aussi les absences justifiées.

## Alertes d'absences par e-mail

**Règle.** À la fin de chaque appel (et après une correction « absent »), pour chaque étudiant absent : si ses absences **non justifiées** sur les appels terminés des `ABSENCE_ALERT_WINDOW_DAYS` (30) derniers jours atteignent `ABSENCE_ALERT_THRESHOLD` (3), une alerte est enregistrée, sauf :
- s'il a déjà reçu une alerte depuis moins de `ABSENCE_ALERT_COOLDOWN_DAYS` (7) ;
- s'il n'a aucune nouvelle absence depuis sa dernière alerte.

Une absence justifiée (ou corrigée en « présent ») ne compte pas. `ABSENCE_ALERT_THRESHOLD=0` désactive tout.

**Envoi.** L'e-mail part **après** la réponse à la clôture (le terminal n'attend jamais le serveur de mail) : destinataire = adresse de l'étudiant lue chez EPITECH (`GET /students/{id}`, champ `email`), `Reply-To` = `PEDAGO_EMAIL`, en-tête `Auto-Submitted: auto-generated`. Le texte rappelle les absences (activité, date à l'heure de `ALERT_TIMEZONE`), invite à se rapprocher de la pédagogie et explique comment faire retirer une absence justifiée. Juste avant l'envoi, le décompte est recalculé : si des absences ont été justifiées entre-temps et qu'il passe sous le seuil, rien n'est envoyé.

| `status` | Sens |
|---|---|
| `pending` | décidée, pas encore envoyée |
| `sent` | e-mail accepté par le serveur SMTP (`sent_at`) |
| `failed` | panne SMTP ou EPITECH (`error`) ; retentée à chaque fin d'appel, 5 essais au plus, puis via `POST /absence-alerts/dispatch` |
| `skipped` | pas de `SMTP_HOST`, pas d'adresse chez EPITECH, ou absences justifiées depuis |

Routes : `GET /absence-alerts` (filtres `status`, `student_id`), `GET /absence-alerts/{id}/preview` (objet et texte, recalculés), `POST /absence-alerts/dispatch` (admin : envoie les alertes en attente et relance **tous** les échecs ; réponse `{sent, failed, skipped}`).

Contrat EPITECH : `EpitechClient.get_student(id)` → `{"id", "nom", "email"}`. L'API fictive a désormais un champ `email` facultatif sur les étudiants (migration EPITECH 002 ; adresses de démo en `@etudiants.example`, Sam Test sans adresse).

## Nouveautés v4

### Badge encadrant

`SessionCreate` et `POST …/close` acceptent `supervisor_card` (badge lu sur le terminal). Avec `SUPERVISOR_BADGE_REQUIRED=true` :

| Cas | Réponse |
|---|---|
| Ouvrir un appel sans badge | 403 « Badge encadrant requis pour ouvrir l'appel » |
| Badge inconnu ou désactivé | 403 « Badge encadrant non reconnu » (audit `supervisor.badge_refused`) |
| 5 badges refusés en 5 min sur ce terminal | 429 + `Retry-After` |
| Rejoindre un appel **déjà ouvert** | 200, sans badge |
| Terminer sans badge / relancer une clôture déjà faite | 403 / 200 (idempotent) |
| `POST /famocos/{id}/auto-connect` quand l'activité commence | `status: badge_required`, `next_activity` |

Sans l'option, un badge est facultatif, mais vérifié s'il est fourni. Les réponses d'appel portent `badge_required`, `opened_by` et `closed_by` (`{id, nom}`) ; `RoomActivity` porte `badge_required` et `exit_scan`.

Encadrants : `GET /supervisors` (admin, auditeur ; `include_inactive=true`), `POST /supervisors {nom, card_id}` (admin ; 409 si badge déjà actif, réactivation sinon), `DELETE /supervisors/{id}` (désactivation, 204). Le badge n'est jamais renvoyé : `card_hint` = 4 derniers caractères.

### Présence sans carte : `POST /attendance-sessions/{id}/manual`

```json
{"student_id": 2, "supervisor_card": "PEDAGO-01"}
```

Terminal de la salle, appel **ouvert** (409 sinon), étudiant de la liste de l'appel (404 sinon). Réponse `ScanResult` : `accepted` (message « Présence validée sans carte… », `late_minutes` calculé) ou `already_scanned`, `method: "manual"`. Audit `attendance.manual` `{student_id, supervisor_id}`.

### Pointage de sortie : `POST /attendance-sessions/{id}/exit-scan`

Activé par activité : `PUT /activity-options/{activity_id} {"exit_scan": true}` (admin ; 404 si l'activité n'existe pas chez EPITECH). Corps `{card_id, scanned_at?}`, toujours 200 :

| `status` | Cas |
|---|---|
| `left` | sortie enregistrée ; `early_leave_minutes` si plus de `EARLY_LEAVE_MINUTES` avant la fin |
| `already_left` | déjà sorti (heure d'origine renvoyée) |
| `not_present` | l'étudiant n'a pas été marqué présent |
| `unknown_card`, `not_registered` | comme pour l'entrée |
| `session_closed` | appel terminé |
| `exit_disabled` | option non activée pour l'activité |

Chaque étudiant porte `left_at`, `early_leave_minutes` et `method` ; compteurs `left`, `early_leave` ; statistiques `early_leave` et `manual` ; colonnes CSV `methode`, `sortie_utc`, `depart_anticipe_min`.

### Santé du parc

`POST /famocos/{id}/heartbeat` (terminal, pour lui-même) : `{battery_percent 0-100, charging, nfc_enabled, app_version}`. Les champs apparaissent dans `GET /famocos[/{id}]` (`health_at`). `GET /fleet/health` (admin, auditeur) : par terminal, prochaine activité de sa salle et `issues[]` (`code`, `severity`, `message`) parmi `silent`, `battery_low`, `battery_critical`, `nfc_off`, `outdated_app`, `no_token` ; `epitech_available: false` si EPITECH ne répond pas (alertes batterie incomplètes).

## Nouveautés v5 : tâches de fond

Un thread du serveur exécute toutes les `JOBS_INTERVAL_SECONDS` (60) : fermeture des appels oubliés, envoi des e-mails d'alerte en attente, récap du parc s'il est dû. `POST /jobs/run` (admin) fait un tour immédiatement et renvoie `{auto_closed: [ids], auto_close_failed: [ids], alerts: {sent, failed, skipped} | null, fleet_report: {…} | null}`.

### Fermeture automatique

Tout appel `open` dont l'activité s'est terminée depuis plus de `AUTO_CLOSE_AFTER_MINUTES` (30 ; 0 = jamais) est terminé comme par `POST …/close` (inscrits relus chez EPITECH, non-scannés absents, une transaction), sans badge. Les appels portent `auto_closed` (`true` si fermé ainsi). Audit : `session.closed`, acteur `system`, `{"auto": true}`. EPITECH injoignable : l'appel figure dans `auto_close_failed` et sera retenté.

### Récap hebdomadaire du parc (tableau de bord)

Publié en base et affiché sur la Vue d'ensemble de l'admin ; **aucun e-mail**.

| Route | Rôle | Effet |
|---|---|---|
| `GET /fleet/reports` | admin, auditeur | 20 derniers récaps, sans le détail : `id`, `week` (ISO), `period_start`, `period_end`, `created_at`, `trigger` (`schedule` / `manual`), `created_by`, `issues`, `title` |
| `GET /fleet/reports/latest`, `GET /fleet/reports/{id}` | admin, auditeur | récap complet : en plus `body` (texte) et `data` (`summary`, `to_fix`, `terminals`, `epitech_available`) ; 404 si aucun |
| `GET /fleet/reports/preview` | admin, auditeur | récap des 7 derniers jours, sans rien enregistrer |
| `POST /fleet/reports` | admin | publie maintenant (201) |

Publication automatique : `FLEET_REPORT_WEEKDAY` (1 = lundi, 0 = jamais), à partir de `FLEET_REPORT_HOUR` (8), heure de `ALERT_TIMEZONE`, une fois par semaine ISO (index unique sur `week` pour `trigger = 'schedule'`). Période : les 7 jours précédant la publication. Audit : `fleet_report.published`.

## Nouveautés v6 : démarrage par QR-code

Guide : [QR_DEMARRAGE.md](QR_DEMARRAGE.md). Avec `QR_START_REQUIRED=true` :

| Route | Qui | Effet |
|---|---|---|
| `POST /famocos/{id}/auto-connect` | terminal | `status: qr_required` (et `message` à afficher) tant que le responsable n'a pas lancé l'appel ; ensuite `started` / `joined` comme avant |
| `POST /attendance-sessions` | terminal | **409** tant que le QR-code n'a pas été scanné (rejoindre un appel déjà ouvert reste possible) |
| `GET /famocos/{id}/activities` | tous | champ `qr_required` ; `badge_required` passe à `false` (le QR-code autorise l'ouverture) |
| `GET /attendance-sessions/{id}` | tous | champ `qr_confirmed_at` (heure du lancement par le responsable) |
| `GET /start-invitations` | admin, auditeur | QR-codes : `status` `pending` / `sent` / `failed` / `skipped` / `confirmed`, `expired`, destinataire masqué, IP du téléphone. Filtres `activity_id`, `status` |
| `POST /start-invitations/{id}/resend` | admin | nouveau QR-code (l'ancien cesse de fonctionner) ; 409 si déjà lancé ou terminé, 429 moins d'une minute après un envoi |
| `GET /qr/{jeton}` | public (jeton) | page HTML : activité + bouton ; **n'ouvre rien**. 404 lien inconnu (compté comme échec d'authentification), 410 expiré, 409 trop tôt |
| `POST /qr/{jeton}` | public (jeton) | « Démarrer l'appel » : invitation confirmée, une seule fois |
| `POST /jobs/run` | admin | `qr_start: {sent, failed, skipped}` en plus |

`/qr/{jeton}` n'apparaît pas dans l'OpenAPI (page, pas une route d'API). API EPITECH : `responsable_email` (facultatif) sur les activités.

**v6, sécurité (terminaux)** : `GET /attendance-sessions[/{id}]` ne renvoie à un terminal que les appels en cours ou terminés depuis moins de 25 h (404 sinon), sans le motif ni l'auteur des corrections (`correction: null`). Voir [AUDIT_SECURITE.md](AUDIT_SECURITE.md).

