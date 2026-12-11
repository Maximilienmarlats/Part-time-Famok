# Interface d’administration

## Ouvrir l’application

L’interface est servie par le service Famoco : **http://localhost:8000/admin/**. La racine `/` y redirige. Elle appelle `/famocos` sur le service Famoco et les autres ressources directement sur l’API EPITECH fictive (URL lue dans `/admin/config.json`, CORS autorisé côté EPITECH). Si EPITECH est arrêté, l’actualisation affiche une erreur.

```bash
docker compose up --build
```

Si le port 8000 est déjà occupé :

```bash
FAMOCO_PORT=8080 EPITECH_PORT=8081 docker compose up --build
```

Ouvrir alors http://localhost:8080/admin/. Compose met à jour les URL et le CORS automatiquement.

Pour le lancement Python, suivre le README (deux terminaux, `CORS_ORIGINS` et `EPITECH_PUBLIC_URL` renseignés). Le dossier `admin/` doit être présent à la racine du projet.

## Six vues

- **Vue d’ensemble** : nombre de terminaux et d’étudiants, activités et inscriptions du jour, planning par salle, inscriptions, répartition des terminaux et contrôle des références.
- **Famoco** : liste, recherche, filtre par salle, fiche, création, modification et suppression avec confirmation.
- **Salles** : fiches contenant les terminaux et les activités, création d’une salle.
- **Étudiants** : recherche par nom, carte ou identifiant, fiche avec inscriptions, création.
- **Activités** : séances du jour choisi, recherche, filtre par salle, horaires et inscrits, création.
- **Inscriptions** : toutes dates, recherche et filtre par salle, fiche et création via sélection d’étudiant et d’activité.

La navigation, les fiches et les formulaires utilisent des composants HTML natifs, dont `dialog` pour le focus et la fermeture au clavier. Aucun framework JavaScript ni outil de compilation n’est nécessaire.

## Données du projet et démonstration

Sur `/admin/`, le front appelle les endpoints de la même origine. Il charge toutes les pages de résultats par groupes de 500, consulte `/health`, puis actualise les données toutes les 30 secondes lorsque l’onglet est visible et qu’aucune boîte de dialogue n’est ouverte. Le bouton Actualiser reste disponible. Ce sont des lectures périodiques, pas un flux temps réel.

Les mutations sont réellement enregistrées en SQLite par l’API. Les listes sont rechargées après une modification. Une panne affiche une erreur et conserve les dernières données pour consultation ; elle ne déclenche jamais de remplacement silencieux par les données fictives.

L’aperçu hébergé séparément sert uniquement de **démo interactive privée**. Il utilise `demo.js`, basé sur les mêmes jeux fictifs. Les ajouts et modifications dans cette démo restent en mémoire dans l’onglet : ils disparaissent au rechargement. Il ne se connecte pas à une API située sur votre ordinateur.

## Horaires et indicateurs

L’interface affiche les heures en **Indian/Reunion (UTC+4)**. La date du planning correspond à une journée réunionnaise ; elle est calculée depuis les horaires complets. Le filtre `date` de l’API conserve sa définition UTC et n’est pas utilisé pour ce calcul front. Les formulaires de séances convertissent les saisies UTC+4 en dates-heures UTC avant l’envoi.

La démo s’ouvre le **5 octobre 2026** ; sélectionner le 6 octobre affiche aussi la séance nocturne. La version locale s’ouvre à la date courante, qui peut n’avoir aucune activité fictive. Le sélecteur permet de revenir aux 5 et 6 octobre.

Les compteurs proviennent des données chargées. « Inscriptions du jour » compte les inscriptions aux séances qui chevauchent la journée choisie, pas les inscriptions créées ce jour-là : l’API n’a pas de date de création.

Aucun état de connexion des Famoco, batterie, lecture NFC, présence, entrée physique ni journal d’audit n’est inventé. La vérification des références signale les relations absentes dans l’instantané chargé ; elle ne prouve ni la présence physique ni la connectivité d’un terminal.

## Choix visuels et limites

Navigation sombre fixe, espace de travail clair, planning central et panneaux de détail : le but est de lire les données directement et de limiter les écrans supplémentaires. La mise en page se replie sur mobile. Les tableaux larges défilent horizontalement. Les polices DM Sans et Manrope sont chargées depuis Google Fonts ; les polices système prennent le relais sans réseau.

Les libellés `FAM-001` sont une présentation de l’identifiant entier, pas un numéro de série matériel. Le campus « Saint-Denis » correspond aux données de démonstration et reste un libellé visuel : aucun modèle de campus n’a été ajouté.

**Connexion** : au chargement, l'admin demande la clé d'administration (`ADMIN_API_KEY` du `.env`). Elle est gardée pour l'onglet (`sessionStorage`) et envoyée en `Authorization: Bearer` aux deux API ; *Se déconnecter* l'efface. Une clé refusée (401) ramène à l'écran de connexion. Il n'y a pas de comptes nominatifs : voir [SECURITE.md](SECURITE.md).

