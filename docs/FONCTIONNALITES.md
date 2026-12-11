# Fonctionnalités ajoutées (v3, alertes, v4, v5, v6) — guide d'utilisation

Ce guide décrit, pour chaque fonctionnalité ajoutée après la v2 : **à quoi elle sert**, **comment l'utiliser** (terminal, administration), **comment la régler** et **où elle est dans le code**. Le détail des routes est dans [API.md](API.md), les tables dans [DATABASE.md](DATABASE.md), la sécurité dans [SECURITE.md](SECURITE.md).

| Fonctionnalité | Terminal | Admin | Réglage principal |
|---|---|---|---|
| [Mode hors ligne](#1-mode-hors-ligne) | file locale des scans | badge « Hors ligne » | `OFFLINE_GRACE_HOURS` |
| [Retard](#2-statut-en-retard) | « VALIDÉE · EN RETARD » | badge « Retard », stats, CSV | `LATE_AFTER_MINUTES` |
| [Justification d'absence](#3-justification--correction-dabsence) | — | bouton « Corriger » | — |
| [Alertes d'absences par e-mail](#4-alertes-dabsences-par-e-mail) | — | page **Alertes** | `ABSENCE_ALERT_*`, `SMTP_*`, `PEDAGO_EMAIL` |
| [Carte oubliée (sans carte)](#5-carte-oubliée--présence-sans-carte) | bouton **SANS CARTE** | badge « Sans carte » | (badge encadrant) |
| [Badge encadrant](#6-badge-encadrant) | fenêtre « Badge encadrant » | page **Encadrants** | `SUPERVISOR_BADGE_REQUIRED` |
| [Pointage de sortie](#7-pointage-de-sortie) | bouton **MODE SORTIE** | option dans la fiche activité | `EARLY_LEAVE_MINUTES` |
| [Santé du parc](#8-santé-du-parc) | envoi automatique | page **Sécurité** → Santé du parc | `FLEET_*`, `MIN_APP_VERSION` |
| [Sécurisation](#9-sécurisation-de-lapi) | — | — | profil HTTPS, `HSTS`, `ALLOWED_HOSTS` |
| [Fermeture automatique des appels oubliés](#10-fermeture-automatique-des-appels-oubliés) | bascule seule sur le résumé | « fermé automatiquement » | `AUTO_CLOSE_AFTER_MINUTES` |
| [Récap hebdo du parc](#11-récap-hebdomadaire-du-parc) | — | panneau sur la Vue d'ensemble | `FLEET_REPORT_*` |
| [Démarrage par QR-code (v6)](#12-démarrage-de-lappel-par-qr-code-v6) | « En attente du responsable » | fiche activité : état du QR-code, Renvoyer | `QR_START_REQUIRED`, `PUBLIC_URL` |

Toutes ces fonctions sont rétrocompatibles : un terminal v0.2 continue de fonctionner avec le serveur (champs nouveaux ignorés), sauf si `SUPERVISOR_BADGE_REQUIRED=true` (il ne sait pas présenter de badge).

---

## 1. Mode hors ligne

**Problème.** Sans réseau, une carte lue était perdue (« SCAN NON ENREGISTRÉ ») et l'étudiant devait revenir.

**Fonctionnement.** Le terminal garde la carte et son heure de lecture, affiche l'écran bleu « ✓ ENREGISTRÉE HORS LIGNE » et la renvoie seul toutes les 15 s. La file survit au redémarrage du terminal. « TERMINER L'APPEL » l'envoie d'abord, et refuse de terminer s'il en reste (sinon ces étudiants seraient absents). Le serveur borne l'heure envoyée (entre l'ouverture de l'appel et maintenant). Si l'appel a été terminé entre-temps par un autre terminal, une carte lue **avant** la fin est ajoutée en correction « présent » (pendant `OFFLINE_GRACE_HOURS`, 24 h).

**Limite.** L'appel doit avoir été ouvert avec le réseau. Les sorties (§ 7) ne sont pas mises en file.

**Code.** `famoco_app/…/logic/OfflineQueue.java`, `OfflineFlush.java`, `OfflineStore.java` ; serveur : `AttendanceService.scan` (`scanned_at`).

## 2. Statut « en retard »

Carte lue plus de `LATE_AFTER_MINUTES` (10) après le début de l'activité → présence **en retard** (minutes figées au scan). Terminal : « ✓ VALIDÉE · EN RETARD ». Admin : badge Retard, « dont N en retard », colonne `retard_min` du CSV, compteur `late` des statistiques.

## 3. Justification / correction d'absence

Sur un appel **terminé**, l'admin clique **Corriger** sur un étudiant : absence justifiée, présence reconnue ou retour à absent, avec un **motif obligatoire**. Rien n'est effacé : la correction s'ajoute (table en ajout seul), la plus récente fait foi, l'historique reste consultable (`GET /attendance-sessions/{id}/corrections`). Une absence justifiée ne fait pas baisser le taux de présence et ne compte pas pour les alertes d'absences. Le motif (parfois médical) n'est pas recopié dans le journal d'audit.

## 4. Alertes d'absences par e-mail

À la fin d'un appel, un étudiant qui atteint `ABSENCE_ALERT_THRESHOLD` (3) absences **non justifiées** sur `ABSENCE_ALERT_WINDOW_DAYS` (30) jours reçoit un e-mail l'invitant à se rapprocher de la pédagogie (réponses vers `PEDAGO_EMAIL`). Au plus un e-mail par `ABSENCE_ALERT_COOLDOWN_DAYS` (7), et seulement s'il y a de nouvelles absences. L'e-mail part après la réponse au terminal ; une panne SMTP est retentée. Page **Alertes** : état de chaque e-mail, aperçu du texte exact, relance des échecs.

**Mise en route.** Renseigner `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `PEDAGO_EMAIL`. Sans `SMTP_HOST`, les alertes sont visibles dans l'admin mais rien n'est envoyé. Test local : `python -m aiosmtpd -n -l 127.0.0.1:8025` et `SMTP_HOST=127.0.0.1 SMTP_PORT=8025 SMTP_SECURITY=none`.

**À vérifier.** L'adresse vient de l'API EPITECH (`GET /students/{id}`, champ `email`). La vraie API devra la fournir, sinon adapter `get_student` dans `famoco_api/epitech_client.py`.

## 5. Carte oubliée / présence sans carte

**Terminal.** Pendant l'appel, bouton **SANS CARTE** → saisir une partie du nom (accents et majuscules ignorés ; vide = tous les non-scannés) → choisir l'étudiant → présenter le **badge encadrant** si le serveur l'exige. L'écran affiche « Présence validée sans carte ».

**Règles serveur.** `POST /attendance-sessions/{id}/manual` : appel ouvert seulement (après la fin : correction depuis l'admin), étudiant de la liste de l'appel uniquement (404 sinon), retard calculé comme pour une carte. La présence porte `method: manual` et l'encadrant qui l'a validée ; événement `attendance.manual` dans le journal d'audit. Admin : badge « Sans carte », colonne `methode` du CSV, compteur `manual` des statistiques.

## 6. Badge encadrant

**But.** Seul un membre de la pédagogie peut ouvrir un appel, le terminer et valider une présence sans carte.

**Mise en route.**
1. Admin → **Encadrants** → nom + identifiant du badge (tel que lu par le terminal, l'UID NFC). Le badge n'est **jamais stocké en clair** (empreinte HMAC-SHA256 avec `AUDIT_KEY`) ; seuls ses 4 derniers caractères restent visibles.
2. `SUPERVISOR_BADGE_REQUIRED=true` dans `.env`, redémarrer.

**Effet sur le terminal.**
- Choix de l'activité → COMMENCER : fenêtre « Badge encadrant » ; l'encadrant présente son badge. Rejoindre un appel **déjà ouvert** (2ᵉ terminal, reprise) ne demande rien.
- Connexion automatique : au lieu d'ouvrir l'appel tout seul, le terminal affiche « Badgez votre carte encadrant pour ouvrir « … » ».
- TERMINER L'APPEL et SANS CARTE demandent aussi le badge. Fermer la fenêtre sans badge laisse l'appel ouvert.

**Sécurité.** 5 badges refusés par terminal en 5 minutes → 429 (même le bon badge, pendant 5 min) et événement `supervisor.badge_refused`. Un encadrant parti est **désactivé** (jamais supprimé : il reste cité par les appels passés) ; son badge est refusé immédiatement. Changer `AUDIT_KEY` oblige à réenregistrer les badges.

Sans `SUPERVISOR_BADGE_REQUIRED`, le badge est facultatif (mais vérifié s'il est présenté) : c'est le réglage par défaut pour le développement. **En production : `true`.**

## 7. Pointage de sortie

**But.** Repérer les départs anticipés.

**Mise en route.** Admin → fiche de l'activité → **Activer le pointage de sortie** (option Famoco, Famoco n'écrit jamais chez EPITECH). Effet immédiat, même sur un appel en cours.

**Terminal.** Un bouton **MODE SORTIE** apparaît sur l'écran d'appel. En mode sortie (écran violet), chaque carte enregistre la sortie : « ✓ SORTIE ENREGISTRÉE », ou « ⚠ DÉPART ANTICIPÉ » si elle a lieu plus de `EARLY_LEAVE_MINUTES` (10) avant la fin. Refusé si l'étudiant n'est pas entré, déjà sorti, ou l'appel terminé. **MODE ENTRÉE** revient à l'appel.

**Admin.** « Sorties pointées : N dont M départ(s) anticipé(s) », badge « Parti N min avant », colonnes `sortie_utc` et `depart_anticipe_min` du CSV, compteur `early_leave` des statistiques.

## 8. Santé du parc

**Terminal.** Toutes les 5 minutes (écrans d'accueil, de choix et d'appel), l'application envoie batterie, charge, état du NFC et version (`POST /famocos/{id}/heartbeat`). Aucun identifiant matériel n'est envoyé.

**Admin → Sécurité → Santé du parc.** Par terminal : présence, batterie, NFC, version, alertes :

| Alerte | Quand | Réglage |
|---|---|---|
| Silencieux | terminal avec jeton sans nouvelle depuis 2 h | `FLEET_SILENT_HOURS` |
| Batterie faible avant une activité | < 20 % hors charge et une activité de sa salle dans les 3 h | `FLEET_LOW_BATTERY`, `FLEET_LOOKAHEAD_HOURS` |
| Batterie critique | ≤ 10 % hors charge | — |
| NFC désactivé | aucune carte ne pourra être lue | — |
| Application ancienne | version < `MIN_APP_VERSION` | `MIN_APP_VERSION` |
| Sans jeton | information : le terminal ne peut pas servir | — |

API : `GET /fleet/health` (admin, auditeur).

## 9. Sécurisation de l'API

Voir [SECURITE.md](SECURITE.md#revue-de-sécurité-v4). En résumé : chaque route est testée contre un appel anonyme (test exhaustif sur l'OpenAPI), les nouvelles routes déclarent explicitement leur rôle, les badges sont hachés et limités, analyse statique (Bandit) et audit des dépendances (pip-audit, une vulnérabilité `certifi` corrigée), liste blanche des tables sans `assert`, et un **profil HTTPS** prêt à l'emploi (`docker compose --profile https up -d`, Caddy).

## 10. Fermeture automatique des appels oubliés

**Problème.** Si personne ne touche « TERMINER », l'appel restait ouvert indéfiniment : pas d'absents, donc pas d'alertes d'absences ni de statistiques justes.

**Fonctionnement.** Une tâche de fond du serveur (toutes les `JOBS_INTERVAL_SECONDS`, 60 s) termine tout appel encore ouvert `AUTO_CLOSE_AFTER_MINUTES` (30) après la fin de son activité, avec exactement les mêmes règles que TERMINER : liste des inscrits relue chez EPITECH, non-scannés → absents, en une transaction. Pas de badge encadrant pour cette fermeture-là (c'est le serveur). L'appel porte `auto_closed: true` ; journal d'audit : `session.closed` par `system`, `{"auto": true}`. Les alertes d'absences sont vérifiées puis envoyées dans le même tour. EPITECH injoignable : l'appel reste ouvert, nouvel essai au tour suivant.

**Côté terminal.** Rien à faire : à son prochain rafraîchissement (15 s), l'écran d'appel voit l'appel terminé, envoie ses éventuelles cartes hors ligne (acceptées si lues avant la fin) et affiche le résumé.

**Admin.** « fermé automatiquement » dans la liste des appels et dans la fiche ; `POST /jobs/run` (admin) lance un tour tout de suite. `AUTO_CLOSE_AFTER_MINUTES=0` désactive la fonction.

## 11. Récap hebdomadaire du parc

**But.** Chaque semaine, un récap de l'état des Famoco publié sur le **tableau de bord** de l'admin (page **Vue d'ensemble**). Pas d'e-mail : choix de l'équipe, pour ne pas surcharger les boîtes de la pédagogie.

**Quand.** Le `FLEET_REPORT_WEEKDAY` (1 = lundi ; 0 = jamais) à partir de `FLEET_REPORT_HOUR` (8 h, heure de `ALERT_TIMEZONE`), une seule fois par semaine (même après un redémarrage). Il couvre les 7 jours précédant la publication. Serveur arrêté tout ce jour-là : pas de récap automatique cette semaine, « Publier maintenant » reste possible.

**Sur le tableau de bord.** Un panneau en haut de la Vue d'ensemble :
- les chiffres de la semaine : alertes en cours, appels, appels oubliés fermés automatiquement, cartes lues, scans hors ligne, présences sans carte, échecs de connexion ;
- **À traiter** : terminaux silencieux, batterie faible (même sans activité imminente), batterie critique, NFC désactivé, application ancienne — ou « Tous les terminaux en service sont en ordre » ;
- un menu pour revoir les **semaines précédentes** ;
- **Détail** : tableau par terminal (dernière présence, batterie, NFC, version, appels, cartes, hors ligne, sans carte, alertes) et version texte à copier ;
- **Publier maintenant** (admin) : récap des 7 derniers jours, en plus du récap automatique.

Aucune donnée d'étudiant : seulement des compteurs et l'état du matériel. API : `GET /fleet/reports` (historique), `/fleet/reports/latest`, `/fleet/reports/{id}`, `/fleet/reports/preview`, `POST /fleet/reports` (admin).

## 12. Démarrage de l'appel par QR-code (v6)

**But.** Plus d'appel ouvert tout seul : des étudiants badgeaient puis repartaient, et une activité « commençait » sans personne.

**Fonctionnement.** 15 min avant l'activité, son responsable (adresse fournie par EPITECH, à défaut `PEDAGO_EMAIL`) reçoit un e-mail avec un QR-code. Il le scanne avec son téléphone et appuie sur « Démarrer l'appel » : le terminal de la salle ouvre alors l'appel (en moins de 10 s). Avant, le terminal affiche « En attente du responsable » et ne lit aucune carte. Personne ne lance l'appel : aucun appel, donc aucun absent. Responsable en retard : le retard des étudiants se compte depuis le lancement.

**Mise en route.** `QR_START_REQUIRED=true`, `PUBLIC_URL=https://…` (adresse vue depuis un téléphone) et `SMTP_*`. Guide complet, sécurité et limites : [QR_DEMARRAGE.md](QR_DEMARRAGE.md).

## 13. Reste à faire

- **API commune de Raphaël** : pas encore branchée (adresse, format et authentification inconnus). Le point d'entrée est `famoco_api/epitech_client.py` (contrat `EpitechClient`) si elle remplace ou complète l'API EPITECH.
- Essais sur un vrai FX200 : badge et cartes réelles (UID), mode avion pendant un appel, lecture du badge dans la fenêtre encadrant.
