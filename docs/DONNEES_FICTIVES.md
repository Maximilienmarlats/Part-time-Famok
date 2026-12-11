# Jeu de données fictif réaliste

`scripts/fake_data.py` remplit les deux bases avec un campus crédible **autour de la date du jour** : planning de six semaines, appels passés et en cours, corrections, alertes, santé du parc, récaps hebdomadaires et journal d'audit. Les données de démo (`demo.json`) restent en place ; le jeu fictif s'y ajoute.

Toutes les données sont inventées : noms générés, adresses en `.example` (domaine réservé, RFC 2606), **aucun e-mail réel n'est envoyé**.

## Lancer

Bases **neuves** (seulement les données de démo). L'EPITECH fictif doit tourner, le serveur Famoco doit être **arrêté** : ses tâches de fond fermeraient les appels passés pendant leur création.

```bash
# Local (sans Docker), depuis la racine, venv activé — EPITECH fictif lancé comme dans le README (terminal 1)
set -a; . ./.env; set +a
python -m scripts.fake_data          # ~45 s ; puis démarrer Famoco (terminal 2 du README)

# Docker
docker compose up -d epitech
docker compose stop famoco
docker compose run --rm famoco python -m scripts.fake_data --famoco-url http://famoco:8000
docker compose up -d famoco
```

Le script vérifie qu'aucun serveur ne répond sur `--famoco-url` (défaut `http://127.0.0.1:8000`) ; `--force` saute cette vérification si un autre service occupe ce port. Il refuse une base Famoco déjà remplie (marqueur `fake-v1`) ou qui n'est plus neuve.

Pour montrer toutes les alertes du parc, mettre `MIN_APP_VERSION=0.4.0` dans `.env` (le terminal de B201 est resté en 0.3.0). `PEDAGO_EMAIL` rend les aperçus d'e-mails plus parlants.

## Contenu

| Domaine | Ce qui est créé |
|---|---|
| Salles | A101, A102, B201 (démo) + **A103** (soutenances ; son terminal n'a pas de jeton : aucun appel possible), **B202**, **Hub Innovation**, **Lab Réseaux** |
| Étudiants | 48 nouveaux + les 4 de la démo, en trois promotions (Tek1, Tek2, Tek3). Carte = UID NFC de 7 octets (`04…`, comme le lit le terminal), e-mail `prenom.nom@etudiants.example` (quelques-uns sans adresse) |
| Cours | 4 semaines passées et 2 à venir, deux créneaux par jour ouvré et par promotion (08:30, 10:45, 13:30, 15:45, heure de La Réunion), soutenances du vendredi en A103, hackathon Tek3 le samedi précédent ; responsables en `@pedago.example` |
| Terminaux | 8 : les 4 de la démo, 3 nouveaux, et un terminal de prêt sans jeton. Les jetons émis ne sont jamais affichés : pour brancher l'app ou l'émulateur, en générer un dans l'admin (Famoco → fiche → Renouveler le jeton) |
| Encadrants | 4 badges, dont un désactivé il y a 5 jours |
| Appels | Un par cours passé dans une salle équipée (quelques-uns jamais lancés), ouvert 2 à 12 min avant le début : arrivées à l'heure ou **en retard**, **scans hors ligne** (coupure Wi-Fi), **présences sans carte**, **pointage de sortie** (suivis de projet et soutenances) avec départs anticipés, quelques **appels oubliés fermés par le serveur** 30 min après la fin. Les cours en cours au moment du lancement ont leur **appel ouvert**, scans jusqu'à « maintenant » : le direct de l'admin fonctionne |
| Corrections | 1 à 3 jours après chaque appel : absences justifiées (certificat médical, alerte cyclonique, grève des transports…) et présences reconnues |
| Alertes d'absences | Décidées par la vraie règle du service (3 absences non justifiées sur 30 jours, au plus une par semaine) ; deux étudiants « fragiles » par promotion. E-mails simulés (une panne SMTP simulée montre les échecs puis la reprise) ; un étudiant fragile sans adresse : « non envoyé » |
| Parc | Une histoire cohérente : NFC coupé sur A102 le week-end précédent (récap du lundi), batterie non rechargée sur Lab Réseaux ce week-end (récap de ce lundi), B202 éteint depuis la veille au soir (« silencieux »), NFC de A102 coupé depuis 13 h, B201 en application 0.3.0, Hub en charge |
| Récaps du parc | Chaque lundi à 8 h (tâche de fond simulée) et un publié à la demande le matin même |
| Journal d'audit | Création des terminaux, jetons, appels, corrections, alertes, échecs de connexion, changement d'IP, badges refusés, exports CSV, **daté au fil de la simulation** et chaîné avec `AUDIT_KEY` : la page Sécurité affiche « Journal intact » |

## Comment c'est fait

- **EPITECH** : par son API HTTP, avec la clé d'administration, comme l'admin web.
- **Famoco** : par le **code du service lui-même** (`AttendanceService`, `AbsenceAlerts`, `fleet_report`…) avec une **horloge simulée** qui rejoue les quatre dernières semaines dans l'ordre chronologique. Les mêmes règles que pour un vrai terminal s'appliquent (fenêtre d'ouverture de l'appel, retards, hors ligne, corrections en ajout seul, triggers SQLite) : une action refusée est affichée.
- Graine aléatoire fixe : pour une même date, le même jeu de données.
- Test : `tests/test_fake_data.py` rejoue tout en mémoire au jeudi 19/11/2026 à 14:30 et vérifie la cohérence (fenêtres d'appel, aucun « non scanné » après clôture, journal intact et signé, histoire du parc, refus d'un second remplissage).

## Recommencer

Repartir de **bases vides**. Attention : cela efface **toutes** les données locales, de façon irréversible.

```bash
# Local : arrêter les deux serveurs, puis
rm -f data/epitech.sqlite3 data/famoco.sqlite3
# relancer l'EPITECH fictif (il recrée la démo), puis python -m scripts.fake_data, puis Famoco

# Docker
docker compose down -v               # efface les volumes epitech-data et famoco-data
```

## Limites

- Les données vieillissent : une semaine plus tard, le « jour J » du jeu est passé. Recommencer pour recentrer sur la date du jour.
- Après le remplissage, c'est le vrai serveur qui prend le relais : sans `SMTP_HOST`, les nouvelles alertes sont « non envoyées » ; les appels ouverts sont fermés automatiquement 30 min après la fin du cours.
- Aucun vrai terminal n'est branché : la page Famoco affiche « vu il y a … ».