**Rôle auditeur** : une clé `AUDITOR_API_KEY` ouvre l'admin en **lecture seule** (mention « Lecture seule · auditeur » en haut ; boutons d'ajout, de modification, de suppression et de jeton masqués ; l'API refuse de toute façon).

**Page Sécurité** : état de la chaîne du journal d'audit (*Journal intact* ou premier événement en défaut, empreinte de tête, bouton *Revérifier*), présence de chaque terminal (en ligne, vu il y a…, sans jeton, dernière IP) et 200 derniers événements (connexions refusées, jetons, modifications, appels, exports), avec la référence `X-Request-ID`.

**Appel en direct** : la fiche d'un appel ouvert se met à jour seule à chaque scan (« En direct · Alice Exemple vient de scanner ») et à la clôture, sans recharger la page. Bouton *Exporter en CSV* sur chaque appel.

**Jetons des terminaux** : fiche d'un Famoco → *Générer un jeton* (affiché une seule fois, bouton *Copier*), *Renouveler* (l'ancien cesse de fonctionner) ou *Révoquer*. La fiche indique depuis quand le jeton actuel est actif.

Cette interface gère les deux parties existantes. La troisième partie reste non définie et non implémentée.

## Planning et appels

- **Planning** : calendrier Jour (une colonne par salle) / Semaine / Mois. Flèches ‹ › ou touches ←/→, `T` pour aujourd'hui, `J`/`S`/`M` pour changer de vue, « Prochaine activité » pour sauter à la suivante. Clic sur un créneau vide : création d'une activité pré-remplie (jour, heure, salle). Clic sur un jour (en-tête en Semaine, case en Mois) : ouvre la journée. Chaque activité affiche « N inscrits », puis « Appel en cours · présents/inscrits » ou « Appel · présents/inscrits » quand un appel existe.
- **Appels** (partie 3) : liste des appels lancés depuis les terminaux (plus récents d'abord), statut En cours / Terminé, présents, absents, non scannés, recherche et filtre par salle. Clic : détail étudiant par étudiant (Présent avec l'heure du scan, Absent, Non scanné), chargé en direct depuis `GET /attendance-sessions/{id}`.
- L'admin **ne démarre ni ne termine** d'appel : ces actions appartiennent au terminal (l'API refuse ces actions avec la clé d'administration : 403). Pour tester sans terminal : app debug sur émulateur (`docs/FAMOCO_APP.md`) ou requêtes HTTP directes.
- Fiche d'une activité : état de l'appel et bouton « Voir l'appel ». Fiche d'un Famoco : ses derniers appels.

## Retards, hors ligne et corrections (v3)

Dans la fiche d'un appel, chaque étudiant porte ses badges : **Retard** (avec les minutes), **Hors ligne** (carte transmise après coup par le terminal), **Absent justifié**. Le tableau des appels indique « dont N en retard » et « dont N justifiée(s) ».

Sur un appel **terminé**, le bouton **Corriger** (admin seulement, masqué pour l'auditeur) ouvre un petit formulaire : nouvel état (absence justifiée, présent, absent non justifié — seuls les choix qui changent quelque chose sont proposés) et motif obligatoire. La correction s'affiche sous le nom (« Corrigé par admin le … : motif ») ; rien n'est effacé, l'historique complet est disponible par `GET /attendance-sessions/{id}/corrections`. Le journal d'audit affiche « Présence corrigée ».

## Alertes d'absences

Page **Alertes** : les e-mails envoyés automatiquement aux étudiants qui atteignent le seuil d'absences non justifiées, avec leur état (Envoyé, Échec, Non envoyé et la raison, À envoyer). **Voir l'e-mail** affiche le message exact. **Relancer les envois** (admin) renvoie les alertes en échec, par exemple après une panne du serveur de mail. Le formulaire Étudiant accepte une adresse e-mail facultative (EPITECH fictif).

## Encadrants, pointage de sortie, santé du parc (v4)

- **Encadrants** : enregistrer le badge d'un membre de la pédagogie (nom + identifiant du badge), le désactiver quand il part. Le badge complet n'est jamais réaffiché.
- **Fiche d'une activité** : section « Pointage de sortie » avec le bouton Activer / Désactiver (admin).
- **Fiche d'un appel** : « badge Camille Pédago » à l'ouverture et à la clôture, « Sorties pointées », badges *Sans carte* et *Parti N min avant*.
- **Sécurité → Santé du parc** : batterie, NFC, version, alertes par terminal (silencieux, batterie faible avant une activité, NFC désactivé, application ancienne).
- Pour l'auditeur, les boutons d'écriture (encadrants, option de sortie, relance d'e-mails, corrections) sont masqués.

## Appels oubliés et récap du parc (v5)

- Un appel que personne n'a terminé est fermé par le serveur 30 min après la fin de l'activité : « fermé automatiquement » dans la liste des appels et « automatiquement (appel oublié) » dans la fiche.
- **Vue d'ensemble → Récap hebdomadaire du parc** (le tableau de bord) : chiffres de la semaine, terminaux à traiter, menu des semaines précédentes, **Détail** (tableau par terminal + version texte à copier), **Publier maintenant** (admin). Le récap n'est pas envoyé par e-mail.
