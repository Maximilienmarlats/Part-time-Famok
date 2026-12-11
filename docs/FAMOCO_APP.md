# Application Famoco (partie 3) : appel par scan de carte

Code : `famoco_app/`. Application Android native, Java + vues XML, sans aucune dépendance externe.

## 1. Matériel et compatibilité

| Élément | Constaté | Source |
|---|---|---|
| Modèle | Famoco FX200 | fiche fournie |
| Android | 6.x (Famoco OS, base AOSP) → **API 23** | manuel FX200 Famoco (« Secure Android (6.x) »), `AutoUnlockRegistrationService …-android-6.0` |
| NFC | Lecteur/écriture, NFC Forum 1-4, MIFARE (Ultralight, 1k, 4k), DESFire ; lecture à moins de 3 cm, antenne au dos | manuel FX200 |
| Accès NFC pour les applications | API Android standard `android.nfc` (`NfcAdapter`, `Tag`, `onNewIntent`) | documentation développeur Famoco (page NFC/NDEF) |
| SDK Famoco propriétaire trouvé | `com.famoco.secommunication.SmartcardReader` : dialogue APDU avec l'élément sécurisé **externe (SAM)** | documentation développeur Famoco |
| Écran | 4,5", 854×480 | manuel FX200 |
| Services présents | FMS Agent, Launcher, OTA, EmvService… | fiche fournie |

Ce qui **n'a pas pu être vérifié** ici (pas d'appareil, pas de carte) :
- que le *foreground dispatch* Android livre bien les cartes étudiantes EPITECH sur ce FX200 ;
- quel identifiant EPITECH associe réellement à une carte (UID NFC ? numéro stocké dans une application DESFire ?) ;
- les droits réels de l'équipe sur la flotte (installation par USB autorisée ou non, accès à la console FMS).

## 2. Choix technologiques (et pourquoi)

- **Java + vues XML, pas Kotlin ni Jetpack Compose.** Compose exige minSdk 21 mais surtout AndroidX/Kotlin et un outillage récent ; ici l'objectif est de compiler contre la plateforme **android-23** exacte, avec les outils du SDK seuls. Kotlin aurait ajouté sa bibliothèque standard (~1,5 Mo) sans apport fonctionnel pour 5 écrans simples.
- **Aucune dépendance** : HTTP par `HttpURLConnection`, JSON par `org.json` (tous deux dans Android). Rien à télécharger, rien à mettre à jour sur un terminal géré à distance.
- **`minSdk 23`, `targetSdk 23`** : l'appareil est en API 23 ; `targetSdk 23` garde le comportement Android 6 même sur un émulateur récent (HTTP autorisé, pas de règles `PendingIntent` d'Android 12). L'application est distribuée par FMS/adb, pas par Google Play, donc l'exigence Play d'un targetSdk récent ne s'applique pas (règle lint désactivée explicitement dans `app/build.gradle`).
- **Pas de lambdas** : l'outil `dx` utilisé pour la compilation de vérification ne les désucre pas ; des classes anonymes font la même chose. Le code reste compilable tel quel par Gradle.
- **Vérification contre l'API réelle** : `tools/build_apk.sh` compile tout le code contre `android-23.jar` ; tout appel à une API plus récente (ex. `java.time`, API 26) échoue à la compilation. C'est pour cela que les dates sont traitées à la main (`logic/Times`).

## 3. Architecture de l'application

```
famoco_app/app/src/
├── main/java/fr/epitech/famoco/presence/
│   ├── Config.java              réglages (SharedPreferences privées)
│   ├── Feedback.java            son + vibration
│   ├── api/                     ApiClient (HTTP), JsonParser, Models, ApiException, ErrorMessages
│   ├── logic/                   Java pur, testé sur JVM : ScanDebouncer, Times, ScanDisplay, ActivitySelection
│   ├── reader/                  CardReader (interface), AndroidNfcCardReader, CompositeCardReader,
│   │                            CardReaders (choix du lecteur de production), CardIds
│   └── ui/                      InitActivity, SettingsActivity, ActivityChoiceActivity, RollCallActivity, SummaryActivity
├── debug/java/…/                MockCardReader + DebugTools (panneau « SIMULER LE SCAN »)
├── release/java/…/              DebugTools sans simulateur
├── test/java/…                  tests JVM (logique, JSON, erreurs réseau)
└── testDebug/java/…             tests du lecteur simulé + appel complet contre l'API
```

