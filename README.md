# Famoco / {EPITECH.} fictif

Deux services indépendants et une application terminal :

- **`famoco_api`** : parc de terminaux Famoco. C'est le service destiné à être **déployé chez EPITECH**.
- **`epitech_api`** : API {EPITECH.} **fictive** (salles, étudiants, cartes, activités, inscriptions). Elle remplace la vraie API EPITECH, à laquelle nous n'avons pas accès, pendant le développement.
- **`famoco_app`** : application Android des terminaux **FX200** (partie 3) pour faire l'**appel** d'une activité : choix de l'activité, scan des cartes étudiantes, fin d'appel (non scannés → absents, côté serveur). Voir [docs/FAMOCO_APP.md](docs/FAMOCO_APP.md).

Famoco ne lit jamais la base EPITECH : il interroge l'API EPITECH en HTTP via `famoco_api/epitech_client.py`. Pour passer à la vraie API, on change `EPITECH_API_URL` (et, si son format diffère, l'adaptateur dans ce fichier) ; on ne déploie pas `epitech_api`. Voir [docs/OVERVIEW.md](docs/OVERVIEW.md).

Données entièrement inventées. L'app a été compilée pour Android 6 et testée avec un lecteur simulé ; elle n'a pas encore été essayée sur un FX200 ni avec de vraies cartes.

## Démarrage avec Docker

```bash
python3 scripts/init_env.py      # crée .env avec des clés aléatoires ; sur un .env existant, ajoute seulement les clés manquantes
docker compose up --build
```

Ouvrir l'admin et se connecter avec la valeur `ADMIN_API_KEY` du fichier `.env` (ou `AUDITOR_API_KEY` pour une consultation en lecture seule). **Mise à jour depuis la v1** : relancer `python3 scripts/init_env.py`, qui ajoute `AUDITOR_API_KEY` et `AUDIT_KEY` sans toucher aux clés existantes. **Toute l'API est authentifiée** : voir [docs/SECURITE.md](docs/SECURITE.md).

| Service | URL |
|---|---|
| Famoco — administration | http://localhost:8000/admin/ |
| Famoco — API / Swagger | http://localhost:8000/docs (bouton *Authorize* : voir [SECURITE.md](docs/SECURITE.md#tester-avec-swagger)) |
| EPITECH fictif — API / Swagger | http://localhost:8001/docs |
| État (Famoco vérifie aussi EPITECH) | http://localhost:8000/health |

Ports modifiables dans `.env` (`FAMOCO_PORT`, `EPITECH_PORT`). Chaque service a son volume (`famoco-data`, `epitech-data`). Famoco attend qu'EPITECH soit sain avant de démarrer.

```bash
docker compose down                  # arrêter en conservant les données
docker compose down -v               # tout effacer (irréversible)
docker compose logs famoco epitech
```

> Si vous aviez lancé l'ancienne version (un seul service, volume `databases`), les nouvelles bases repartent des données de démo. L'ancien volume peut être supprimé avec `docker volume rm <projet>_databases`.

## Démarrage local sans Docker

Python **3.12**. Deux terminaux, depuis la racine :

```bash
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python3 scripts/init_env.py && set -a && . ./.env && set +a   # clés dans les deux terminaux

# Terminal 1 — EPITECH fictif
API_KEYS=$ADMIN_API_KEY READONLY_API_KEYS=$EPITECH_API_KEY,$AUDITOR_API_KEY CORS_ORIGINS=http://localhost:8000 \
  python -m uvicorn epitech_api.main:app --reload --port 8001

# Terminal 2 — Famoco
ADMIN_API_KEYS=$ADMIN_API_KEY AUDITOR_API_KEYS=$AUDITOR_API_KEY AUDIT_KEY=$AUDIT_KEY EPITECH_API_KEY=$EPITECH_API_KEY \
EPITECH_API_URL=http://127.0.0.1:8001 EPITECH_PUBLIC_URL=http://localhost:8001 \
  python -m uvicorn famoco_api.main:app --reload --port 8000
```

`data/epitech.sqlite3` et `data/famoco.sqlite3` sont créés au démarrage. Initialiser sans lancer les serveurs : `python -m scripts.init_db --seed` (option `--service epitech|famoco`).

