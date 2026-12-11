# Sécurité

Ce que fait l'API pour se protéger, comment la configurer, et ce qui reste à la charge du déploiement.

> **v6** : audit de tout le projet et corrections (terminal, minimisation, polices, proxy…) : [AUDIT_SECURITE.md](AUDIT_SECURITE.md). Sécurité du QR-code de démarrage : [QR_DEMARRAGE.md](QR_DEMARRAGE.md#sécurité-du-mécanisme).

## En bref

| Menace | Protection |
|---|---|
| Lecture des présences / noms d'étudiants par n'importe qui sur le réseau | Toute route métier exige une authentification (401 sinon). Seuls `/health`, les fichiers de l'admin et `/admin/config.json` sont publics, et ils ne contiennent aucune donnée. |
| Un terminal volé ou compromis | Jeton **propre à chaque terminal**, révocable en un clic sans toucher aux autres. Le terminal ne voit que lui-même et les appels de **sa salle**. |
| Fuite de la base Famoco | Seule l'**empreinte SHA-256** des jetons est stockée : aucun jeton réutilisable dans la base. |
| Démarrage avec une configuration faible | Les services **refusent de démarrer** sans clé d'administration (≥ 32 caractères), avec `CORS_ORIGINS=*`, ou si une même clé sert à deux usages. |
| Devinette de clés / jetons | Secrets de 256 bits aléatoires, comparaison en temps constant ; après 20 échecs en 5 min depuis une IP, ses tentatives **fausses** reçoivent 429. Un secret valide passe toujours : un tiers derrière le même NAT que les terminaux ne peut pas les mettre hors service. |
| Saturation par un terminal | 120 scans / minute / terminal au maximum (429 au-delà). |
| Corps de requête énormes | Refus au-delà de **64 Kio** (413), même en transfert par morceaux. |
| Injection SQL | Requêtes paramétrées partout ; noms de tables et de colonnes jamais issus de la requête (déjà le cas, couvert par un test). |
| Injection dans les journaux / l'admin | Caractères de contrôle refusés dans les noms et numéros de carte (422) et échappés dans les lignes d'audit ; l'admin échappe tout le HTML ; CSP stricte sans script en ligne. |
| Clickjacking, sniffing, mise en cache de données personnelles | `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` sur toute l'API. |
| Fuite d'informations internes | Erreurs 500 génériques (« Erreur interne du serveur »), avec les mêmes en-têtes de sécurité ; pas d'en-tête `Server` ; erreurs SQL jamais renvoyées ; `/health` public sans détail de configuration, vérification d'EPITECH mise en cache 10 s. |
| Compromission du serveur Famoco → écriture chez EPITECH | Famoco utilise une clé EPITECH **en lecture seule** : il ne peut rien modifier côté EPITECH. |
| Conteneur compromis | Utilisateur non root, système de fichiers en lecture seule, `cap_drop: ALL`, `no-new-privileges`. |
| Effacer ses traces | Journal d'audit **en base, en ajout seul** (triggers SQL) et **chaîné par HMAC-SHA256** (`AUDIT_KEY`) : toute modification, suppression ou insertion au milieu est détectée par `GET /audit-events/verify`, même par quelqu'un qui a la base en écriture mais pas la clé. |
| Jeton de terminal copié sur un autre appareil | Chaque terminal a un « vu à » et une dernière IP ; un changement d'IP est inscrit au journal (`device.ip_changed`), au plus un par terminal et par minute pour qu'un jeton alterné entre deux machines ne remplisse pas le journal. |
| Trop de privilèges pour consulter | Rôle **auditeur** : lit tout (appels, exports, statistiques, journal), ne modifie rien. |
| Fuite de données via la documentation | Swagger **auto-hébergé** : aucun CDN ni police externe, CSP `script-src 'self'; connect-src 'self'` sans script en ligne. Les secrets saisis dans *Authorize* restent dans l'onglet (`sessionStorage`). |
| Déni de service par flux en direct | Flux `/events` bornés en durée (15 min), 3 par appelant et 50 au total (429 au-delà), place libérée même si le client coupe brutalement ; la boucle ne lit que la base locale (jamais EPITECH). |
| Terminal révoqué pendant un direct | Le jeton et la salle sont revérifiés à chaque tour : révocation, renouvellement ou déplacement coupent le flux (`revoked`) en une seconde. |
| Export Excel piégé (injection de formule) | Toute cellule CSV commençant par `=`, `+`, `-`, `@`, tabulation… est préfixée d'une apostrophe. Chaque export est audité. |
| Diagnostic d'un incident | `X-Request-ID` (généré par le serveur, donc unique dans le journal) sur chaque réponse, rappelé dans chaque erreur (`application/problem+json`) et chaque ligne d'audit. |

## Rôles et périmètres (service Famoco)

Trois types d'appelants :

- **Administration** — clé d'API (`ADMIN_API_KEYS`), en-tête `Authorization: Bearer <clé>`. Gère le parc et lit les appels. **Ne peut pas** démarrer, scanner ou terminer un appel : ces actions sont réservées aux terminaux, pour que chaque présence soit attribuable à un appareil.
- **Auditeur** — clé `AUDITOR_API_KEYS`, même en-tête. Lit tout ce que lit l'admin (dont exports, statistiques et journal d'audit) ; toute écriture répond 403 « lecture seule ». Dans l'admin web, les boutons de modification disparaissent.
- **Terminal** — jeton `fmc_<id>_<secret>` émis pour un Famoco précis, en-tête `X-Device-Token` (ce qu'envoie déjà l'application Android) ou `Authorization: Bearer`.

