# Bases et relations

Les schémas SQL exécutables sont dans `epitech_api/database/` (`001_initial.sql`) et `famoco_api/database/` (`001_initial.sql`, `002_scans.sql`, `003_attendance.sql`, `004_device_tokens.sql`, `005_audit_presence.sql`, appliqués dans l'ordre ; base Famoco en version 5). Chaque service ne possède et n’ouvre que sa propre base. Chaque fichier SQLite possède une version de schéma `PRAGMA user_version` et une table technique `seed_history`.

## Base Famoco

| Table / colonne | Type | Rôle et contrainte |
|---|---|---|
| `famocos.id` | INTEGER | Clé primaire auto-incrémentée, identifiant du terminal dans ce simulateur |
| `famocos.nom` | TEXT | Nom non vide, 120 caractères maximum |
| `famocos.room_id` | INTEGER | Identifiant positif de salle dans EPITECH ; vérifié via l’API EPITECH (HTTP), pas par lecture de sa base |

Le champ conceptuel `salle` est stocké sous la forme `room_id`. L’API renvoie également `salle: {id, nom}` : le libellé n’est pas dupliqué dans la base Famoco. Un index sur `room_id` sert à retrouver les terminaux d’une salle.

## Base EPITECH fictive

| Table | Colonnes | Contraintes |
|---|---|---|
| `rooms` | `id`, `nom` | Identifiant auto-incrémenté ; nom unique et non vide |
| `students` | `id`, `nom`, `student_card_id` | Identifiant auto-incrémenté ; carte unique et non vide |
| `activities` | `id`, `nom`, `room_id`, `starts_at`, `ends_at` | Salle obligatoire ; fin strictement après début |
| `registrations` | `id`, `student_id`, `activity_id` | Références obligatoires ; paire étudiant/activité unique |

Noms : 1–120 caractères après suppression des espaces de bord. Cartes : chaîne de 1–80 caractères, espaces de bord supprimés ; les zéros initiaux sont conservés, la comparaison est sensible à la casse. Aucun email, téléphone ou donnée personnelle supplémentaire n’est inventé.

```mermaid
erDiagram
    ROOMS ||--o{ ACTIVITIES : accueille
    STUDENTS ||--o{ REGISTRATIONS : possede
    ACTIVITIES ||--o{ REGISTRATIONS : recoit
```

Une salle peut avoir zéro ou plusieurs séances. Un étudiant peut avoir plusieurs inscriptions. Une séance peut accueillir plusieurs étudiants. La relation entre étudiants et séances est donc plusieurs-à-plusieurs, matérialisée par `registrations`.

La relation supplémentaire `rooms` → `famocos` est aussi un-à-plusieurs, mais **applicative**, entre fichiers. Il n’existe pas de contrainte SQL interbase.

Les clés étrangères internes sont activées sur toutes les connexions ; les suppressions de parents référencés sont interdites (`RESTRICT`). L’API ne propose pas de suppression côté EPITECH. L’unicité d’une inscription évite d’inscrire deux fois le même étudiant à la même séance.

## Horaires

Une activité désigne une **séance concrète**, pas un catalogue de matières. `starts_at` et `ends_at` sont des dates-heures avec fuseau en entrée, normalisées en UTC en base : `2026-10-05T05:00:00.000000Z`. Le format et la précision constants permettent les comparaisons SQL textuelles. Les scripts de démo et l’API appliquent cette normalisation ; ne pas insérer des dates de formats mélangés directement en SQL.

Un instant appartient à `[début, fin[` : début inclus, fin exclue. Un filtre de journée UTC garde toutes les séances qui la chevauchent, y compris celles commencées la veille. Index sur `(room_id, starts_at)` et `(starts_at, ends_at)` pour les filtres habituels ; index sur `registrations.activity_id`. La contrainte unique `(student_id, activity_id)` couvre déjà les recherches par étudiant.

## Identifiants et migrations

Les identifiants sont générés par SQLite. `AUTOINCREMENT` empêche qu’un identifiant supprimé soit réattribué au prochain terminal. Les fixtures fixent leurs identifiants pour des exemples reproductibles ; les nouvelles lignes utilisent ensuite le compteur.

Ajouter les changements de schéma dans un nouveau fichier `002_description.sql`, puis `003_...`, etc., **dans la base concernée**. Ne pas modifier une migration déjà appliquée. Les numéros doivent être consécutifs. Chaque migration est exécutée dans une transaction et met à jour `user_version`. Ne pas écrire `BEGIN` / `COMMIT` dans ces fichiers : l’exécuteur s’en charge. Il ne fournit pas de retour arrière automatique ; une base plus récente que le code bloque le démarrage.

`seed_history(name)` mémorise uniquement que `demo-v1` a été chargé. Les données de démo ne contiennent aucun appel. Chaque base est chargée en une transaction distincte, EPITECH avant Famoco. Une erreur annule la base en cours ; une relance reprend sans doubler celle déjà terminée. Cette procédure n’écrase jamais silencieusement une ligne existante.

## Conservation

En local, sauvegarder les deux fichiers ensemble API arrêtée pour conserver leurs références. Dans Docker, le volume nommé persiste après `docker compose down`. Les tests utilisent uniquement des fichiers temporaires et vérifient aussi les contraintes SQL.

## Appels (base Famoco, partie 3, migration 003)

La migration `002_scans.sql` (badgeage automatique, sans appel explicite) reste dans l'historique car des bases l'ont déjà appliquée ; `003_attendance.sql` **supprime** la table `scans` et crée les deux tables ci-dessous. Garder `scans` aurait fait deux sources de vérité pour la présence. Mise à jour testée depuis une base en version 2 : les terminaux sont conservés, la relance est sans effet.

```mermaid
erDiagram
    FAMOCOS ||--o{ ATTENDANCE_SESSIONS : "a lancé (SET NULL)"
    ATTENDANCE_SESSIONS ||--|{ ATTENDANCE_RECORDS : "contient (CASCADE)"
```

### `attendance_sessions` : un appel = une activité

| Colonne | Rôle |
|---|---|
| `id` | Clé primaire |
| `activity_id` | Activité EPITECH, **`UNIQUE`** : une activité n'a qu'un appel |
| `activity_nom`, `activity_starts_at`, `activity_ends_at` | Copie au démarrage |
| `room_id` | Salle (celle du terminal, identique à celle de l'activité) |
| `famoco_id` | Terminal qui a démarré l'appel ; `ON DELETE SET NULL` |
| `started_at`, `ended_at` | UTC ISO ; `ended_at` rempli à la clôture |
| `status` | `open` ou `closed` ; `CHECK` : `open` ⇔ `ended_at IS NULL` |

Pourquoi une table de sessions plutôt qu'un champ `present` sur l'inscription : les inscriptions appartiennent à EPITECH (base et API d'un autre service, un jour réelle et non modifiable par nous), et une session porte des informations propres à l'appel (terminal, heure de début, heure de fin, état ouvert/terminé) qu'une inscription n'a pas.

Pourquoi `UNIQUE(activity_id)` : dans le modèle EPITECH une activité est **une séance datée** (début et fin précis). Un seul appel par séance rend le démarrage idempotent et permet à deux terminaux de la même salle de travailler sur le même appel. Si un jour une activité couvre plusieurs séances, il faudra retirer cette contrainte et identifier la séance.

### `attendance_records` : un étudiant attendu dans un appel

| Colonne | Rôle |
|---|---|
| `session_id` | Session ; `ON DELETE CASCADE` |
| `student_id`, `student_nom` | Étudiant EPITECH (nom copié) |
| `status` | `pending` (non scanné), `present`, `absent` |
| `scanned_at` | Heure du scan ; `CHECK` : rempli **si et seulement si** `present` |

`UNIQUE(session_id, student_id)` : un étudiant ne peut pas avoir deux lignes, donc pas deux présences.

Les noms et horaires sont copiés : la base Famoco ne lit pas celle d'EPITECH, et un appel terminé doit rester lisible même si l'activité ou l'étudiant est modifié ou supprimé ensuite. Une carte inconnue ou un étudiant non inscrit ne produisent **aucune** ligne.

### Garanties dans la base (triggers)

| Trigger | Empêche |
|---|---|
| `attendance_closed_no_insert` / `_no_update` / `_no_delete` | toute modification des lignes d'un appel terminé |
| `attendance_no_reopen` | de rouvrir ou de changer `ended_at` d'un appel terminé (limité à ces deux colonnes pour que la suppression d'un Famoco, qui passe `famoco_id` à `NULL`, reste possible) |
| `attendance_close_requires_no_pending` | de clôturer un appel qui contient encore des `pending` |

Le code applicatif fait déjà ces contrôles ; les triggers protègent aussi contre une requête SQL manuelle ou un futur bug.

## Jetons des terminaux (004)

`004_device_tokens.sql` ajoute à `famocos` : `device_token_hash` (empreinte SHA-256 hexadécimale du jeton, unique, `NULL` = aucun jeton) et `device_token_issued_at`. Des contraintes `CHECK` imposent le format de l'empreinte et que les deux colonnes soient renseignées ensemble. Le jeton en clair n'est jamais stocké. Une base existante migre sans perte : les terminaux existants n'ont simplement pas encore de jeton.

## Journal d'audit et présence (005)

`005_audit_presence.sql` crée `audit_events` (`at`, `action`, `actor`, `target`, `ip`, `request_id`, `details` JSON ≤ 2000 caractères, `prev_hash`, `hash` unique) avec deux triggers qui refusent tout `UPDATE` et tout `DELETE` : la table est en **ajout seul**. Chaque `hash` est le HMAC-SHA256 (clé `AUDIT_KEY`) du `prev_hash` et du contenu ; le premier événement chaîne sur 64 zéros. Elle ajoute aussi à `famocos` : `last_seen_at` et `last_seen_ip` (mis à jour au plus une fois par minute, ou immédiatement si l'IP change).

## Retard, hors ligne et corrections (006)

- `attendance_records.late_minutes` : minutes depuis le début de l'activité, seulement au-delà de `LATE_AFTER_MINUTES` (sinon `NULL`). `offline` : 1 si la carte a été lue hors ligne et transmise plus tard.
- `attendance_corrections` : corrections d'un appel **terminé**, en **ajout seul** (`id, session_id, student_id, status ∈ {present, absent, justified}, reason, author, created_at`). Clé étrangère vers `attendance_records(session_id, student_id)`. Triggers : pas d'`UPDATE`, pas de `DELETE`, pas d'insertion sur un appel ouvert. Les lignes de `attendance_records` d'un appel terminé restent figées (triggers de 003) : on corrige **par-dessus**.
- Vue `attendance_effective` : chaque ligne de l'appel avec son statut effectif (la correction la plus récente fait foi ; `justified` → statut `absent` + `justified = 1`). Toutes les lectures (détail, direct, statistiques, CSV) passent par cette vue.

## Alertes d'absences (007)

`absence_alerts` : une ligne par alerte décidée (`student_id`, `student_nom`, `absences` au moment de la décision, `window_start`, `triggered_by`, `created_at`), puis son envoi (`status` pending / sent / failed / skipped, `attempts`, `sent_at`, `error`). **Pas d'adresse e-mail** : elle est lue chez EPITECH au moment de l'envoi. Côté EPITECH fictif, la migration 002 ajoute `students.email` (facultatif).

## Encadrants, sortie, santé du parc (008)

- `supervisors` : `nom`, `card_hash` (HMAC-SHA256 du badge avec `AUDIT_KEY`, unique), `card_hint` (4 derniers caractères), `created_at`, `active`. Trigger : pas de `DELETE` (désactivation seulement, l'encadrant reste cité par les appels figés).
- `attendance_sessions.opened_by_supervisor`, `closed_by_supervisor` → `supervisors(id)`.
- `attendance_records.method` (`card` / `manual`), `manual_by`, `left_at`, `early_leave_minutes`.
- `activity_options(activity_id, exit_scan, updated_at, updated_by)` : options Famoco d'une activité EPITECH.
- `famocos.battery_percent`, `charging`, `nfc_enabled`, `app_version`, `health_at` : dernier heartbeat.
- La vue `attendance_effective` est recréée avec `method`, `left_at`, `early_leave_minutes` (renseignés seulement pour un présent effectif).

## Fermeture automatique et récap du parc (009)

- `attendance_sessions.auto_closed` : 1 si l'appel a été terminé par le serveur (appel oublié). Écrit dans la même mise à jour que la clôture.
- `fleet_reports` (recréée en **010**, le récap n'étant plus envoyé par e-mail) : un récap publié par ligne (`week` ISO, `period_start`, `period_end`, `created_at`, `trigger` schedule / manual, `created_by`, `issues`, `title`, `body` texte, `data` JSON affiché par le tableau de bord). Index unique partiel sur `week` pour les publications automatiques : jamais deux récaps automatiques la même semaine.

## QR-code de démarrage (011, v6)

- `start_invitations` : une ligne par activité (UNIQUE `activity_id`) : salle, nom et horaires copiés, `token_hash` (SHA-256 du jeton, jamais le jeton), `recipient_hint` (adresse masquée, jamais l'adresse), `status` (`pending`, `sent`, `failed`, `skipped`, `confirmed`), `attempts`, `sent_at`, `confirmed_at`, `confirmed_ip`, `error`. Triggers : une invitation confirmée est figée ; aucune suppression.
- `attendance_sessions.qr_confirmed_at` : heure du lancement par le responsable (copiée à l'ouverture de l'appel).
- EPITECH fictif (003) : `activities.responsable_email` (facultatif), adresses de démo en `.example`.

