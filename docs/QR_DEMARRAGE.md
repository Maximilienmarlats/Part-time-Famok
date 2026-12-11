# Démarrage de l'appel par QR-code (v6)

Option `QR_START_REQUIRED` (désactivée par défaut : sans elle, rien ne change).

## Le problème

Le terminal ouvrait l'appel **tout seul**, 15 minutes avant l'activité (connexion automatique). Deux dérives :

- des étudiants badgeaient en avance puis repartaient, sans que personne ne les voie ;
- une activité « commençait » même si personne n'était là pour la faire (responsable absent, séance annulée).

## Ce qui se passe maintenant

```mermaid
sequenceDiagram
    participant J as Tâche de fond (Famoco)
    participant R as Responsable (téléphone)
    participant F as famoco_api
    participant T as Terminal de la salle
    Note over T: écran de choix : « En attente du responsable… »<br/>aucune carte n'est lue
    J->>R: 15 min avant : e-mail avec un QR-code personnel
    R->>F: scanne le QR-code → GET /qr/{jeton} (n'ouvre rien)
    R->>F: appuie sur « Démarrer l'appel » → POST /qr/{jeton}
    T->>F: connexion automatique (toutes les 10 s pendant l'attente)
    F-->>T: appel ouvert → écran d'appel, les étudiants badgent
```

1. **15 min avant le début** (`SCAN_EARLY_MINUTES`), la tâche de fond (`famoco_api/qr_start.py`, toutes les `JOBS_INTERVAL_SECONDS`) envoie un e-mail au **responsable de l'activité**, pour chaque activité d'une salle équipée d'un Famoco. L'e-mail contient un **QR-code** et le même lien en clair.
2. Le responsable **scanne le QR-code avec l'appareil photo de son téléphone** (ou ouvre le lien). La page affiche l'activité, la salle, l'horaire et un bouton **« Démarrer l'appel maintenant »**.
3. Après l'appui, le terminal de la salle **ouvre l'appel** (connexion automatique, ou COMMENCER). Les étudiants badgent normalement.
4. Avant l'appui : le terminal reste sur l'écran de choix avec le bandeau « En attente du responsable : l'appel de « … » s'ouvre dès qu'il a scanné le QR-code reçu par e-mail ». COMMENCER répond la même chose. **Aucune carte ne peut être lue** : badger puis partir avant l'arrivée du responsable est impossible.
5. **Personne ne lance l'appel** (responsable absent, séance annulée) : aucun appel n'est créé, donc **personne n'est compté absent** et aucune alerte d'absence ne part. L'admin voit « Expiré : l'appel n'a pas été lancé ».
6. **Responsable en retard** : un étudiant qui l'attendait n'est pas « en retard ». Le retard (`LATE_AFTER_MINUTES`) se compte depuis le lancement s'il a lieu après l'heure prévue.