| Route | Admin | Auditeur | Terminal |
|---|---|---|---|
| `GET /me` | ✅ | ✅ | ✅ |
| `GET /famocos` | ✅ | ✅ | ❌ 403 |
| `POST /famocos`, `PUT/DELETE /famocos/{id}` | ✅ | ❌ 403 | ❌ 403 |
| `POST/DELETE /famocos/{id}/device-token` | ✅ | ❌ 403 | ❌ 403 |
| `GET /famocos/{id}`, `GET /famocos/{id}/activities` | ✅ | ✅ | son propre `id` seulement (403 sinon) |
| `POST /attendance-sessions`, `POST /famocos/{id}/auto-connect` | ❌ 403 | ❌ 403 | pour lui-même (`famoco_id` = le sien) |
| `GET /attendance-sessions`, `…/{id}`, `…/{id}/events` | ✅ tout | ✅ tout | appels de sa salle ; les autres « n'existent pas » (404) |
| `GET /attendance-sessions/{id}/export.csv` | ✅ | ✅ | ❌ 403 |
| `POST /attendance-sessions/{id}/scan`, `…/close` | ❌ 403 | ❌ 403 | appels de sa salle (scan : débit limité) |
| `GET /stats/overview`, `/audit-events`, `/audit-events/verify` | ✅ | ✅ | ❌ 403 |
| `GET /health`, `/admin/*`, `/docs` | public | public | public |

Démarrer l'appel d'une activité d'une autre salle donne toujours la même réponse 409, qu'un appel y existe ou non : un terminal n'apprend rien des autres salles.

Le périmètre suit la salle **actuelle** du terminal : déplacer un Famoco dans une autre salle lui retire immédiatement l'accès aux appels de l'ancienne. Deux terminaux de la même salle partagent l'appel en cours (reprise si l'un tombe en panne).

`tests/test_security.py::test_openapi_lists_no_unprotected_business_route` échoue si quelqu'un ajoute une route sans authentification.

## Tester avec Swagger

