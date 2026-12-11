# Choix techniques et libertés prises

## Stack et organisation

| Décision | Pourquoi / limite |
|---|---|
| Python 3.12 | Version de référence utilisée pour exécuter les tests. Un seul langage pour l’API, les scripts et les tests. Ce choix peut changer, il n’est pas imposé par Famoco. |
| FastAPI | Valide les données via Pydantic et génère une documentation interactive depuis les routes. Cela évite de maintenir à la main un deuxième contrat API. |
| Uvicorn | Sert chaque application ASGI FastAPI. Un processus par service suffit ici. |
| HTTPX | Client HTTP de Famoco vers l’API EPITECH (et client de test). |
| Deux fichiers SQLite | Respecte les deux bases distinctes demandées, sans installer deux serveurs pour une simulation locale. SQLite vient avec Python. Pas de prétention à couvrir une flotte en production. |
| Pas de PostgreSQL | Aucun volume ni besoin d’écritures concurrentes important n’est fourni. Passer à PostgreSQL reste un travail futur réel : réécrire l’accès aux données et adapter les migrations, pas changer simplement une URL. |
| Pas d’ORM | Les tables et requêtes sont peu nombreuses ; du SQL visible aide à comprendre les relations. Les valeurs passent en paramètres SQL, jamais dans une concaténation de valeurs utilisateur. |
| `routes`, `services`, `repositories` dans `app` | Les routes gèrent HTTP, les services les règles, les repositories le SQL. Tout reste dans un seul paquet pour éviter les imports dispersés. |
| `schemas.py` plutôt que `models/` vide | Les seuls modèles Python nécessaires sont les contrats Pydantic. La structure persistée est décrite dans les migrations SQL. |
| `common.py` | Mutualise seulement les lectures et insertions simples. Les requêtes spécifiques restent dans les repositories métier. Ce n’est pas un framework de CRUD générique exposé à l’utilisateur. |
| Noms de routes anglais au pluriel | Convention arbitraire, cohérente avec les exemples fournis. `nom` et `salle` restent les termes demandés dans les objets exposés. |
| Pas de préfixe `/v1` | Il n’y a pas encore de client existant à maintenir. Ajouter une version quand un changement incompatible le justifie. |
| pytest et client HTTP de test | Vérifient les routes avec de vraies bases temporaires, les erreurs et les contraintes, sans serveur externe. |
| Dépendances figées | Le fichier livré correspond aux versions effectivement testées, y compris leurs dépendances transitives. À mettre à jour volontairement avec les tests. |

## Données et champs

- **Identifiants entiers** : aucun identifiant matériel Famoco n’était fourni. `id` est donc un identifiant interne auto-incrémenté, pas un numéro de série ou identifiant NFC. UUID n’apporterait rien ici. `AUTOINCREMENT` évite de réutiliser un identifiant supprimé.
- **Pas de timestamps ajoutés** : rien ne demande de suivre les modifications. Ajouter `created_at` partout aurait produit des champs sans usage immédiat.
- **Table `students` séparée** : un même étudiant peut avoir plusieurs inscriptions. Son nom et sa carte ne doivent pas être copiés dans chacune.
- **Une carte par étudiant** : hypothèse de départ, pas une règle officielle EPITECH. `student_card_id` est unique et porté par l’étudiant. Il faudra une table de cartes si plusieurs cartes, remplacements ou historiques deviennent nécessaires.
- **Carte stockée comme texte** : garde les zéros initiaux et autorise les formats alphanumériques. Le format exact n’est pas inventé. La recherche est exacte, sensible à la casse ; seuls les espaces de bord sont retirés.
- **Table `rooms` séparée** : évite qu’un même lieu soit écrit `A101`, `A-101` ou `Salle A101` selon les inscriptions. Une seule source de noms, côté EPITECH.
- **Noms de salle uniques** : choix de simplicité pour un seul environnement fictif. Plusieurs campus avec une salle A101 chacun demanderaient un campus et une unicité composée. Aucun campus n’est créé ici.
- **`room_id` chez Famoco** : remplace le texte `salle` par une référence stable. Le champ `salle` lisible est reconstitué en sortie. Il n’y a pas de clé étrangère SQL entre nos deux fichiers : le service vérifie le lien.
- **Plusieurs Famoco par salle** : aucune contrainte contraire n’était fournie. Le jeu fictif le démontre. Un Famoco possède une salle obligatoire ; les terminaux non affectés ne sont pas prévus pour le moment.
- **Table `activities` séparée** : plusieurs étudiants partagent la même séance, la même salle et les mêmes horaires. Ces valeurs n’ont pas à être recopiées dans les inscriptions.
- **Activité = séance datée** : choix arbitraire explicitement limité. Une matière répétée sur plusieurs créneaux crée plusieurs activités. Aucun catalogue de matières ni règle de récurrence n’était demandé.
- **`starts_at` / `ends_at`** : remplacent l’unique mot `horaire`, insuffisant pour savoir si une activité est en cours à un instant donné. La fin est obligatoire et après le début.
- **UTC en stockage** : évite de comparer des chaînes contenant des décalages différents. Entrées acceptées avec fuseau, dont `+04:00` ; journées filtrées en UTC. Une journée scolaire locale serait un contrat différent à choisir explicitement.
- **Fin exclue** : à 11 h, la séance 09–11 h est terminée et celle de 11–12 h commence. Cela évite de compter les deux au changement de séance.
- **`registrations` comme liaison** : un étudiant peut s’inscrire à plusieurs activités et une activité recevoir plusieurs étudiants. La paire est unique ; un identifiant propre facilite les références futures.
- **Pas d’interdiction de chevauchement** : aucune règle n’indique s’il faut bloquer deux activités dans une salle ou deux inscriptions simultanées. Le modèle les autorise. Ce point est à décider avec l’équipe.
- **Pas de capacité, présence, statut ou autorisation d’accès dans les parties 1 et 2** : non demandés à ce stade. La présence est ajoutée par la partie 3, dans la base Famoco (voir plus bas).
- **Longueurs 120 / 80** : limites arbitraires, faciles à changer, pour éviter des noms et cartes démesurés. Pas une spécification constructeur.