Le terminal **ne contient aucune règle métier**. Il identifie le terminal, affiche des choix, transmet des identifiants de carte et affiche les réponses. Présence, doublons, absences : tout est décidé par `famoco_api` (voir `docs/API.md`).

Le terminal ne parle **qu'à famoco_api**, jamais à EPITECH : le jour où la vraie API EPITECH (avec ses éventuels identifiants d'accès) remplace l'API fictive, aucun terminal n'est à reconfigurer.

## 4. Écrans

| # | Écran | Classe | Contenu |
|---|---|---|---|
| 1 | Initialisation | `InitActivity` | `GET /famocos/{id}` ; reprise d'un appel resté ouvert (`GET /attendance-sessions?famoco_id=&status=open`) ; sinon **connexion automatique** (`POST /famocos/{id}/auto-connect`) ; en cas d'erreur : message + RÉESSAYER / RÉGLAGES |
| 2 | Choix de l'activité | `ActivityChoiceActivity` | Activités de la salle pour le jour (‹ › pour changer de jour), l'activité en cours est présélectionnée, confirmation avant COMMENCER L'APPEL. Bandeau « Connexion automatique à 09:45 : « Atelier » » ; toutes les 30 s, connexion automatique tentée |
| 3 | Appel en cours | `RollCallActivity` | Inscrits / présents / non scannés en grand, zone de scan, LISTE, TERMINER L'APPEL |
| 4 | Scan accepté/refusé | `RollCallActivity` | Zone colorée 2,5 s + son : vert (validée), orange (déjà scanné, non inscrit), rouge (inconnue), gris (réseau) |
| 5 | Résumé | `RollCallActivity` → LISTE | ✓ présents / ○ non scannés |
| 6 | Confirmation de fin | `RollCallActivity` | « X ont scanné, Y seront marqués ABSENTS » [ANNULER] [TERMINER] |
| 7 | Appel terminé | `SummaryActivity` | Présents / absents tels qu'enregistrés par le serveur, liste, NOUVEL APPEL |

Réglages (`SettingsActivity`) : première ouverture automatique ; ensuite, appui long sur le nom du terminal (écran 2), protégé par un code d'accès facultatif.

**Connexion automatique.** Si le terminal n'est pas déjà en activité, il ouvre tout seul l'appel de l'activité de sa salle qui commence dans moins de 15 minutes (ou qui a commencé sans être finie), au démarrage puis toutes les 30 s tant que l'écran de choix est affiché. Si un autre terminal de la salle a déjà ouvert cet appel, il le rejoint. Un appel terminé n'est jamais rouvert ; un terminal qui fait déjà l'appel d'une activité en cours n'en change pas. La fenêtre suit `SCAN_EARLY_MINUTES` (15 par défaut) côté serveur ; un message (« Connecté automatiquement à « Atelier Python » ») s'affiche à la bascule.

Quitter l'écran d'appel (bouton retour) demande confirmation et **ne termine pas** l'appel : il reste ouvert côté serveur et l'écran 1 le reprend au prochain lancement.

## 5. Lecteur de cartes

```
CardReader (interface : start / stop, rappel onCardDetected / onReaderStatus)
├── AndroidNfcCardReader   API android.nfc standard (production)
├── MockCardReader         simulateur, build debug uniquement
└── CompositeCardReader    plusieurs lecteurs à la fois (debug : NFC + simulateur)
```

`AndroidNfcCardReader` active le *foreground dispatch* sans filtre pendant que l'écran d'appel est affiché : toute carte présentée arrive dans `RollCallActivity.onNewIntent`, l'UID est converti en hexadécimal majuscule (`04A1B2C3…`) et envoyé tel quel à l'API comme `card_id`. Pourquoi ce mécanisme plutôt que le *reader mode* : c'est celui montré par la documentation Famoco (`onNewIntent`), il existe depuis Android 2.3.

Une même carte présentée deux fois en moins de 2,5 s n'est envoyée qu'une fois (`ScanDebouncer`, confort) ; l'API garantit de toute façon l'absence de doublon.

### Remplacer le lecteur