1. `python3 scripts/init_env.py && docker compose up --build`, puis ouvrir **http://localhost:8000/docs** (Famoco) ou **http://localhost:8001/docs** (EPITECH fictif).
2. **Authorize** (cadenas en haut à droite) → champ **Bearer** : coller `ADMIN_API_KEY` du `.env` → *Authorize* → *Close*. Toutes les routes d'administration et de lecture répondent.
3. Pour jouer un terminal : `POST /famocos/{famoco_id}/device-token` (*Try it out*, `famoco_id` = 1, *Execute*), copier `token` de la réponse, puis **Authorize** → champ **DeviceToken** : coller ce jeton. `POST /attendance-sessions`, `…/scan` et `…/close` répondent alors.
4. Les deux cadenas peuvent rester remplis : chaque route déclare le secret qu'elle attend et Swagger n'envoie que celui-là. Sur les lectures communes (`GET /famocos/{id}`, `GET /attendance-sessions…`), Swagger envoie les deux et c'est le **jeton terminal qui l'emporte** (le moins privilégié) : pour y lire en tant qu'admin, cliquer *Logout* sur DeviceToken.
5. Sur EPITECH fictif (:8001), utiliser la même `ADMIN_API_KEY` (lecture + écriture) ; `EPITECH_API_KEY` y est en lecture seule (403 sur les `POST`).

Le cadenas fermé à côté d'une route signifie qu'elle est protégée ; `/health` n'en a pas. En production, `API_DOCS=false` masque Swagger.

Ce qui est propre à cette page :

- **badge d'identité** (en haut à droite) : il interroge `GET /me` à chaque changement dans *Authorize* et affiche « Admin · lecture et écriture », « Auditeur · lecture seule », « Terminal FAM-001 · A101 » ou « Secret refusé ». Un clic dessus ouvre *Authorize* ;
- **mode clair / sombre / auto** (bouton à côté du badge) ;
- les secrets saisis survivent à un rechargement mais **pas à la fermeture de l'onglet** (`sessionStorage`) ;
- extraits `curl` générés pour chaque requête, durée affichée, filtre par groupe, liens profonds vers une route ;
- flux en direct `GET /attendance-sessions/{id}/events` : mettre `max_seconds` à 5, Swagger n'affiche la réponse qu'à la fin du flux.

## Jetons des terminaux

- **Émettre** : admin web → Famoco → fiche du terminal → *Générer un jeton*, ou `POST /famocos/{id}/device-token`, ou en ligne de commande sur le serveur :
  ```bash
  docker compose exec famoco python -m scripts.device_token issue 1
  ```
  Le jeton est affiché **une seule fois**. Le saisir dans les réglages de l'application du terminal (champ *Jeton*).
- **Renouveler** : même action ; l'ancien jeton cesse immédiatement de fonctionner.
- **Révoquer** (terminal perdu, volé, mis au rebut) : *Révoquer* dans la fiche, `DELETE /famocos/{id}/device-token` ou `python -m scripts.device_token revoke 1`. Supprimer le Famoco révoque aussi son jeton.
- Un Famoco sans jeton est refusé (401) : un nouveau terminal ne fonctionne qu'après émission explicite.

## Clés d'API