## API, validation et cohérence

- **GET pour lire, POST pour créer** : ce sont les opérations REST habituelles ; pas de route spéciale `/findStudentByCard`, le filtre `student_card_id` suffit.
- **PUT et DELETE pour Famoco** : la demande précise que cette base doit pouvoir être modifiée. PUT remplace les champs éditables et garde l’identifiant ; DELETE retire le terminal.
- **POST côté EPITECH** : permet d’enrichir le simulateur sans éditer les fichiers SQLite. Le besoin minimal est la consultation ; mises à jour et suppressions EPITECH ne sont pas ajoutées sans règles métier.
- **Pas de suppression de salle** : évite de casser un lien depuis l’autre base. La cohérence dépend du passage par l’API ; une édition SQL directe contourne cette protection.
- **Inscriptions enrichies** : renvoient l’étudiant, sa carte, la séance et la salle dans une seule réponse, car ce sont les informations demandées. L’assemblage n’ajoute pas de colonnes dupliquées.
- **Filtres date / instant exclusifs** : chacun couvre un besoin lisible. Leur combinaison est refusée, au lieu de supposer quel filtre prévaut.
- **Pagination `limit` / `offset`** : évite de renvoyer sans borne une liste croissante. Défaut 100 et maximum 500 arbitraires. Pas de comptage total supplémentaire.
- **404, 409, 422, 503** : distinguent absence, conflit, entrée invalide et base indisponible. Une carte inconnue en recherche retourne une liste vide ; un identifiant de ressource inexistant retourne 404.
- **Champs de corps supplémentaires refusés** : une faute de frappe ne doit pas être ignorée silencieusement.
- **Clés d'API plutôt que comptes utilisateurs** : aucun fournisseur d'identité n'est imposé ; une clé d'administration (rotation possible) couvre l'usage d'une petite équipe. Les services refusent de démarrer sans clé. Un SSO de l'établissement serait l'étape suivante. Détails : `SECURITE.md`.

## Exécution et outillage

- **Docker Compose avec un seul service** : SQLite est embarqué. Créer de faux services de bases serait inutile ; les deux fichiers vivent dans un volume persistant.
- **Utilisateur Docker sans privilèges** : le processus API peut écrire son dossier de données sans être root. Port 8000 arbitraire et modifiable via `API_PORT`.
- **Un processus par service** : suffisant pour la simulation ; les migrations au démarrage ne sont pas conçues pour des lancements concurrents.
- **Initialisation automatique** : rend `docker compose up` immédiatement utilisable. Le script séparé sert à préparer les bases sans démarrer HTTP.
- **Migrations SQL numérotées** : permettent de faire évoluer une base existante. `user_version` mémorise la dernière migration. Pas d’Alembic supplémentaire pour deux petits schémas SQL.
- **`seed_history`** : seule table technique ajoutée. Son champ `name` indique quel jeu a déjà été chargé. Sans lui, un redémarrage pourrait recréer un Famoco supprimé par l’utilisateur.
- **Données fixes et fictives** : dates choisies arbitrairement, identifiants et noms reproductibles, aucun étudiant réel. Pas de données tirées d’un service tiers.
- **Pas de licence inventée** : la propriété et la licence du projet appartiennent à l’équipe, qui doit choisir ses conditions de diffusion.
- **Pas de contenu pour la troisième partie** : seules les possibilités d’extension sont documentées. Aucun endpoint ni modèle ne lui est attribué.

