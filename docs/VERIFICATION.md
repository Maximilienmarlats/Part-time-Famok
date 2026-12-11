# Vérifications de livraison

Exécutées le 24 septembre 2026 avec Python 3.12.14 et les dépendances figées livrées.

| Vérification | Résultat |
|---|---|
| Tests `python -m pytest` | 26 tests réussis |
| Imports et syntaxe | Application importée par les tests ; tous les fichiers Python analysés sans erreur |
| Dépendances `python -m pip check` | Aucun conflit |
| Schémas SQLite | Migrations v1, `integrity_check`, clés étrangères et contraintes d’unicité vérifiés |
| Relations interbases | Validation des salles à l’écriture ; Famoco orphelin détecté à la lecture |
| Initialisation autonome | `python -m scripts.init_db --seed` exécuté avec succès |
| Démarrage réel Uvicorn | Serveur HTTP démarré, `/health` puis 11 autres routes consultées avec succès |
| Contrat API | OpenAPI et page `/docs` accessibles |
| Redémarrage | Changements conservés ; pas de double chargement ni de recréation des Famoco supprimés |
| Filtres | Carte, étudiant, salle, jour UTC, instant avec décalage, début inclus et fin exclue |
| Base vide | Démarrage sans données fictives vérifié |
| Docker | Dockerfile et Compose fournis ; exécution non vérifiée, moteur Docker absent de l’environnement |

Un avertissement de dépréciation provient de Starlette 1.7.0 : son client de test accepte encore HTTPX mais recommande désormais HTTPX2. Les 26 tests passent avec les versions figées. Cet avertissement n’affecte pas le serveur ; il n’a pas été masqué.

Les tests utilisent des répertoires temporaires. Aucun fichier SQLite de test, cache Python, environnement virtuel ou log temporaire n’est inclus dans l’archive. La vérification de `/docs` porte sur sa réponse HTTP ; le chargement visuel des ressources Swagger par un navigateur n’a pas été testé.

## Interface administrative ajoutée

- 27 tests Python réussis après intégration, dont le service des assets sur `/admin/` et la redirection depuis `/`.
- Syntaxe JavaScript vérifiée avec Node.
- Parcours vérifiés avec un DOM de test : six vues, recherche par carte, création/modification/suppression de Famoco, ouverture d’une fiche, filtre de date, rejet d’un doublon de carte.
- Le contrôle DOM ne remplace pas un contrôle visuel dans un navigateur. Pas de validation visuelle navigateur réalisée dans cet environnement.
- Le lancement Docker reste non exécuté ; le dossier `admin/` est copié explicitement dans l’image par le Dockerfile.

## Séparation en deux services (Famoco / EPITECH fictif)

