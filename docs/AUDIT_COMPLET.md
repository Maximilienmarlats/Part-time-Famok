# Audit complet du 19/11/2026

**Périmètre** : tout le dépôt après le passage en v6 : services `famoco_api` et `epitech_api`, code partagé, scripts, admin web, application Android, Docker, documentation. Le correctif `famoco-epitech-v5-vers-v6(1).patch` présent à la racine est **déjà appliqué en entier** (vérifié par `git apply --check -R`) : il ne faut pas le réappliquer.

**Méthode** : lecture du code serveur, de l'admin et des parties sensibles de l'app ; suite de tests existante (250 tests, tous verts au départ) ; sondes de cas limites ; Bandit 1.9.4, pip-audit, ruff ; mesure avant / après de la correction de performance ; parcours de l'admin dans Chrome (sans interface) sur les 11 pages, à trois tailles d'écran, avec le [jeu de données fictif](DONNEES_FICTIVES.md) ; validation de `compose.yaml`.

**En bref.** Le socle reste solide (périmètres, secrets hachés, SQL paramétré, CSP stricte, journal chaîné). L'audit a trouvé un **défaut d'intégrité réel** dans l'ouverture des appels, des **erreurs 500** sur des entrées extrêmes, une **règle d'alerte** trop grossière, un **défaut d'affichage** de l'admin sur les écrans courants, une fuite possible du jeton par **redirection** dans l'app, et une lenteur de l'EPITECH fictif. Tout est corrigé, chaque fois avec un test.

## Constats