Références de fonctionnement consultées : [cycle de vie FastAPI](https://fastapi.tiangolo.com/advanced/events/) et [tests du cycle de vie](https://fastapi.tiangolo.com/advanced/testing-events/). L’initialisation utilise `lifespan` et les tests ouvrent `TestClient` dans un contexte afin d’exécuter ce démarrage.

## Ajout de l’interface interne

HTML, CSS et JavaScript natifs ont été choisis pour les six vues administratives : les données viennent déjà de FastAPI et ne justifient pas un second backend. FastAPI sert `admin/` sur la même origine, donc aucun CORS ouvert ni proxy supplémentaire. Les dialogues utilisent le composant HTML natif `dialog`. L’affichage des journées passe en UTC+4 pour correspondre au campus de La Réunion, sans changer le contrat UTC de l’API. La lecture périodique toutes les 30 secondes permet de voir les modifications faites ailleurs, sans inventer un protocole temps réel. Le mode démo est une copie en mémoire explicitement signalée, jamais un repli automatique après panne de l’API. Détails : [ADMINISTRATION.md](ADMINISTRATION.md).

## Deux services séparés

- **Pourquoi** : l’environnement EPITECH est recréé parce que nous n’avons pas accès au vrai. Si Famoco lisait directement cette base, il faudrait le réécrire au moment de brancher la vraie API. En passant par HTTP dès maintenant, seul `famoco_api/epitech_client.py` change.
- **Contrat minimal** (`EpitechClient`) : seulement ce dont Famoco a besoin aujourd’hui (`get_room`, `check`). Il grandira avec le scan de cartes.
- **Code partagé limité** : `common/` ne contient que de la technique (SQLite, erreurs, validation). Aucun modèle métier partagé, pour que le service fictif puisse disparaître sans toucher à Famoco.
- **Coût accepté** : un appel HTTP par salle distincte et par requête ; Famoco dépend de la disponibilité d’EPITECH pour lire ou créer un terminal (503 sinon).

## Partie 3 : appel depuis le terminal Famoco

### Données

- **Sessions d'appel dans la base Famoco, pas chez EPITECH.** Les inscriptions appartiennent à EPITECH : un autre service, et un jour une vraie API qu'on ne pourra probablement pas modifier. Famoco se contente de *lire* EPITECH (activité, inscrits, étudiant d'une carte) et écrit le résultat de l'appel chez lui.
- **Table `attendance_sessions` plutôt qu'un booléen `present` sur l'inscription.** Un appel a ses propres informations (terminal, heure de début et de fin, ouvert ou terminé) qu'une inscription n'a pas, et `attendance_records` distingue « pas encore scanné » (`pending`) de « absent » (`absent`), ce qu'un booléen ne permet pas avant la clôture.
- **Un seul appel par activité (`UNIQUE(activity_id)`).** Dans notre modèle, une activité est déjà une séance datée (partie 2). Conséquences voulues : démarrer deux fois renvoie le même appel ; deux terminaux de la même salle alimentent le même appel ; une activité dont l'appel est terminé ne peut pas être « refaite » par erreur (409). Si une activité devait un jour couvrir plusieurs séances, il faudrait retirer cette contrainte.
- **Suppression de la table `scans` (migration 003).** Le badgeage automatique livré précédemment (le serveur devinait l'activité à l'heure du badge) répondait à une autre demande. Le garder à côté des sessions aurait donné deux endroits différents où lire une présence. La migration 002 reste dans l'historique car des bases l'ont déjà appliquée ; on ne modifie jamais une migration appliquée.
- **Copie des noms et horaires** (`activity_nom`, `student_nom`…) : même raison que pour les autres données Famoco, un appel terminé doit rester lisible si EPITECH change ou supprime l'activité ou l'étudiant.
- **Triggers SQLite en plus des contrôles Python** pour « appel terminé = figé » : la règle 5 tient même face à une requête SQL manuelle ou à un futur bug.

### Règles et endpoints

- **Liste des inscrits copiée au démarrage** (lignes `pending`), puis deux corrections : au scan, un étudiant absent de la liste est vérifié auprès d'EPITECH (inscription tardive acceptée) ; à la clôture, la liste est relue et les nouveaux inscrits non scannés sont ajoutés comme absents. Sans cela, un étudiant inscrit pendant l'appel échapperait à la règle 3.
- **Clôture refusée (503) si EPITECH ne répond pas**, sans rien modifier. Alternative écartée : clôturer avec la liste du démarrage, au risque d'oublier des absents. L'appel reste ouvert, les scans restent valides, et il suffit de relancer la clôture.
- **Réseau avant transaction** : les lectures EPITECH sont faites avant `BEGIN IMMEDIATE`, pour qu'une écriture ne reste jamais bloquée en attendant le réseau et qu'une panne ne laisse rien à moitié écrit.
- **Le scan répond toujours 200 pour un résultat métier** (`accepted`, `already_scanned`, `unknown_card`, `not_registered`, `session_closed`) : le terminal affiche le champ `status` ; les codes d'erreur HTTP sont réservés aux vrais problèmes (session inexistante, requête invalide, EPITECH injoignable). Cela évite de mélanger « carte refusée » et « serveur en panne ».
- **`session_closed` n'est pas une erreur silencieuse** : le terminal l'affiche et bascule sur le résumé, rien n'est écrit.
- **L'activité doit être dans la salle du terminal (409 sinon).** Choix de prudence pour éviter un appel lancé depuis le mauvais terminal. Pas demandé explicitement : à retirer si un enseignant doit pouvoir faire l'appel d'une autre salle.
- **Démarrage autorisé à n'importe quelle heure** : le terminal *suggère* l'activité en cours, mais n'empêche pas de faire l'appel plus tôt ou plus tard (retard du cours, rattrapage). Aucune règle horaire n'a été fournie.
- **`GET /famocos/{id}/activities` au lieu de faire appeler EPITECH par le terminal** : le terminal ne connaît que famoco_api. Le jour où la vraie API EPITECH exige une authentification, la clé reste sur le serveur et aucun terminal n'est à reconfigurer.
- **Fenêtre `from`/`to` envoyée par le terminal** : c'est lui qui connaît son fuseau horaire ; le serveur n'a pas à le deviner. L'API EPITECH fictive filtrant par journée UTC, le serveur interroge chaque journée couverte puis filtre (une journée à La Réunion, UTC+4, chevauche deux journées UTC).
- **Champ `nom` et non `name`** dans les réponses (l'exemple de la demande utilisait `name`) : tout le projet utilise `nom` depuis la partie 1 ; changer un seul endpoint aurait créé une incohérence.
- **Pas d'endpoint `GET /activities/{id}/registrations` ajouté** : `GET /registrations?activity_id=` existait déjà côté EPITECH et renvoie la même information.
- **Un jeton par terminal, seule son empreinte en base** : un terminal perdu se révoque sans toucher aux autres ; le terminal est limité à lui-même et aux appels de sa salle. SHA-256 (et non bcrypt/argon2) suffit car le jeton est un secret aléatoire de 256 bits, pas un mot de passe humain. Le format `fmc_<id>_<secret>` permet de retrouver le Famoco sans parcourir la table. Remplace l'ancien `DEVICE_TOKEN` partagé et optionnel.
- **Démarrer / scanner / terminer réservés aux terminaux, même pour l'admin** : chaque présence est attribuable à un appareil précis.
- **Clé EPITECH en lecture seule pour Famoco** : Famoco n'écrit jamais chez EPITECH ; une compromission du serveur Famoco ne permet pas de modifier les inscriptions.
- **L'admin ne démarre ni ne termine d'appel** : ces actions appartiennent au terminal ; l'admin consulte.

### Application Android

- **Java + vues XML, sans dépendance, `minSdk`/`targetSdk` 23** : détaillé dans `docs/FAMOCO_APP.md` §2 (compatibilité Android 6, compilation vérifiée contre `android-23.jar`, distribution FMS/adb et non Google Play).
- **Lecture de carte par l'API NFC standard d'Android (foreground dispatch), valeur = UID en hexadécimal.** C'est ce que montre la documentation développeur Famoco ; le seul SDK Famoco trouvé concerne l'élément sécurisé externe (SAM), pas la lecture d'UID. Aucune API Famoco n'a été inventée. Point à valider sur l'appareil : l'identifiant réellement attendu par EPITECH.
- **Mode simulé dans le source set `debug` uniquement** : le code n'existe pas dans l'APK release (vérifié dans le `classes.dex`), donc rien à « désactiver » en production.
- **Pas de file d'attente hors ligne** : un scan sans réseau est signalé et doit être refait. Une file locale permettrait d'afficher « validé » pour un scan que le serveur refuserait ensuite, et compliquerait la clôture.
- **Quitter l'écran d'appel ne le termine pas** : fermer l'application par erreur ne doit pas marquer toute la classe absente. L'appel est repris au lancement suivant.
- **Délais réseau 5 s / 10 s, affichage du résultat 2,5 s, même carte ignorée 2,5 s, rafraîchissement 15 s** : valeurs choisies arbitrairement pour un usage en file d'étudiants, à ajuster après essai réel.