Le badge encadrant (`SUPERVISOR_BADGE_REQUIRED`) n'est plus demandé pour **ouvrir** l'appel quand le QR-code est actif (c'est le QR-code qui autorise) ; il reste exigé pour **terminer** l'appel et pour la présence sans carte.

## Qui reçoit l'e-mail

Le responsable est une donnée du **planning EPITECH** : champ `responsable_email` de l'activité (`GET /activities/{id}`), comme l'adresse des étudiants pour les alertes d'absences.

| Cas | Destinataire |
|---|---|
| L'activité a un `responsable_email` | ce responsable |
| Pas de responsable | `PEDAGO_EMAIL` (la pédagogie) |
| Ni l'un ni l'autre | personne : invitation « non envoyée », le terminal affiche « aucun responsable renseigné… Prévenez la pédagogie » |

- **EPITECH fictif** : champ ajouté (migration `epitech_api/database/003_activity_responsable.sql`, schéma, données de démo) et saisie dans l'admin (Planning → créer une activité → « E-mail du responsable »).
- **Vraie API EPITECH** : elle devra fournir le responsable de chaque activité. S'il a un autre nom ou une autre forme, adapter `_activity` dans `famoco_api/epitech_client.py` (une seule ligne).

## Mise en route

```bash
# .env
QR_START_REQUIRED=true
PUBLIC_URL=https://famoco.campus.example   # adresse du serveur vue depuis un TÉLÉPHONE (lien du QR-code)
SMTP_HOST=… SMTP_PORT=587 SMTP_USER=… SMTP_PASSWORD=… SMTP_FROM="Pédagogie EPITECH <noreply@exemple.fr>"
PEDAGO_EMAIL=pedagogie@exemple.fr           # destinataire de repli (facultatif)
```

Le serveur **refuse de démarrer** avec `QR_START_REQUIRED=true` sans `PUBLIC_URL` ou sans `SMTP_HOST` (sinon aucun appel ne pourrait jamais s'ouvrir). `PUBLIC_URL` en `http://` hors de `localhost` : avertissement au démarrage.

**Essai en local** (sans vrai serveur de mail) :

```bash
python -m aiosmtpd -n -l 127.0.0.1:8025      # affiche les e-mails reçus
# Famoco : QR_START_REQUIRED=true PUBLIC_URL=http://localhost:8000 SMTP_HOST=127.0.0.1 SMTP_PORT=8025
#          SMTP_SECURITY=none SMTP_FROM="Famoco <noreply@famoco.example>"
```

Créer une activité qui commence dans moins de 15 min en A101 (responsable : une adresse de test), ouvrir l'app du terminal 1 : bandeau d'attente. Dans la minute, l'e-mail arrive (ou `POST /jobs/run` pour forcer un tour). Ouvrir le lien dans un navigateur, appuyer sur « Démarrer l'appel » : le terminal ouvre l'appel en moins de 10 s.

## Ce que voit chacun

| Qui | Quoi |
|---|---|
| Terminal (app 0.4.0) | bandeau d'attente, revérifié toutes les 10 s (30 s sinon) ; l'appel s'ouvre seul après l'appui du responsable. Une app 0.3.0 fonctionne aussi (vérifie toutes les 30 s, pas de bandeau) |
| Responsable | e-mail « Lancer l'appel : … » (QR-code + lien), page de démarrage sur le téléphone, puis « C'est parti » |
| Admin → fiche de l'activité | responsable, état du QR-code (pas encore envoyé, envoyé à `c…@pedago.example`, échec, lancé à HH:MM depuis l'IP …, expiré) et **Renvoyer le QR-code** |
| Admin → fiche de l'appel | « QR-code scanné par le responsable à HH:MM » |
| Journal d'audit | `qr_start.sent`, `.failed`, `.skipped`, `.resent`, `.confirmed` (avec l'IP du téléphone), `.refused` (lien inconnu) |

## Sécurité du mécanisme