| # | Gravité | Constat | Correction |
|---|---|---|---|
| 1 | **Élevée** | **Appel ouvrable n'importe quand.** L'écran de choix du terminal permet d'aller à hier ou à demain, et le serveur acceptait d'ouvrir l'appel de **n'importe quelle activité de la salle**. Hier : la tâche de fond le fermait en moins d'une minute, **tous les inscrits absents** et **e-mails d'alerte** envoyés ; semaine suivante : on pouvait **badger des jours à l'avance**, sans aucun retard compté | ✅ 409 hors de la fenêtre [début − `SCAN_EARLY_MINUTES`, fin[, la même que la connexion automatique et le QR-code. Rejoindre un appel déjà ouvert reste possible (`attendance.py`, `_check_call_window`) |
| 2 | Moyenne | **Erreurs 500 sur entrées extrêmes**, dans les deux services : dates comme « an 1 +05:00 » ou « 9999-12-31 −05:00 » (8 routes : `at`, `from`, `to`, `since`, `scanned_at`, dates d'activité) et entiers au-delà de 2⁶³ (une quinzaine de routes : identifiants, `offset`, filtres) | ✅ **422** : types partagés `UtcDatetime` (2000 à 2099 en UTC), `PositiveId` et `Offset` bornés (`common/api.py`). Sauf l'heure de lecture d'un terminal (`TerminalDatetime`) : jamais refusée, car l'app **jette** un scan hors ligne refusé ; une horloge remise à zéro (1970) aurait fait perdre des présences. Elle est ramenée en UTC sans débordement puis bornée comme avant |
| 3 | Moyenne | **Alertes d'absences** : « rien de nouveau depuis la dernière alerte » était jugé sur le seul **total**. Si une ancienne absence sortait de la fenêtre de 30 jours pendant qu'une nouvelle arrivait, le total ne bougeait pas : **pas d'alerte**, alors qu'une absence était nouvelle | ✅ chaque absence est datée (fin de l'appel ou correction « absent ») et comparée à la dernière alerte (`absence_alerts.py`) |
| 4 | Moyenne | **Admin : bas de la barre latérale coupé** sur les écrans courants (1366×768, 1440×900) depuis que le menu compte 11 entrées ; sur un petit téléphone, les **dernières entrées du menu étaient inaccessibles** (barre fixe sans défilement) | ✅ la barre défile, la note décorative disparaît sur les écrans peu hauts (`admin/styles.css`) ; vérifié à 1366×768 et 390×667 |
| 5 | Faible | **App Android : redirections suivies.** `HttpURLConnection` renvoie l'en-tête `X-Device-Token` à l'hôte de redirection (contrairement à `Authorization`) : un portail captif Wi-Fi ou une adresse mal saisie (build debug en `http://`) pouvait recevoir le jeton du terminal | ✅ redirections refusées, message « Le serveur redirige vers une autre adresse » (`ApiClient.java`, `ErrorMessages.java`) ; test JVM ajouté |
| 6 | Faible | **Adaptateur EPITECH** : les dates n'étaient pas normalisées alors que Famoco les compare **en texte** en SQL (une vraie API en `+04:00` aurait faussé « appels récents » et statistiques sans erreur visible) ; une réponse non JSON ou incomplète donnait une 500 au lieu d'une 502 | ✅ dates ramenées au format de la base (UTC, `Z`) ; toute réponse mal formée → 502 (`epitech_client.py`) |
| 7 | Faible (performance) | **EPITECH fictif, liste des inscriptions** : trois lectures SQL de plus **par ligne**. 2 106 inscriptions : **510 ms**, relues par l'admin toutes les 30 s | ✅ une seule requête jointe : **37 ms** (× 14), même contenu (`epitech_api/repository.py`, `service.py`) |
| 8 | Info | Le journal d'audit prenait toujours l'heure réelle : impossible de produire un historique daté (jeu fictif) | ✅ horloge injectable facultative (`AuditLog(..., clock=)`) ; comportement du serveur inchangé |

## Ajouts

- **Jeu de données fictif réaliste** : `scripts/fake_data.py`, guide [DONNEES_FICTIVES.md](DONNEES_FICTIVES.md). Il passe par l'API EPITECH et par le **code du service Famoco** avec une horloge simulée : les données respectent les mêmes règles qu'un vrai terminal et le journal d'audit reste **vérifiable**.
- **Tests** : 250 → **286** ; `tests/test_audit_fixes.py` (33 tests, un ou plusieurs par constat) et `tests/test_fake_data.py` (3 tests, jeu fictif rejoué de bout en bout à date fixe). Test JVM `redirectIsRefusedAndTokenNeverLeavesTheServer` dans `ApiClientErrorsTest`.
- Deux tests existants ouvraient l'appel de « Projet Web » (11:00) à 09:30, exactement le cas désormais refusé : leur horloge simulée est placée dans la fenêtre de l'activité.

## Vérifié, rien à corriger

- **Bandit** : 18 « Medium » (B608) et 3 « Low » (B105), tous des faux positifs revus un par un (noms SQL tirés de listes blanches ou fixés dans le code, exemples de documentation). **pip-audit** : aucune vulnérabilité connue. **ruff** : rien dans le nouveau code (les lignes longues sont le style d'origine du projet).
- **Admin** : toutes les données insérées dans le HTML passent par `escape()` ou `textContent` ; aucune erreur console ni réponse HTTP en erreur sur les 11 pages ; suivi en direct (SSE) fonctionnel sur un appel ouvert.
- **Direct (SSE)** : la place réservée est libérée même si le client coupe (uvicorn annonce ASGI 2.3 : la tâche de fond de la réponse s'exécute).
- `docker compose config` : valide, profil `https` compris.

## Non vérifié ici, et décisions toujours ouvertes

- **Tests JVM de l'app et build de l'APK** : ni JDK ni SDK Android sur la machine de l'audit. Les fichiers Java modifiés ont été validés **syntaxiquement** (analyseur javalang), pas compilés. À lancer : `sudo apt install default-jdk junit4 libandroid-json-org-java`, puis `famoco_app/tools/run_jvm_tests.sh` (et `build_apk.sh debug` avec le SDK Android 23).
- **Images Docker** non reconstruites (démon Docker arrêté sur la machine) : validation statique seulement. Le script de données fictives est bien copié dans l'image Famoco (`COPY scripts`).
- Les constats 11 à 17 de l'[audit de sécurité v6](AUDIT_SECURITE.md) restent des **décisions de déploiement** : certificat accepté par Android 6, `SUPERVISOR_BADGE_REQUIRED=true` en production, durée de conservation (RGPD), comptes nominatifs, cartes copiables.