Si les tests sur FX200 montrent qu'il faut autre chose que l'UID (par exemple lire un numéro d'étudiant dans une application DESFire, éventuellement authentifiée par le SAM avec le SDK Famoco) :

1. Créer `reader/XxxCardReader.java` qui implémente `CardReader` (ou `IntentCardReader` s'il reçoit les cartes par Intent). `onCardDetected` doit recevoir **exactement** la valeur stockée dans `student_card_id` côté EPITECH.
2. Le renvoyer dans `reader/CardReaders.production()`. C'est le seul endroit à modifier ; debug et release l'utilisent.
3. Ajouter le SDK Famoco comme dépendance Gradle si nécessaire (non inclus : il n'est pas disponible dans le projet et aucune API Famoco n'a été inventée).

## 6. Communication avec l'API

| Étape | Requête |
|---|---|
| Identification | `GET /famocos/{id}` |
| Reprise | `GET /attendance-sessions?famoco_id={id}&status=open`, puis `GET /attendance-sessions/{sid}` |
| Activités du jour | `GET /famocos/{id}/activities?from=…Z&to=…Z` (minuit à minuit dans le fuseau du terminal, converti en UTC) |
| Connexion automatique (démarrage, puis toutes les 30 s sur l'écran 2) | `POST /famocos/{id}/auto-connect` |
| Démarrer | `POST /attendance-sessions {famoco_id, activity_id}` (idempotent) |
| Scanner | `POST /attendance-sessions/{sid}/scan {card_id}` |
| État (toutes les 15 s, et à l'ouverture de la liste) | `GET /attendance-sessions/{sid}` |
| Terminer | `POST /attendance-sessions/{sid}/close` (idempotent) |

En-tête `X-Device-Token` (jeton propre au terminal, obligatoire côté serveur) envoyé à chaque requête, et **seulement à l'adresse configurée** : aucune redirection n'est suivie (sinon `HttpURLConnection` renverrait l'en-tête au nouvel hôte, par exemple un portail captif Wi-Fi) ; un 3xx affiche « Le serveur redirige vers une autre adresse ». Délais : 5 s pour se connecter, 10 s pour la réponse. Les requêtes d'un écran passent par un seul thread : les scans partent dans l'ordre de présentation des cartes, aucune carte n'est ignorée pendant qu'une requête est en cours.

## 7. Gestion des erreurs

Aucune exception technique n'est affichée : `ErrorMessages` traduit chaque cas.

| Situation | Message affiché | Effet |
|---|---|---|
| Serveur injoignable / pas de réseau | « Impossible de contacter le serveur. Vérifiez la connexion réseau puis réessayez. » | |
| Délai dépassé | « Le serveur ne répond pas (délai dépassé)… » | |
| Réponse illisible / champ manquant | « Réponse du serveur invalide. Vérifiez l'adresse du serveur… » | |
| 401 | « Terminal non autorisé. Vérifiez le jeton… » | |
| 503 (EPITECH indisponible) | « Le service EPITECH est indisponible… » | |
| Scan pendant une coupure | écran gris « SCAN NON ENREGISTRÉ » + message | la même carte peut être représentée immédiatement ; si le serveur l'avait reçue, il répondra « déjà scanné » |
| Fin d'appel pendant une coupure | « L'appel n'a pas été terminé… l'appel reste ouvert. Réessayez. » | la clôture est atomique : soit tout, soit rien ; la relancer est sans risque |
| Scan pendant une coupure (v3) | écran bleu « ✓ ENREGISTRÉE HORS LIGNE » + bip de succès | carte gardée sur le terminal avec son heure de lecture, renvoyée automatiquement (voir § 11) |
| Fin d'appel avec des cartes hors ligne non transmises (v3) | « Cartes hors ligne non transmises… L'appel reste ouvert. » | l'appel n'est pas terminé : ces étudiants seraient sinon comptés absents |

## 8. Mode développement (simulé)

Build **debug** uniquement : un bandeau jaune « DEBUG · Card ID · SIMULER LE SCAN » apparaît sous la zone de scan. Il alimente `MockCardReader`, qui passe par exactement le même chemin qu'une vraie carte. L'adresse proposée par défaut est `http://10.0.2.2:8000` (la machine hôte vue depuis l'émulateur Android).

Build **release** : `src/release/DebugTools.java` ne contient ni simulateur ni panneau ni adresse par défaut. Vérifié sur l'APK produit : les chaînes `MockCardReader`, `SIMULER LE SCAN` et `10.0.2.2` sont absentes du `classes.dex` release.

## 9. Compiler l'APK

**Android Studio (voie normale)** : *Open* → `famoco_app/` → synchronisation Gradle → *Build › Build APK(s)* (debug) ou *Generate Signed APK* (release). Gradle 8.7+ / AGP 8.5, JDK 17.

**Sans Android Studio** (c'est ce qui a été exécuté pour vérifier le projet) :

```bash
sudo apt install aapt dalvik-exchange zipalign apksigner android-sdk-platform-23 default-jdk
famoco_app/tools/build_apk.sh debug      # -> famoco_app/build/manual/debug/famoco-appel-debug.apk (signé clé debug locale)
famoco_app/tools/build_apk.sh release    # -> APK non signé, ou signé si KEYSTORE/KEYSTORE_PASSWORD/KEY_ALIAS/KEY_PASSWORD définis
```

La clé de signature release doit rester hors du dépôt (variables d'environnement ou `~/.gradle/gradle.properties`). La clé debug est générée localement dans `famoco_app/build/` (ignoré par Git).

**Tests JVM** : `famoco_app/tools/run_jvm_tests.sh`, ou dans Android Studio (tâche Gradle `test`). Le dépôt ne contient pas le script `gradlew` (seulement `gradle-wrapper.properties`) : Android Studio le gère, sinon `gradle wrapper` le génère avec Gradle 8.7 installé. Avec une URL (`tools/run_jvm_tests.sh http://localhost:8000`, bases de démo neuves), un appel complet est joué contre l'API réelle avec le lecteur simulé.

## 10. Installer et tester

**Sans Famoco (émulateur)** :
1. Lancer les services (`docker compose up`), sur une base de démo.
2. Créer une activité **maintenant** dans la salle A101 (admin → Planning → clic sur le créneau) et y inscrire des étudiants, ou utiliser les jours de démo (5-6 octobre 2026) avec les flèches ‹ › de l'écran de choix.
3. Émulateur Android (Android Studio, image API 23 ou plus), installer l'APK debug : `adb install -r famoco-appel-debug.apk`.
4. Réglages : adresse `http://10.0.2.2:8000`, Famoco `1` → TESTER → ENREGISTRER.
5. Choisir l'activité → COMMENCER L'APPEL → saisir `DEMO-CARD-001` → SIMULER LE SCAN, etc. → TERMINER L'APPEL.

**Sur le FX200** :
1. Serveur joignable depuis le Wi-Fi du terminal : `FAMOCO_BIND=0.0.0.0` dans `.env`.
2. Installation : `adb install -r …apk` si l'USB/débogage est autorisé sur le terminal, sinon téléversement de l'APK dans la console **FMS** (l'agent FMS l'installe ; le *Famoco Launcher* peut l'afficher comme application unique). Ces deux voies dépendent des droits donnés par l'administrateur de la flotte.
3. Réglages : adresse `http://<IP du serveur>:8000`, identifiant du Famoco (colonne `FAM-00X` de l'admin), jeton du terminal (admin → Famoco → fiche → *Générer un jeton*), code d'accès.
4. Première carte : badger une carte étudiante ; « CARTE INCONNUE » affiche son UID. Créer l'étudiant dans l'admin avec cet identifiant, l'inscrire à l'activité, recommencer.

## 11. Limites connues

- **Lecteur non validé sur appareil réel** (voir §1). Le reste de l'application ne dépend pas de ce point.
- **Pas de mode hors ligne** : un scan sans réseau n'est pas mis en file d'attente (l'écran le dit clairement). Choix volontaire : une file locale rendrait possible un scan accepté localement puis refusé par le serveur, et compliquerait la clôture.
- **HTTPS et Android 6** : Android 6 ne connaît pas certaines autorités récentes (ex. racine Let's Encrypt ISRG X1). En interne : HTTP ou certificat d'une autorité connue d'Android 6.
- **Identification du terminal** : par son identifiant Famoco saisi dans les réglages (ou poussé par FMS), jamais par IMEI. Chaque terminal a son propre jeton, révocable individuellement (voir `docs/SECURITE.md`).

## 11. Mode hors ligne (v3)

Pendant l'appel, si le serveur ne répond pas (pas de réseau, délai dépassé, 429/502/503/504), la carte n'est plus perdue :

1. Elle est mise en file sur le terminal (`OfflineStore`, SharedPreferences privées : survit à la fermeture de l'app et au redémarrage) avec son **heure de lecture**. L'étudiant voit l'écran bleu « ✓ ENREGISTRÉE HORS LIGNE » et peut entrer. Une même carte n'est gardée qu'une fois par appel (la première lecture fait foi) ; 500 cartes maximum.
2. Pendant 30 s après une coupure, les cartes suivantes vont directement en file : pas d'attente du délai réseau pour chaque étudiant. La ligne d'état affiche « ⟳ N scan(s) hors ligne en attente d'envoi ».
3. La file est renvoyée à l'ouverture de l'écran puis toutes les 15 s (`POST …/scan` avec `scanned_at`), dans l'ordre de lecture. Une carte quitte la file dès que le serveur a répondu ; au premier problème réseau, l'envoi s'arrête et reprend au prochain essai. Un jeton refusé (401/403) ne vide pas la file.
4. **TERMINER L'APPEL** envoie d'abord la file. S'il reste des cartes, l'appel n'est pas terminé et un message l'explique.
5. Appel terminé par un autre terminal pendant la coupure : la file est envoyée avant d'afficher le résumé ; le serveur ajoute ces présences en correction si elles ont été lues avant la fin.

Code : `logic/OfflineQueue` (file, règles, sérialisation) et `logic/OfflineFlush` (envoi) sont en Java pur et testés sur JVM, y compris contre l'API réelle (`OfflineFlowTest` : coupure, clôture par un autre terminal, retour du réseau). `OfflineStore` (Android) ne fait que la persistance.

Limite : il faut que l'appel ait été **ouvert** avec le réseau (le terminal a besoin de l'identifiant de session). Une coupure dès le démarrage reste signalée comme avant.

**Retard** : une présence en retard s'affiche « ✓ VALIDÉE · EN RETARD » avec le nombre de minutes (message du serveur) ; la LISTE indique « (retard N min) ».

## 12. Version 0.3.0 (v4) : badge encadrant, sans carte, sortie, santé

| Écran | Nouveauté |
|---|---|
| Choix de l'activité | COMMENCER ouvre la fenêtre « Badge encadrant » si le serveur l'exige (`badge_required`) et que l'appel n'est pas déjà ouvert. Connexion automatique : bandeau « Badgez votre carte encadrant pour ouvrir… » |
| Appel en cours | **SANS CARTE** (recherche par nom parmi les non-scannés, puis badge si exigé) ; **MODE SORTIE / MODE ENTRÉE** si l'activité a le pointage de sortie ; TERMINER demande le badge si exigé |
| Liste | « (sans carte) », « (sorti) » en plus du retard |
| Tous | heartbeat toutes les 5 min : batterie, charge, NFC, version (classe `Health`) |

**Fenêtre « Badge encadrant »** (`ui/BadgePrompt`) : ouvre son propre lecteur (NFC en production, simulateur en debug : le panneau « SIMULER LE SCAN » apparaît dans la fenêtre) ; l'écran lui transmet ses `onNewIntent`. Sur l'écran d'appel, le lecteur des étudiants est arrêté pendant la fenêtre : un badge n'est jamais compté comme une carte étudiante. Le terminal ne vérifie rien lui-même : il transmet le badge, le serveur décide.

**Mode sortie** : écran violet ; les cartes vont à `POST …/exit-scan`. Pas de file hors ligne pour les sorties (l'étudiant rebadge). Si l'option est désactivée pendant l'appel, le terminal revient en mode entrée.

**Recherche par nom** : `logic/TextSearch` (accents et majuscules ignorés, testé sur JVM).

**Tests** : `V4ParserTest` (JSON v4 et compatibilité), `V4FlowTest` contre l'API réelle sur le Famoco 3 (salle A102) : `tools/run_jvm_tests.sh http://localhost:8000 <jeton Famoco 1> <jeton Famoco 3>`. Toutes les sources (main + debug, main + release) ont été compilées contre des signatures Android minimales ; à recompiler avec le SDK (Android Studio ou `tools/build_apk.sh`) avant installation.

## 13. Version 0.4.0 (v6) : QR-code de démarrage, réglages durcis

| Écran | Nouveauté |
|---|---|
| Choix de l'activité | avec `QR_START_REQUIRED` : bandeau « En attente du responsable… » (statut `qr_required` de la connexion automatique), revérifié toutes les 10 s ; l'appel s'ouvre seul dès que le responsable a scanné son QR-code. COMMENCER affiche le message du serveur tant que ce n'est pas fait |
| Réglages | le jeton enregistré n'est plus affiché (champ vide = le garder) et n'est **jamais envoyé à une nouvelle adresse** (changer l'adresse oblige à le ressaisir) ; en **release** : `https://` et code d'accès de 6 chiffres obligatoires |
| Code d'accès | 5 codes faux : réglages verrouillés 5 min (doublé à chaque série, 1 h max), y compris après redémarrage |

Code : `logic/SettingsRules.java`, `logic/PinGuard.java` (Java pur, `SettingsSecurityTest`), `Models.AutoConnect.waitsForQrCode()` (`V6QrStartTest`). Pourquoi : [AUDIT_SECURITE.md](AUDIT_SECURITE.md). Le build debug garde `http://10.0.2.2:8000` et un code facultatif pour l'émulateur.