| Risque | Parade |
|---|---|
| Deviner ou fabriquer un lien | jeton aléatoire de 256 bits (`secrets.token_urlsafe(32)`) ; un lien inconnu compte comme un échec d'authentification (20 par IP / 5 min, puis 429) et est audité |
| Fuite de la base | seule l'**empreinte SHA-256** du jeton est stockée ; l'adresse du responsable n'est **pas** stockée (relue chez EPITECH à chaque envoi), seulement sa version masquée |
| Lien réutilisé, transféré tard, ou volé dans un vieil e-mail | lié à **une** activité, valable de 15 min avant le début jusqu'à la fin, **une seule fois** (trigger SQL : une confirmation est définitive) ; « Renvoyer » génère un nouveau jeton et l'ancien cesse de fonctionner |
| Antivirus de messagerie / aperçu de lien qui « clique » | `GET /qr/{jeton}` n'ouvre **rien** ; seul le bouton (`POST`) confirme |
| Jeton dans les journaux | le journal d'accès d'uvicorn et les erreurs 500 affichent `/qr/<jeton masqué>` |
| Page piégée (XSS, clickjacking, cache) | HTML rendu par le serveur et échappé, **aucun JavaScript**, CSP `default-src 'none'` (style autorisé par son empreinte), `frame-ancestors 'none'`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `noindex` |
| Lien piégé par l'en-tête Host | le lien est construit avec `PUBLIC_URL`, jamais avec la requête |
| Un terminal apprend l'adresse du responsable | jamais renvoyée aux terminaux (testé) |
| Injection dans l'e-mail | objet sans caractère de contrôle, HTML échappé, **une seule** adresse sans nom ni virgule (sinon refus avant l'envoi) |
| Hameçonnage (faux e-mail « Lancer l'appel ») | l'e-mail rappelle l'adresse de la page et qu'elle ne demande **jamais** de mot de passe |

**Limite à connaître.** Le QR-code prouve que l'appel est lancé par quelqu'un qui **lit la boîte du responsable**, pas qu'il est **dans la salle** : un responsable peut le lancer à distance. C'est tracé (heure + IP du téléphone dans la fiche et le journal). Pour prouver la présence, deux évolutions simples : n'accepter la confirmation que depuis le Wi-Fi du campus (liste de réseaux), ou faire saisir sur la page un code affiché par le terminal.

**Si le serveur de mail tombe**, aucun appel ne s'ouvre (5 essais automatiques, puis « Renvoyer » dans l'admin). Le temps de la panne : `QR_START_REQUIRED=false` et redémarrer.

## Fichiers modifiés

| Fichier | Changement |
|---|---|
| `famoco_api/qr_start.py` (nouveau) | envoi (tâche de fond), jeton, contenu de l'e-mail + QR-code, validation du lien, renvoi |
| `famoco_api/qr_pages.py` (nouveau) | pages HTML du téléphone (prêt, lancé, trop tôt, expiré, invalide) |
| `famoco_api/database/011_qr_start.sql` (nouveau) | table `start_invitations` (+ triggers), colonne `attendance_sessions.qr_confirmed_at` |
| `famoco_api/attendance.py` | `start()` refuse (409) tant que le QR-code n'est pas scanné ; `auto_connect()` renvoie `qr_required` ; retard compté depuis le lancement tardif |
| `famoco_api/routes.py`, `main.py`, `schemas.py`, `jobs.py`, `config.py` | routes `/qr/{jeton}` (publiques) et `/start-invitations` (admin), réglages, étape de la tâche de fond |
| `famoco_api/epitech_client.py` | lit `responsable_email` de l'activité |
| `famoco_api/absence_alerts.py` | `SmtpMailer.send` accepte une version HTML avec image intégrée (QR-code) |
| `common/security.py`, `common/api.py` | jeton masqué dans les journaux |
| `epitech_api/…` | champ `responsable_email` (migration 003, schéma, démo) |
| `famoco_app/…` (0.4.0) | `Models.AutoConnect.waitsForQrCode()`, bandeau d'attente + vérification toutes les 10 s (`ActivityChoiceActivity`) |
| `admin/…` | champ responsable, section « Démarrage par QR-code » de la fiche activité, bouton Renvoyer, libellés d'audit |
| `requirements.txt` | `segno==1.6.6` (génération du QR-code, pur Python, sans dépendance) |

Tests : `tests/test_qr_start.py` (17 tests : parcours complet, option désactivée = comportement inchangé, jeton haché et remplacé au renvoi, fenêtre de validité, liens inconnus limités, repli sur la pédagogie, panne SMTP, retard, droits, en-têtes et échappement de la page, journaux) et `famoco_app/…/V6QrStartTest.java`. Vérifié aussi de bout en bout avec un vrai serveur SMTP local : le QR-code de l'e-mail, décodé par `zbarimg`, redonne exactement le lien.