- `python -m pytest` : **36 tests réussis**, dont la séparation des imports (`test_separation.py`), EPITECH injoignable (503), un faux client EPITECH respectant le contrat, et le CORS.
- Démarrage réel de deux processus Uvicorn (:8001 EPITECH, :8000 Famoco) : `/health`, lecture et création de Famoco via HTTP, préflight CORS ; arrêt d'EPITECH → Famoco répond 503.
- Admin chargée dans Chromium headless : données des deux services affichées, aucune erreur hors polices Google (réseau bloqué dans l'environnement de test).
- `python -m scripts.init_db --seed` : les deux bases créées dans des fichiers séparés.
- Docker Compose (deux services, deux volumes) : non exécuté, moteur Docker absent de l'environnement.

## Planning, appel (partie 3) et app terminal

Exécuté dans l'environnement de développement (Linux, Python 3.12, OpenJDK 21) :

- `python -m pytest` : **60 tests réussis**, dont 24 sur l'appel (`tests/test_attendance.py`) : carte valide → présent ; carte inconnue → refus sans création d'étudiant ; non inscrit → refus ; deux scans identiques → une présence ; 8 scans simultanés de la même carte → une présence ; inscription tardive ; clôture → non scannés absents ; clôture avec inscrits ajoutés pendant l'appel ; scan après clôture → refus ; double clôture → résultat identique ; clôture impossible et rien de modifié si EPITECH est injoignable ; triggers SQL (appel terminé figé, pas de clôture avec des `pending`) ; démarrage idempotent et partagé entre deux terminaux ; activité d'une autre salle ; jeton terminal ; filtres ; suppression d'un Famoco.
- Migration d'une base Famoco existante en version 2 (avec `scans`) vers la version 3 : terminaux conservés, `integrity_check` OK, relance sans effet.
- Serveurs réels (Uvicorn :8001 et :8000) : scénario complet par HTTP, puis page **Appels** de l'admin et détail d'un appel dans Chromium headless, sans erreur JavaScript.
- App Android, **APK construits** avec `famoco_app/tools/build_apk.sh` (aapt, javac contre `android-23.jar`, dx, zipalign, apksigner) :
  - debug : `fr.epitech.famoco.presence.debug`, `sdkVersion 23`, `targetSdkVersion 23`, signature vérifiée ; aucun avertissement de compilation ;
  - release : compilé, non signé (pas de keystore d'équipe ici) ; `classes.dex` ne contient ni `MockCardReader`, ni « SIMULER LE SCAN », ni `10.0.2.2`.
- `famoco_app/tools/run_jvm_tests.sh http://localhost:8000` : **30 tests JUnit réussis** (dates/fuseaux, anti-rebond, sélection d'activité, JSON, messages d'erreur : 401, 503, JSON invalide, champ manquant, délai dépassé, serveur injoignable, URL invalide ; lecteur simulé), dont un **appel complet** joué avec `MockCardReader` et le vrai `ApiClient` contre l'API : accepted, already_scanned, not_registered, unknown_card, clôture 1 présent / 1 absent, scan après clôture refusé, double clôture identique. L'org.json utilisé est l'implémentation Android.
- Recherche de secrets : aucun IMEI, jeton ou mot de passe dans le dépôt ; `.env`, bases, `famoco_app/build/` (APK, clé debug locale) ignorés par Git.

**Non vérifié** : Docker Compose (moteur absent) ; build Gradle / Android Studio (dépôts Google Maven inaccessibles ici, d'où le script sans Gradle) ; exécution de l'APK sur émulateur ou sur **FX200** ; lecture de vraies cartes étudiantes.

## Sécurité

Exécuté dans l'environnement de développement (Linux, Python 3.13, Chromium headless, OpenJDK) :

- `python -m pytest` : **112 tests réussis**, dont 53 dans `tests/test_security.py` : chaque route protégée renvoie 401 sans secret ; garde-fou OpenAPI (une route ajoutée sans sécurité fait échouer le test) ; mauvaises clés, clé tronquée, schéma `Basic`, clé admin passée comme jeton terminal ; rotation des clés ; jeton affiché une fois et seule son empreinte stockée ; terminal limité à lui-même et à sa salle (404 sur les appels d'une autre salle, liste filtrée) ; déplacement d'un terminal ; renouvellement, révocation, suppression ; jetons forgés ; deux secrets différents dans une requête ; blocage des tentatives fausses après échecs répétés sans bloquer les secrets valides ; démarrage d'un appel d'une autre salle sans aucune fuite (vérifié aussi en retirant le correctif : le test échoue) ; `ALLOWED_HOSTS` compatible avec la sonde ; admin sans URL EPITECH implicite ; en-têtes sur les 500 ; journal d'audit échappé et sans secret ; `.env` créé en 600 sans écrasement ; `/health` mis en cache ; débit de scan par terminal ; en-têtes de sécurité et CSP ; HSTS ; docs désactivables ; corps > 64 Kio (annoncé et en flux) ; caractères de contrôle ; erreur 500 sans fuite ; refus de démarrer sans clé solide ; EPITECH : clé obligatoire, lecture seule, CORS ; mauvaise clé EPITECH → 502 explicite.
- Serveurs réels (Uvicorn :8001 et :8000) avec les clés de `.env` : 401 anonyme, 200 admin, 403 clé lecture seule en écriture, jeton terminal → activités, démarrage, scan, clôture ; 403 sur un autre Famoco ; 413 sur 100 Ko ; en-têtes présents, pas d'en-tête `Server` ; lignes `AUDIT` dans le journal ; refus de démarrer sans `ADMIN_API_KEYS`.
- Admin dans Chromium headless : écran de connexion avant toute donnée, mauvaise clé refusée, connexion, rechargement sans redemander la clé, génération d'un jeton utilisable aussitôt par un terminal, création d'une salle EPITECH (CORS + `Authorization`), déconnexion qui efface la clé ; **aucune violation CSP**.
- `famoco_app/tools/run_jvm_tests.sh http://localhost:8000 <jeton>` : **30 tests JUnit réussis**, appel complet authentifié ; sans jeton, l'app reçoit « Terminal non autorisé ».
- Relecture de sécurité indépendante (agent séparé n'ayant pas écrit le code) : 1 faille haute (lecture d'un appel d'une autre salle via le démarrage), 3 moyennes, quelques faibles ; **toutes corrigées** et couvertes par un test.
- Swagger UI (Chromium headless, ressources Swagger servies localement) : 401 sans autorisation, 200 après *Authorize* avec la clé admin ; avec les deux cadenas remplis, les routes admin ne reçoivent que la clé admin et les lectures communes sont servies avec le jeton terminal.

## Version 2 (Swagger thémé, rôle auditeur, audit chaîné, direct, export, statistiques)

- `python -m pytest` : **149 tests réussis**, dont 37 dans `tests/test_features.py` : `/me` pour chaque rôle ; auditeur qui lit tout et dont les 8 écritures répondent 403 ; validation des nouvelles clés ; `X-Request-ID` (généré par le serveur, valeur client renvoyée à part, valeur piégée ignorée) ; erreurs RFC 9457 (401, 404, 413, 422 sans renvoyer la saisie) ; événements d'audit sans secret ni numéro de carte ; journal en ajout seul (triggers) ; altération détectée après suppression des triggers ; chaîne impossible à recalculer sans `AUDIT_KEY` ; plafonds en base (10 échecs par IP, 60 au total, 1 changement d'IP par terminal et par minute) ; présence et changement d'IP d'un terminal ; export CSV (BOM, `;`, formule `=HYPERLINK` neutralisée, refus au terminal) ; statistiques (taux, appel ouvert, étudiants à risque, fenêtre invalide) ; direct (`snapshot`, `scan`, `closed`, `timeout`, `revoked` à la révocation ou au déplacement, 404 hors de la salle, 429 au-delà de 3 flux, places libérées, boucle sans appel à EPITECH) ; Swagger sans script en ligne ni ressource externe, CSP stricte, désactivable ; `init_env.py` qui complète un `.env` de la v1 sans toucher aux clés existantes.
- **Tests sabotés volontairement** pour vérifier qu'ils détectent une régression : neutralisation CSV retirée (5 échecs), HMAC retiré (1 échec), périmètre du direct retiré (1 échec), revalidation du terminal retirée (2 échecs).
- Serveurs réels : flux SSE avec `curl` ; 6 coupures brutales puis un nouveau flux accepté ; 4ᵉ flux simultané refusé (429) puis accepté une fois les autres terminés.
- Chromium headless : Swagger Famoco et EPITECH en clair et en sombre, ordinateur et mobile (390 px, aucun débordement), **aucune violation CSP ni requête externe** ; badge d'identité « Admin · lecture et écriture », « Terminal FAM-003 · A102 », « Clé acceptée » ; admin : page Sécurité (journal intact, terminal en ligne), fiche d'appel mise à jour en direct au scan, export CSV téléchargé, fin d'appel détectée, auditeur en lecture seule (aucun bouton de modification).
- `famoco_app/tools/run_jvm_tests.sh http://localhost:8000 <jeton>` : **30 tests JUnit réussis** (l'app lit toujours `detail` dans les erreurs).
- Seconde relecture indépendante (agent séparé) : 1 faille haute (flux en direct qui survivait à la révocation d'un terminal), 3 moyennes (journal gonflable par alternance d'IP, appels EPITECH à chaque tour du direct, mise à jour v1 bloquée sans `AUDIT_KEY`), 4 faibles ; **toutes corrigées** et couvertes par un test.

## Connexion automatique à l'activité de la salle

- `python -m pytest` : 159 tests réussis (avant la v3), dont 10 dans `tests/test_auto_connect.py` : rien à 16 min (heure de connexion annoncée), connexion à exactement 15 min (201, audit `auto: true`), pas de bascule tant que l'activité en cours n'est pas finie, passage à la suivante après clôture, appel oublié d'une activité finie qui ne bloque pas, second terminal de la salle qui rejoint le même appel, appel terminé jamais rouvert, reprise en pleine activité après redémarrage, périmètre (sa salle, lui-même, pas l'admin, pas d'anonyme), fenêtre réglée par `SCAN_EARLY_MINUTES`. Fenêtre de 15 min retirée volontairement : 3 tests échouent.
- App : **APK debug construit** (`tools/build_apk.sh debug`, Android 6) avec les écrans modifiés ; `run_jvm_tests.sh http://localhost:8000 <jeton>` : **34 tests JUnit réussis** (lecture des trois formes de réponse, appel réel de la route).
- Serveurs réels, heure courante : activité dans 40 min → `none` avec connexion annoncée 15 min avant ; activité dans 10 min → `started` (201) ; nouvel appel → `already_in_session` ; second terminal de la salle → `joined`, même appel.

## Version 3 (retard, hors ligne, justification d'absence)

- `python -m pytest` : **171 tests réussis**, dont 12 dans `tests/test_v3_features.py` : retard à la limite exacte (10 min = à l'heure) et au-delà, seuil réglable, réglages validés au démarrage ; scan hors ligne qui garde l'heure de lecture, heure bornée (terminal en avance / en retard), carte lue avant la fin transmise après la clôture → correction `famoco:1` + audit, refus si lue après la fin ou délai de grâce dépassé ; justification (409 pendant l'appel, compteurs, taux de présence neutre), corrections en chaîne où la dernière fait foi, triggers d'ajout seul, motif absent du journal, droits (auditeur et terminal : 403), export CSV. Les tests existants n'ont changé que pour les nouveaux compteurs (`late`, `justified`) et la migration 6.
- Tests JVM de l'app : **41 réussis** (`tools/run_jvm_tests.sh http://localhost:8010 <jeton>` sur bases neuves), dont `OfflineQueueTest` (dédoublonnage, borne, sérialisation, stockage abîmé, erreurs à garder) et `OfflineFlowTest` contre l'API réelle (réseau coupé → rien perdu ; clôture par un autre terminal ; retour du réseau → présence ajoutée, carte inconnue refusée).
- `RollCallActivity`, `BaseActivity` et `OfflineStore` compilés avec des signatures Android minimales (pas de SDK Android dans l'environnement de vérification) : à recompiler avec `tools/build_apk.sh` ou Android Studio avant installation, puis à essayer sur FX200 (mode avion pendant un appel).
- Admin : fiche d'appel vérifiée dans Chromium (badges Retard / Hors ligne / Absent justifié, correction « présent » enregistrée et affichée).

## Alertes d'absences par e-mail

- `python -m pytest` : **187 tests réussis**, dont 16 dans `tests/test_absence_alerts.py` : 3ᵉ absence non justifiée → un e-mail (destinataire, Reply-To, liste datée à l'heure de La Réunion, audit sans adresse) ; pas de second e-mail avant 7 jours, nouvel e-mail ensuite ; absences justifiées non comptées ; correction « absent » qui déclenche ; absences sorties de la fenêtre ; panne SMTP enregistrée (adresse masquée) puis relance admin (auditeur : 403) sans doublon ; étudiant sans adresse ; sans SMTP (alerte visible + aperçu) ; seuil 0 ; réglages validés ; `SmtpMailer` (STARTTLS avec certificat vérifié, login, en-têtes) ; e-mail des étudiants côté EPITECH.
- Bout en bout avec un vrai serveur SMTP local (`python -m aiosmtpd -n -l 127.0.0.1:8025`, `SMTP_SECURITY=none`) : 3 appels terminés par le terminal (réponses en ~25 ms, l'envoi se fait après), e-mail reçu en UTF-8 avec `Reply-To` et `Auto-Submitted`. Page **Alertes** et aperçu vérifiés dans Chromium.

## Version 4 (badge encadrant, sans carte, sortie, santé du parc, sécurisation)

- `python -m pytest` : **204 tests réussis**, dont 17 dans `tests/test_v4_features.py` (encadrants hachés / désactivés / réactivés, badge exigé pour ouvrir et terminer, 2ᵉ terminal qui rejoint sans badge, clôture idempotente, 429 après 5 badges refusés, connexion automatique `badge_required`, présence sans carte avec retard et audit, droits et périmètre, pointage de sortie avec départ anticipé et option par activité, heartbeat et alertes de santé à l'heure de La Réunion, réglages validés) et un test exhaustif « toutes les routes refusent l'anonyme » dans `tests/test_security.py`.
- Tests JVM : **46 réussis**, dont `V4ParserTest` et `V4FlowTest` joué contre l'API réelle (Famoco 3 : sans carte accepté puis `already_scanned`, étudiant hors liste → 404, sortie `exit_disabled`, heartbeat).
- Toutes les sources Android (main + debug et main + release) compilées contre des signatures Android minimales (pas de SDK Android dans l'environnement) : `BadgePrompt`, `Health`, écrans modifiés compris.
- Scénario de bout en bout avec `SUPERVISOR_BADGE_REQUIRED=true` (ouverture refusée sans badge, ouverture et clôture badgées, sans carte, sortie, heartbeat batterie 14 % + NFC coupé) puis écrans admin vérifiés dans Chromium : Encadrants, Santé du parc, fiche d'appel, option de sortie.
- Bandit et pip-audit : voir SECURITE.md, « Revue de sécurité (v4) ».

## Version 5 (fermeture automatique, récap hebdomadaire du parc sur le tableau de bord)

- `python -m pytest` : **217 tests réussis**, dont 12 dans `tests/test_v5_jobs.py` : appel fermé à 31 min et pas à 29, absents comptés, audit `system` / `auto`, pas de double fermeture ; sans badge même quand il est exigé ; désactivable ; EPITECH en panne → appel gardé ouvert puis fermé au tour suivant ; alerte d'absence envoyée dans le même tour ; le thread de fond le fait seul ; contenu du récap (période à l'heure de La Réunion, compteurs, « À traiter », aucune donnée d'étudiant), publication unique le lundi 8 h (rien à 7 h 59 ni le mardi), publication à la demande en plus, historique / dernier / par id, **aucun e-mail envoyé**, désactivation, droits, réglages validés.
- Bout en bout sur un vrai serveur (`JOBS_INTERVAL_SECONDS=3`, `AUTO_CLOSE_AFTER_MINUTES=1`) : appel oublié fermé seul par le thread, récap publié (« 1 appel, 1 oublié, batterie 12 % à recharger, NFC désactivé ») et affiché sur la Vue d'ensemble, détail par terminal vérifié dans Chromium.

## Version 6 (QR-code de démarrage, audit de sécurité)

- `python -m pytest` : **250 tests** (dont `test_qr_start.py`, 17, et `test_v6_security.py`, 16).
- `famoco_app/tools/run_jvm_tests.sh http://127.0.0.1:8010 <jeton 1> <jeton 3>` : **52 tests** JVM, dont l'appel complet, le hors ligne et la v4 contre l'API réelle.
- `famoco_app/tools/build_apk.sh debug` et `release` : compilés contre `android-23` ; version 0.4.0 ; le `classes.dex` release ne contient ni le simulateur ni `10.0.2.2`.
- Parcours réel : EPITECH + Famoco sous uvicorn, serveur SMTP local (aiosmtpd) : e-mail parti seul par la tâche de fond, QR-code décodé par `zbarimg` = lien exact, `GET` sans effet, `POST` puis ouverture par le terminal, scan accepté, jeton absent des journaux (`/qr/<jeton masqué>`). Pages du téléphone et admin vérifiées dans Chromium (aucune erreur CSP, aucun hôte tiers).
- Bandit 1.9.4 : 0 « High » ; pip-audit 2.10.1 : aucune vulnérabilité connue. `docker compose --profile https config` valide.


## Audit complet du 19/11/2026

- `python -m pytest` : **286 tests réussis** (250 + `tests/test_audit_fixes.py`, 33, + `tests/test_fake_data.py`, 3). Deux tests existants ouvraient un appel 1 h 30 avant son activité : horloge replacée dans la fenêtre.
- Sondes de cas limites sur les deux services en mémoire : dates extrêmes et entiers > 2⁶³ donnaient **500** ; désormais **422** (rejoués dans les tests), sauf l'heure de lecture d'un terminal, acceptée et bornée (horloge remise à 1970, an 1, an 9999 : scan accepté).
- Mesure : `GET /registrations` (EPITECH fictif), 2 106 inscriptions lues par pages de 500 : 510 ms avant, **37 ms** après (médiane de 3 essais, en mémoire).
- Jeu fictif lancé sur de vraies bases (`data/`, uvicorn, ~45 s), puis Famoco démarré : `/health` OK, `/audit-events/verify` **intact et signé** (410 événements), un tour de tâches de fond sans erreur.
- Admin dans Chrome sans interface (Playwright) : 11 pages, fiche d'un appel ouvert (direct) et terminé, récap du parc ; **aucune erreur console ni HTTP** ; barre latérale vérifiée à 1440×900, 1366×768 et 390×667.
- Bandit 1.9.4 : 0 « High » (21 faux positifs revus) ; pip-audit : aucune vulnérabilité connue ; ruff sur le code modifié : rien.
- `docker compose config` et `--profile https config` : valides.
- **Non lancé** : tests JVM et build APK (ni JDK ni SDK Android sur la machine) ; les 3 fichiers Java modifiés sont seulement validés syntaxiquement (javalang). Images Docker non reconstruites (démon arrêté).