**Campus de démonstration réaliste** (52 étudiants, 6 semaines de cours, ~110 appels avec retards, hors ligne, corrections, alertes, santé du parc, récaps, journal d'audit vérifiable) : sur des bases neuves, EPITECH lancé et **Famoco arrêté**, `python -m scripts.fake_data` (~45 s), puis démarrer Famoco. Docker et détails : [docs/DONNEES_FICTIVES.md](docs/DONNEES_FICTIVES.md).

### Variables

| Variable | Service | Défaut | Rôle |
|---|---|---|---|
| `DATA_DIR` | les deux | `./data` | Dossier de la base SQLite |
| `SEED_DEMO` | les deux | `true` | Charger `database/demo.json` une seule fois |
| `CORS_ORIGINS` | epitech | vide | Origines autorisées (l'admin Famoco) |
| `EPITECH_API_URL` | famoco | `http://127.0.0.1:8001` | URL de l'API EPITECH vue par le serveur Famoco |
| `EPITECH_PUBLIC_URL` | famoco | vide | URL de l'EPITECH **fictif** vue par le navigateur (admin, qui y envoie sa clé). Vide avec la vraie API |
| `EPITECH_TIMEOUT` | famoco | `5` | Délai max d'un appel à EPITECH (s) |
| `ADMIN_API_KEYS` | famoco | **obligatoire** | Clé(s) d'administration, ≥ 32 caractères, séparées par des virgules (rotation) |
| `EPITECH_API_KEY` | famoco | vide | Clé envoyée à l'API EPITECH (lecture seule suffit) |
| `API_KEYS` / `READONLY_API_KEYS` | epitech | **obligatoire** / vide | Clés lecture + écriture / lecture seule de l'EPITECH fictif |
| `API_DOCS` | les deux | `true` | `false` masque `/docs` (Swagger auto-hébergé) et `/openapi.json` |
| `AUDITOR_API_KEYS` | famoco | vide | Clé(s) en lecture seule (rôle auditeur) |
| `AUDIT_KEY` | famoco | vide (avertissement) | Clé HMAC du journal d'audit chaîné ; générée par `init_env.py` |
| `LIVE_MAX_SECONDS` | famoco | `900` | Durée max d'un flux `/events` avant reconnexion |
| `HSTS` | famoco | `false` | `true` uniquement derrière HTTPS |
| `ALLOWED_HOSTS` | famoco | vide | Noms d'hôte acceptés (vide = tous) |
| `SCANS_PER_MINUTE` | famoco | `120` | Débit max de scans par terminal |
| `AUTH_FAILURES_PER_WINDOW` / `AUTH_FAILURE_WINDOW_SECONDS` | les deux | `20` / `300` | Échecs d'authentification tolérés par IP avant 429 |
| `SCAN_EARLY_MINUTES` | famoco | `15` | Une activité est suggérée au terminal dès N minutes avant son début |
| `LATE_AFTER_MINUTES` | famoco | `10` | Carte lue plus de N minutes après le début = présence **en retard** |
| `OFFLINE_GRACE_HOURS` | famoco | `24` | Scan hors ligne lu avant la fin de l'appel : accepté jusqu'à N h après la fin |
| `ABSENCE_ALERT_THRESHOLD` / `_WINDOW_DAYS` / `_COOLDOWN_DAYS` | famoco | `3` / `30` / `7` | E-mail à l'étudiant à partir de N absences non justifiées sur la fenêtre ; au plus un par délai. `0` = désactivé |
| `SUPERVISOR_BADGE_REQUIRED` | famoco | `false` | `true` : ouvrir / terminer un appel et valider sans carte exigent un badge encadrant (**obligatoire en production**, exige `AUDIT_KEY`) |
| `EARLY_LEAVE_MINUTES` | famoco | `10` | Sortie pointée plus de N min avant la fin = départ anticipé |
| `FLEET_SILENT_HOURS` / `FLEET_LOW_BATTERY` / `FLEET_LOOKAHEAD_HOURS` | famoco | `2` / `20` / `3` | Alertes de santé du parc |
| `MIN_APP_VERSION` | famoco | vide | Version minimale attendue de l'app terminal (alerte sinon) |
| `DOMAIN` | compose | vide | Nom du serveur pour le profil HTTPS (Caddy) |
| `JOBS_INTERVAL_SECONDS` | famoco | `60` | Fréquence des tâches de fond (fermeture auto, e-mails, récap) ; `0` = aucune |
| `AUTO_CLOSE_AFTER_MINUTES` | famoco | `30` | Appel encore ouvert N min après la fin de l'activité → terminé par le serveur ; `0` = jamais |
| `FLEET_REPORT_WEEKDAY` / `FLEET_REPORT_HOUR` | famoco | `1` / `8` | Jour (1 = lundi, 0 = jamais) et heure de publication du récap du parc sur le tableau de bord (heure de `ALERT_TIMEZONE`) |
| `PEDAGO_EMAIL` | famoco | vide | Adresse de la pédagogie : citée dans l'e-mail et en `Reply-To` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_SECURITY` | famoco | vide, `587`, vide, vide, vide, `starttls` | Envoi des e-mails. `SMTP_HOST` vide = alertes enregistrées sans envoi |
| `FAMOCO_BIND` | compose | `127.0.0.1` | `0.0.0.0` pour exposer Famoco aux terminaux du réseau |
| `QR_START_REQUIRED` | famoco | `false` | `true` : l'appel ne s'ouvre qu'après le scan, par le responsable, du QR-code reçu par e-mail ([QR_DEMARRAGE.md](docs/QR_DEMARRAGE.md)) |
| `PUBLIC_URL` | famoco | vide | Adresse du serveur vue depuis un téléphone (lien du QR-code), ex. `https://famoco.campus.example` ; obligatoire avec `QR_START_REQUIRED` |
| `PROXY_SUBNET` / `PROXY_IP` | compose | `172.30.255.0/29` / `172.30.255.2` | Réseau et IP fixe du proxy HTTPS ; `FORWARDED_ALLOW_IPS` (défaut : `172.30.255.2`) doit valoir `PROXY_IP` |

## Tester

```bash
python -m pytest
set -a; . ./.env; set +a                     # charge ADMIN_API_KEY dans le shell
AUTH="Authorization: Bearer $ADMIN_API_KEY"
curl -H "$AUTH" http://localhost:8000/famocos/1
curl -H "$AUTH" 'http://localhost:8001/registrations?student_card_id=DEMO-CARD-001'
curl -H "$AUTH" --get http://localhost:8001/activities --data-urlencode 'at=2026-10-05T09:00:00+04:00'
curl -H "$AUTH" -X POST http://localhost:8000/famocos -H 'Content-Type: application/json' -d '{"nom":"Famoco de test","room_id":1}'
curl -H "$AUTH" -X POST http://localhost:8000/famocos/1/device-token   # jeton du terminal 1 (affiché une fois)
```

Les tests lancent les deux services en mémoire, reliés en HTTP, dans des dossiers temporaires. `tests/test_separation.py` échoue si `famoco_api` importe `epitech_api`.

## Nouveautés v3

- **Retard** : une carte lue plus de `LATE_AFTER_MINUTES` (10) après le début est une présence « en retard » (`late_minutes`, compteur `late`). Le terminal affiche « VALIDÉE · EN RETARD ».
- **Hors ligne** : sans réseau, le terminal garde les cartes avec leur heure de lecture et les renvoie dès que possible ; il refuse de terminer l'appel tant qu'il en reste. Si l'appel a été terminé entre-temps, une carte lue avant la fin devient une correction « présent ».
- **Justification d'absence** : sur un appel terminé, l'admin ajoute une absence justifiée, une présence reconnue ou un retour à « absent », avec motif. Rien n'est effacé (table en ajout seul) ; une absence justifiée ne fait pas baisser le taux de présence.

- **Alerte d'absences par e-mail** : à la fin d'un appel, un étudiant qui atteint 3 absences non justifiées sur 30 jours reçoit automatiquement un e-mail l'invitant à se rapprocher de la pédagogie (au plus un par semaine, seulement s'il y a de nouvelles absences). Page **Alertes** de l'admin. Voir [docs/API.md](docs/API.md#alertes-dabsences-par-e-mail).

Détails : [docs/API.md](docs/API.md#nouveautés-v3), [docs/DATABASE.md](docs/DATABASE.md#retard-hors-ligne-et-corrections-006), [docs/FAMOCO_APP.md](docs/FAMOCO_APP.md#11-mode-hors-ligne-v3).

## Nouveautés v4

- **Badge encadrant** : avec `SUPERVISOR_BADGE_REQUIRED=true`, seul un encadrant enregistré (admin → **Encadrants**) peut ouvrir et terminer un appel en badgeant sa carte sur le terminal.
- **Carte oubliée** : bouton **SANS CARTE** sur le terminal, recherche de l'étudiant par nom, présence validée par l'encadrant (méthode `manual`, tracée dans l'audit).
- **Pointage de sortie** : option par activité ; **MODE SORTIE** sur le terminal, départs anticipés repérés.
- **Santé du parc** : batterie, NFC, version envoyés par les terminaux ; alertes « silencieux », « batterie faible avant une activité », « NFC désactivé » dans admin → Sécurité.
- **Sécurisation** : test anonyme exhaustif de toutes les routes, badges hachés et limités, Bandit + pip-audit (vulnérabilité `certifi` corrigée), profil **HTTPS** (Caddy) dans `compose.yaml`.

**v5** : **fermeture automatique** des appels oubliés (30 min après la fin de l'activité, tâche de fond du serveur) et **récap hebdomadaire de l'état des Famoco** publié sur le tableau de bord de l'admin (Vue d'ensemble, lundi 8 h, historique des semaines, publication à la demande ; aucun e-mail).

**v6** : **démarrage de l'appel par QR-code** (`QR_START_REQUIRED`) : 15 min avant l'activité, son responsable reçoit un QR-code par e-mail ; l'appel ne s'ouvre sur le terminal qu'après qu'il l'a scanné avec son téléphone (fini les étudiants qui badgent puis repartent, et les activités qui « commencent » sans personne). Guide : [docs/QR_DEMARRAGE.md](docs/QR_DEMARRAGE.md). Plus un **audit de sécurité** de tout le projet, corrections comprises : [docs/AUDIT_SECURITE.md](docs/AUDIT_SECURITE.md) (app terminal 0.4.0 : HTTPS et code d'accès obligatoires en release, jeton jamais renvoyé ailleurs).

**Audit complet du 19/11/2026** : appel ouvrable hors de la fenêtre de son activité, erreurs 500 sur entrées extrêmes, règle des alertes d'absences, barre latérale de l'admin, redirections dans l'app, lenteur de l'EPITECH fictif : tout est corrigé et testé (286 tests). Rapport : [docs/AUDIT_COMPLET.md](docs/AUDIT_COMPLET.md).

**Guide complet de toutes les fonctionnalités ajoutées : [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md).**

## Partie 3 en bref : faire un appel sans Famoco

1. `docker compose up --build`, puis dans l'admin (Planning) créer une activité **en ce moment** dans A101 et y inscrire des étudiants.
2. APK debug : `famoco_app/tools/build_apk.sh debug` (ou Android Studio), installer sur un émulateur : `adb install -r famoco_app/build/manual/debug/famoco-appel-debug.apk`.
3. Admin → Famoco → fiche du Famoco 1 → **Générer un jeton**. Réglages de l'app : `http://10.0.2.2:8000`, Famoco `1`, ce jeton. COMMENCER L'APPEL, saisir `DEMO-CARD-001` → SIMULER LE SCAN, puis TERMINER L'APPEL.
4. Résultat dans l'admin, page **Appels**. Détails et installation sur FX200 : [docs/FAMOCO_APP.md](docs/FAMOCO_APP.md).

Tests : `python -m pytest` (serveur) et `famoco_app/tools/run_jvm_tests.sh [http://localhost:8000 <jeton du Famoco 1>]` (app).

## Endpoints

**Famoco (:8000)**

| Méthode | Route | Usage |
|---|---|---|
| GET | `/me` | Rôle et périmètre du secret envoyé (admin, auditeur, terminal) |
| GET, POST | `/famocos` | Lister (filtre `room_id`) / créer |
| GET, PUT, DELETE | `/famocos/{id}` | Lire / remplacer / supprimer |
| POST, DELETE | `/famocos/{id}/device-token` | Émettre (affiché une fois) / révoquer le jeton du terminal — admin |
| POST | `/famocos/{id}/auto-connect` | **Connexion automatique** du terminal à l'activité de sa salle qui commence dans ≤ 15 min (ou en cours), s'il n'est pas déjà en activité |
| GET | `/famocos/{id}/activities` | Activités de la salle du terminal (`from`, `to`), activité suggérée, état de l'appel |
| POST | `/attendance-sessions` | **Démarrer un appel** `{famoco_id, activity_id}` (201, ou 200 s'il est déjà ouvert) |
| GET | `/attendance-sessions` | Liste ; filtres `famoco_id`, `activity_id`, `status` |
| GET | `/attendance-sessions/{id}` | Compteurs + étudiants (`pending`, `present`, `absent`) |
| POST | `/attendance-sessions/{id}/scan` | `{card_id}` (+ `scanned_at` pour un scan lu hors ligne) → `accepted`, `already_scanned`, `not_registered`, `unknown_card`, `session_closed` ; `late_minutes` si en retard |
| POST | `/attendance-sessions/{id}/close` | **Terminer** : non scannés → absents, en une transaction ; idempotent |
| GET | `/attendance-sessions/{id}/events` | **Direct** (Server-Sent Events) : `snapshot`, `scan`, `closed`, `timeout` |
| POST | `/attendance-sessions/{id}/records/{student_id}/corrections` | **Corriger après l'appel** `{status: justified\|present\|absent, reason}` — admin ; ajout seul, la dernière correction fait foi |
| GET | `/attendance-sessions/{id}/corrections` | Historique des corrections — admin, auditeur |
| GET | `/attendance-sessions/{id}/export.csv` | Export CSV (Excel, `;`, formules neutralisées) — admin, auditeur |
| GET | `/absence-alerts`, `/absence-alerts/{id}/preview` | Alertes d'absences envoyées (ou non) et contenu de l'e-mail — admin, auditeur |
| POST | `/absence-alerts/dispatch` | Envoyer maintenant / relancer les échecs — admin |
| POST | `/attendance-sessions/{id}/manual` | **Présence sans carte** `{student_id, supervisor_card?}` — terminal de la salle, appel ouvert |
| POST | `/attendance-sessions/{id}/exit-scan` | **Pointage de sortie** `{card_id}` → `left` (+ `early_leave_minutes`), `already_left`, `not_present`, `exit_disabled`… |
| POST | `/famocos/{id}/heartbeat` | Batterie, charge, NFC, version — le terminal pour lui-même |
| GET | `/fleet/health` | Santé du parc et alertes — admin, auditeur |
| GET, POST, DELETE | `/supervisors[/{id}]` | Badges encadrants (lister / enregistrer / désactiver) — écriture admin |
| GET, PUT | `/activity-options[/{activity_id}]` | Options Famoco d'une activité (`exit_scan`) — écriture admin |
| GET | `/fleet/reports`, `/fleet/reports/latest`, `/fleet/reports/{id}`, `/fleet/reports/preview` | Récaps hebdomadaires du parc (tableau de bord) — admin, auditeur |
| POST | `/fleet/reports` | Publier un récap maintenant — admin |
| POST | `/jobs/run` | Lancer un tour des tâches de fond (fermeture auto, e-mails, récap dû) — admin |
| GET | `/start-invitations` | QR-codes de démarrage envoyés aux responsables (v6) — admin, auditeur |
| POST | `/start-invitations/{id}/resend` | Renvoyer le QR-code (nouveau lien, l'ancien cesse de fonctionner) — admin |
| GET, POST | `/qr/{jeton}` | Page du téléphone du responsable : afficher (n'ouvre rien) / « Démarrer l'appel » — publique, le jeton est le secret |
| GET | `/stats/overview` | Taux de présence global, par salle, par appel ; étudiants les plus absents (`from`, `to`, `room_id`) |
| GET | `/audit-events`, `/audit-events/verify` | Journal d'audit chaîné ; vérification d'intégrité |
| GET | `/health` | Base Famoco + joignabilité EPITECH (public) |

**EPITECH fictif (:8001)**

| Méthode | Route | Usage |
|---|---|---|
| GET, POST | `/rooms` | Lister / créer les salles |
| GET | `/rooms/{id}` | Détail d'une salle |
| GET | `/rooms/{id}/activities` | Séances de la salle, filtres `date` ou `at` |
| GET, POST | `/students` | Lister / créer ; filtre `student_card_id` |
| GET | `/students/{id}`, `/students/{id}/registrations` | Détail, inscriptions |
| GET, POST | `/activities` | Lister / créer ; filtres `room_id`, `date` ou `at` |
| GET | `/activities/{id}` | Détail d'une séance |
| GET, POST | `/registrations` | Lister / créer ; filtres `student_id`, `student_card_id`, `activity_id` |

Listes paginées : `limit` (1–500, défaut 100), `offset`. Détails : [docs/API.md](docs/API.md).

## Organisation

```text
famoco-epitech/
├── common/                  # technique partagée (SQLite, erreurs RFC 9457, sécurité, Swagger thémé) — aucun métier
│   └── docs_static/         # Swagger UI 5.33.1 auto-hébergé + thème + docs.js (aucun CDN)
├── epitech_api/             # SERVICE 1 : API EPITECH fictive (non déployée chez EPITECH)
│   ├── main.py  routes.py  service.py  repository.py  schemas.py  seed.py  config.py
│   └── database/            # 001_initial.sql + demo.json
├── famoco_api/              # SERVICE 2 : Famoco (déployable)
│   ├── epitech_client.py    # ← seul contact avec EPITECH (HTTP)
│   ├── attendance.py        # ← partie 3 : appel (démarrer, scanner, terminer)
│   ├── main.py  routes.py  service.py  repository.py  schemas.py  seed.py  config.py
│   ├── auth.py              # ← rôles admin / auditeur / terminal, jetons par terminal, présence
│   ├── audit_log.py         # ← journal d'audit chaîné (HMAC-SHA256)
│   ├── live.py  insights.py # ← direct (SSE), statistiques et export CSV
│   ├── absence_alerts.py    # ← alertes d'absences : règle, file d'envoi, SMTP
│   ├── supervisors.py       # ← badges encadrants (hachés) et options d'activité (pointage de sortie)
│   ├── fleet.py             # ← santé du parc (heartbeat, alertes)
│   ├── fleet_report.py      # ← récap hebdomadaire du parc (publié sur le tableau de bord)
│   ├── jobs.py              # ← tâches de fond : QR-codes, fermeture des appels oubliés, e-mails, récap
│   ├── qr_start.py  qr_pages.py  # ← v6 : QR-code de démarrage (e-mail au responsable, page du téléphone)
│   └── database/            # 001 … 011_qr_start.sql + demo.json
├── admin/                   # interface web servie par famoco_api (planning, appels…)
├── famoco_app/              # PARTIE 3 : application Android (FX200, Android 6, Java)
│   ├── app/src/main/        # écrans, client API, lecteur NFC (CardReader)
│   ├── app/src/debug/       # lecteur simulé + panneau « SIMULER LE SCAN » (absent en release)
│   ├── app/src/test*/       # tests JUnit
│   └── tools/               # build_apk.sh, run_jvm_tests.sh
├── docker/                  # epitech.Dockerfile, famoco.Dockerfile, Caddyfile (profil HTTPS)
├── scripts/                 # init_env.py, init_db.py, device_token.py, fake_data.py (campus de démonstration)
├── tests/
├── docs/
└── compose.yaml
```

## Données fictives

Deux niveaux : la **démo minimale** chargée au premier démarrage (`demo.json`, 4 étudiants, 5 et 6 octobre 2026), et le **campus réaliste** de `scripts/fake_data.py`, centré sur la date du jour ([DONNEES_FICTIVES.md](docs/DONNEES_FICTIVES.md)).

Éditer `epitech_api/database/demo.json` et `famoco_api/database/demo.json` **avant le premier chargement**. Après chargement, modifier le JSON ne change pas une base existante (marqueur `demo-v1`) : passer par l'API ou un nouveau `DATA_DIR`. Les `room_id` des Famoco de démo doivent exister dans le jeu EPITECH ; sinon la lecture du Famoco renvoie 409.

## Documentation

- **[Fonctionnalités ajoutées (v3, alertes, v4) : guide d'utilisation](docs/FONCTIONNALITES.md)**
- [Vue d'ensemble dev (schémas)](docs/OVERVIEW.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Tables et relations](docs/DATABASE.md)
- [Contrat HTTP](docs/API.md)
- [Administration](docs/ADMINISTRATION.md)
- [Application Famoco (partie 3)](docs/FAMOCO_APP.md)
- [Choix techniques](docs/CHOIX_TECHNIQUES.md)
- [Vérifications](docs/VERIFICATION.md)
- [Sécurité](docs/SECURITE.md)
- **[Démarrage de l'appel par QR-code (v6)](docs/QR_DEMARRAGE.md)**
- **[Audit de sécurité (v6)](docs/AUDIT_SECURITE.md)**
- **[Audit complet du 19/11/2026](docs/AUDIT_COMPLET.md)**
- [Jeu de données fictif réaliste](docs/DONNEES_FICTIVES.md)

Toute l'API est authentifiée : clé d'administration (ou d'auditeur, en lecture seule) pour l'admin, jeton propre à chaque terminal pour l'appel. Chaque réponse porte un `X-Request-ID`, les erreurs suivent la RFC 9457 (`application/problem+json`, champ `detail` inchangé). Avant d'exposer le service hors de la machine : HTTPS et checklist de [docs/SECURITE.md](docs/SECURITE.md).