| Variable (`.env`) | Utilisée par | Droits |
|---|---|---|
| `ADMIN_API_KEY` | admin web, scripts | Famoco : administration. EPITECH fictif : lecture + écriture (pour gérer le jeu de données depuis l'admin). |
| `EPITECH_API_KEY` | serveur Famoco → EPITECH | EPITECH : **lecture seule** (`GET`) |
| `AUDITOR_API_KEY` | scolarité, contrôle, tableau de bord | Famoco : lecture seule. EPITECH fictif : lecture seule (pour l'admin web). Facultative. |
| `AUDIT_KEY` | serveur Famoco | Signe la chaîne du journal d'audit. **Ne pas la changer** : les événements déjà écrits deviendraient invérifiables. |

Générer `.env` avec des clés aléatoires : `python3 scripts/init_env.py` (n'écrase jamais un `.env` existant, droits `600`). `docker compose` refuse de démarrer si une clé manque.

**Rotation sans coupure** : `ADMIN_API_KEYS` (service Famoco) et `API_KEYS` / `READONLY_API_KEYS` (EPITECH) acceptent plusieurs clés séparées par des virgules. Ajouter la nouvelle, redémarrer, basculer les clients, retirer l'ancienne.

**L'admin n'envoie sa clé à EPITECH que si `EPITECH_PUBLIC_URL` est défini**, ce qui ne doit être le cas qu'avec l'EPITECH **fictif** (qui accepte cette clé). Il n'y a pas de repli sur `EPITECH_API_URL` : avec la vraie API, laisser `EPITECH_PUBLIC_URL` vide ; l'admin gère alors seulement la partie Famoco et la clé ne quitte jamais votre serveur.

Dans l'admin web, la clé est saisie à la connexion et gardée en `sessionStorage` (effacée à la fermeture de l'onglet, jamais dans l'URL ni dans un cookie — donc pas de CSRF possible). *Se déconnecter* l'efface.

Avec la **vraie API EPITECH** : son authentification sera sans doute différente ; l'adapter dans `famoco_api/epitech_client.py` (`HttpEpitechClient._headers`). Demander à EPITECH une clé en lecture seule limitée aux routes listées dans `docs/ARCHITECTURE.md`.

## Journal d'audit

Deux supports, mêmes événements :

- **Base Famoco, table `audit_events`** — consultable via `GET /audit-events` (filtres `action`, `actor`, `target`, `since`) et la page **Sécurité** de l'admin. En ajout seul (triggers SQL contre `UPDATE`/`DELETE`) et chaîné : `hash = HMAC-SHA256(AUDIT_KEY, hash précédent + contenu)`. `GET /audit-events/verify` recalcule toute la chaîne et renvoie le premier événement en défaut. Il renvoie aussi `head`, l'empreinte du dernier événement : la relever régulièrement (supervision, ticket) permet de détecter qu'on a **tronqué la fin** du journal, seul cas que la chaîne ne voit pas toute seule.
- **Sortie d'erreur** — lignes `AUDIT … rid=<X-Request-ID>` (`docker compose logs famoco`). Échecs et blocages en `WARNING`, pratique pour une alerte.

Événements : `auth.failed`, `auth.locked`, `device_token.issued` / `revoked`, `device.ip_changed`, `famoco.created` / `updated` / `deleted`, `session.started` / `closed`, `export.csv`. Identifiants techniques seulement : jamais de secret, de numéro de carte ni de nom d'étudiant. Les échecs d'authentification sont plafonnés **en base** à 10 par IP et 60 au total par minute : une source bruyante ne masque pas les autres, et un réseau de machines ne peut pas remplir le disque ; au-delà, ils restent dans la sortie d'erreur. Les changements d'IP d'un terminal : un par terminal et par minute.

## Checklist de mise en production

1. **HTTPS obligatoire** dès que le service quitte `127.0.0.1` (`FAMOCO_BIND=0.0.0.0`) : sans TLS, clés et jetons circulent en clair sur le Wi-Fi. Mettre un proxy inverse (Caddy, nginx, Traefik) devant Famoco, puis :
   - `HSTS=true` ;
   - `FORWARDED_ALLOW_IPS=<IP du proxy vue depuis le conteneur>` pour que la limitation par IP voie la vraie adresse du client : avec le profil `https` de `compose.yaml`, c'est déjà le cas (Caddy a l'IP fixe `PROXY_IP`, seule crue) ; proxy installé sur l'hôte : passerelle du réseau Docker (souvent `172.17.0.1`). Jamais une plage entière (`172.16.0.0/12`) : tout conteneur ou processus local pourrait usurper une IP ;
   - régler l'URL du serveur des terminaux en `https://…`.
2. `API_DOCS=false` pour masquer `/docs` et `/openapi.json` (Swagger ne charge rien d'externe, mais il décrit l'API).
3. Relever `head` de `GET /audit-events/verify` chaque jour (clé auditeur) et alerter si `valid` passe à `false`.
4. `ALLOWED_HOSTS=<nom du serveur>,<IP>` pour refuser les en-têtes `Host` inattendus (`127.0.0.1` et `localhost` restent acceptés pour la sonde de santé du conteneur).
5. Ne pas déployer `epitech_api` (fictif) ; pointer `EPITECH_API_URL` vers la vraie API, en HTTPS.
6. Sauvegarder le volume `famoco-data` (contient des présences : données personnelles, RGPD) et en restreindre l'accès.
7. Émettre un jeton par terminal, noter quel jeton est sur quel appareil (le numéro `FAM-00X` suffit).
8. Surveiller les lignes `AUDIT WARNING` (échecs d'authentification répétés).
9. `SUPERVISOR_BADGE_REQUIRED=true` et enregistrer les badges de la pédagogie (admin → Encadrants) ; `AUDIT_KEY` définie (elle signe aussi les empreintes des badges : depuis la v6, le serveur refuse de démarrer sans elle).
10. Relancer `pip-audit -r requirements.txt` avant chaque déploiement et reconstruire l'image si une dépendance est corrigée.
11. App terminal en **release** (HTTPS et code d'accès obligatoires) et certificat reconnu par Android 6 **et** par les téléphones du QR-code : voir [AUDIT_SECURITE.md](AUDIT_SECURITE.md#checklist-de-déploiement).

## Limites connues

- L'admin ne peut pas scanner elle-même, mais elle peut émettre le jeton d'un terminal et s'en servir. Cela révoque le jeton du vrai terminal (qui cesse de fonctionner, donc se voit) et laisse une ligne `AUDIT` : c'est détectable, pas impossible.
- Une seule clé d'administration partagée, pas de comptes nominatifs : qui a fait quoi côté admin n'est pas tracé individuellement. Étape suivante si besoin : SSO (OIDC) de l'établissement devant l'admin.
- La limitation de débit est en mémoire, par processus : elle suppose un seul processus (c'est le cas, `--workers 1`, imposé par SQLite) et repart de zéro au redémarrage.
- Le jeton est stocké en clair dans les préférences privées de l'application Android (inaccessibles aux autres applications, mais lisibles sur un appareil rooté). La révocation est la parade. Depuis la v6, il n'est plus jamais réaffiché dans les réglages ni envoyé à une nouvelle adresse.
- ~~L'admin charge ses polices depuis Google Fonts~~ : corrigé en v6 (polices auto-hébergées, CSP sans tiers).

## v3 : scans hors ligne et corrections

- Un terminal peut transmettre une heure de lecture (`scanned_at`). Elle est bornée par le serveur (ouverture de l'appel ≤ heure ≤ maintenant) et ne sert qu'aux appels **de sa salle**, comme un scan normal.
- Après la fin d'un appel, un terminal peut encore ajouter une présence, seulement si la carte a été lue **avant** la fin (tolérance 2 min) et dans les `OFFLINE_GRACE_HOURS` (24 h ; `0` pour l'interdire). Elle devient une correction signée `famoco:<id>`, visible dans la fiche, dans l'historique et dans le journal d'audit (`attendance.corrected`, `offline: true`). Un terminal volé peut donc antidater des présences dans cette fenêtre : révoquer son jeton comme pour tout terminal perdu.
- Les corrections manuelles sont réservées à l'**admin** (403 pour l'auditeur et les terminaux). Table en ajout seul (triggers) ; le motif, potentiellement médical, n'est pas recopié dans le journal d'audit et n'apparaît que dans la fiche, l'historique et l'export CSV.

## Alertes d'absences (e-mail)

- Le serveur SMTP est utilisé en **STARTTLS** (587) ou **SSL** (465) avec vérification du certificat ; `SMTP_SECURITY=none` n'est fait que pour un serveur de test local (avertissement au démarrage). `SMTP_PASSWORD` se range avec les autres secrets (`.env`, jamais dans le dépôt).
- L'adresse de l'étudiant n'est **pas stockée** par Famoco : elle est lue chez EPITECH au moment de l'envoi. Elle n'apparaît ni dans le journal d'audit (`absence_alert.created` / `sent` / `failed`, cible `alert:<id>`), ni dans le champ `error` (masquée).
- Les e-mails ne contiennent que le nom, le nombre et la liste des absences ; aucun lien, aucune pièce jointe. Pas d'injection d'en-tête possible : objet fixe, adresses validées, construction par `email.message`.
- Un seul envoi à la fois (verrou) : une alerte n'est jamais envoyée deux fois. Le service tourne avec **un seul worker** (`--workers 1`, déjà le cas) ; avec plusieurs processus, il faudrait un verrou en base.

## Revue de sécurité (v4)

| Contrôle | Résultat |
|---|---|
| Toutes les routes de l'OpenAPI appelées sans secret (`test_every_documented_route_rejects_anonymous_callers`) | 401 partout sauf `/health`, même avec un corps invalide (l'authentification passe avant la validation) |
| Schéma déclaré par route (Swagger n'envoie que le bon secret) | nouvelles routes testées : terminal (`manual`, `exit-scan`, `heartbeat`), admin (`supervisors`, `activity-options`, `absence-alerts/dispatch`), staff (`fleet/health`) |
| Périmètre des terminaux | `manual` et `exit-scan` limités à la salle du terminal (404 hors salle), `heartbeat` à lui-même (403) |
| Badges encadrants | jamais stockés ni journalisés en clair (HMAC-SHA256 + 4 caractères), comparaison en temps constant, 5 refus / 5 min / terminal puis 429, désactivation immédiate |
| Analyse statique (Bandit 1.9) | aucune alerte « High » ; les « Medium » sont des requêtes SQL construites avec des noms de colonnes **fixés dans le code** et des valeurs paramétrées (faux positifs vérifiés un par un) ; seul vrai point : la liste blanche des tables reposait sur `assert` (supprimé par `python -O`) → remplacée par une vérification explicite |
| Dépendances (pip-audit) | **PYSEC-2026-4320** sur `certifi 2026.7.22` (racines emSign compromises) → `certifi 2026.10.19` ; plus aucune vulnérabilité connue |
| Entrées | badges, versions, motifs : longueur bornée, caractères de contrôle refusés ; batterie 0-100 |
| Transport | profil `https` (Caddy) : certificat automatique, HSTS, 1 Mo max par requête ; voir ci-dessous |

### HTTPS avec le profil Caddy

```bash
# .env : DOMAIN=famoco.campus.example  HSTS=true  ALLOWED_HOSTS=famoco.campus.example  PUBLIC_URL=https://famoco.campus.example
#        (FORWARDED_ALLOW_IPS vaut déjà l'IP fixe de Caddy, PROXY_IP)
docker compose --profile https up -d --build
```

Famoco reste lié à `127.0.0.1` (`FAMOCO_BIND`) : seuls Caddy (ports 80/443) et la machine elle-même le joignent. Nom public → certificat Let's Encrypt automatique ; nom interne au campus → décommenter `tls internal` dans `docker/Caddyfile` et installer l'autorité de Caddy sur les terminaux (Android 6 / `targetSdk 23` fait confiance aux autorités installées par l'utilisateur). Les terminaux utilisent alors `https://<DOMAIN>`.

### Limites connues (v4)

- Sans `SUPERVISOR_BADGE_REQUIRED`, n'importe qui ayant le terminal en main peut valider une présence sans carte : c'est tracé (`attendance.manual`), pas empêché. D'où la recommandation `true` en production.
- Un badge encadrant copié (UID NFC cloné) fonctionne comme l'original : l'UID n'est pas un secret cryptographique. Parade future : lire un secret dans une application DESFire authentifiée par le SAM du FX200 (voir FAMOCO_APP.md, « Remplacer le lecteur »).
- Le heartbeat est déclaratif : un terminal compromis peut annoncer une batterie fausse. Il ne donne aucun droit.

## v5 : tâches de fond

- La fermeture automatique n'est **pas** une route : elle est faite par le serveur lui-même (acteur `system` dans l'audit). `POST /jobs/run` est réservé à l'admin et ne fait que déclencher le même tour.
- Le récap du parc ne contient aucune donnée d'étudiant (compteurs et état du matériel). Il n'est pas envoyé par e-mail : il est lisible dans l'admin par les rôles admin et auditeur seulement, et seul l'admin peut en publier un.
- Un seul thread de tâches par processus, et un seul processus (`--workers 1`) : pas de double fermeture ni de double envoi ; l'index unique sur `week` protège en plus contre une double publication automatique.
