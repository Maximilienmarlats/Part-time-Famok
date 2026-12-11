# Audit de sécurité (v6, novembre 2026)

**Périmètre** : API Famoco (y compris le nouveau démarrage par QR-code), API EPITECH fictive, admin web, application Android, Docker / Caddy, dépendances.
**Méthode** : lecture de tout le code serveur, de l'admin et de l'app ; Bandit 1.9.4 ; pip-audit 2.10.1 ; 250 tests serveur et 52 tests JVM de l'app (dont un appel complet contre l'API réelle) ; APK compilé contre Android 6 (API 23) ; parcours réel avec un serveur SMTP local.

**En bref.** L'API était déjà solide (routes toutes authentifiées, périmètres par salle, secrets hachés, SQL paramétré, CSP stricte, journal infalsifiable). Les vraies failles étaient **autour** de l'API : le **terminal posé en salle** (jeton récupérable par un étudiant, HTTP en clair accepté) et quelques réglages de déploiement. Elles sont corrigées, chacune avec un test. Ce qui reste dépend du déploiement : voir la [checklist](#checklist-de-déploiement).

## Constats

| # | Gravité | Constat | Statut |
|---|---|---|---|
| 1 | **Élevée** | **Jeton du terminal volable en 10 secondes** : le code d'accès aux réglages était facultatif. Un étudiant ouvrait les réglages, remplaçait l'adresse du serveur par la sienne et appuyait sur TESTER : le terminal lui envoyait son jeton. Avec ce jeton, il pouvait faire badger n'importe quelle carte (UID) depuis son ordinateur, ouvrir ou terminer l'appel | ✅ corrigé (app) |
| 2 | **Élevée** | **HTTP en clair accepté par l'app** : jeton et numéros de carte lisibles (et modifiables) sur le Wi-Fi | ✅ corrigé (app) |
| 3 | Moyenne | Code d'accès des réglages : **essais illimités** | ✅ corrigé (app) |
| 4 | Moyenne | **Jeton de terminal volé = tout l'historique de la salle** (noms, présences, retards) **et les motifs de correction**, parfois médicaux (donnée de santé, RGPD art. 9) | ✅ corrigé (API) |
| 5 | Moyenne | `SUPERVISOR_BADGE_REQUIRED=true` accepté **sans `AUDIT_KEY`** : badges hachés en SHA-256 simple ; avec une copie de la base, un UID de 4 octets se retrouve en quelques secondes, puis se clone sur une carte vierge | ✅ corrigé : refus de démarrer |
| 6 | Moyenne | L'admin chargeait ses **polices chez Google** : IP des administrateurs envoyée à un tiers à chaque ouverture (jugée contraire au RGPD : LG München, 20/01/2022), et domaine tiers autorisé dans la page qui détient la clé d'administration | ✅ corrigé : polices auto-hébergées, CSP sans aucun tiers |
| 7 | Faible | La doc conseillait `FORWARDED_ALLOW_IPS=172.16.0.0/12` : tout conteneur ou processus local pouvait **usurper l'IP du client** (contourner le blocage par IP, fausser l'audit) | ✅ corrigé : réseau `proxy` dédié, seule l'IP fixe de Caddy est crue |
| 8 | Faible | Image **Caddy 2.8.4** (2024) figée ; compression gzip sur toutes les réponses (famille BREACH sur les réponses à secret, flux `/events` retardé) | ✅ Caddy 2.11.8, compression limitée aux fichiers statiques |
| 9 | Faible | Adresses e-mail venues d'EPITECH utilisées telles quelles : « `a@x.fr, b@y.fr` » = **deux destinataires** | ✅ une seule adresse simple, sinon refus avant envoi (`PEDAGO_EMAIL` aussi) |
| 10 | Info | `EPITECH_API_URL` en `http://` vers une autre machine passait sans avertissement | ✅ avertissement au démarrage |
| 11 | **Élevée** | **Certificat HTTPS** : Let's Encrypt n'est plus reconnu par Android 6 (racine ISRG X1 absente, ancienne chaîne croisée expirée fin 2024) ; `tls internal` n'est pas reconnu par les téléphones du QR-code | ⚠️ à décider au déploiement (voir plus bas) |
| 12 | **Élevée** | `SUPERVISOR_BADGE_REQUIRED=false` par défaut : sans badge, n'importe qui au terminal peut **terminer l'appel en avance** (tous les non-scannés absents, e-mails d'alerte envoyés) ou valider une présence « sans carte » | ⚠️ `true` obligatoire en production |
| 13 | Moyenne | Aucune **durée de conservation** des présences, motifs et IP (RGPD) | ⚠️ à fixer avec le DPO |
| 14 | Moyenne | **Clé d'administration partagée** : pas de comptes nominatifs, qui a fait quoi côté admin n'est pas tracé | 📌 évolution (SSO de l'école) |
| 15 | Faible | Cartes et badges identifiés par leur **UID NFC**, copiable ; jeton de terminal **non lié au matériel** | 📌 évolution (DESFire + SAM, clé Android Keystore) |
| 16 | Faible | Le QR-code prouve l'accès à la boîte mail du responsable, **pas sa présence** dans la salle (tracé : heure + IP) | 📌 évolution (Wi-Fi du campus ou code affiché par le terminal) |
| 17 | Info | `AUDIT_KEY` sert à deux usages (chaîne d'audit et empreintes des badges) | 📌 sous-clés dérivées à la prochaine rotation |

## Corrections apportées

**1 à 3 — Réglages du terminal** (`famoco_app`, version 0.4.0 ; règles en Java pur dans `logic/SettingsRules.java` et `logic/PinGuard.java`, testées dans `SettingsSecurityTest`).
- Le jeton enregistré n'est **jamais réaffiché** (champ vide = le garder) et **jamais envoyé à une nouvelle adresse** : changer l'adresse oblige à ressaisir le jeton.
- Build release : adresse en **`https://` obligatoire** (une ancienne config en `http://` renvoie aux réglages) et **code d'accès obligatoire, 6 chiffres minimum**. Le build debug garde `http://10.0.2.2` pour l'émulateur. Vérifié : le texte de la règle est bien dans le `classes.dex` release, le simulateur n'y est pas.
- **5 codes faux → réglages verrouillés 5 min**, doublé à chaque série (1 h max), compteur conservé au redémarrage de l'app.

**4 — Minimisation pour les terminaux** (`attendance.py`). Un terminal ne lit plus que les appels **en cours ou terminés depuis moins de 25 h** (`max(24 h, OFFLINE_GRACE_HOURS + 1 h)`, assez pour les scans hors ligne) ; au-delà, 404. Le **motif et l'auteur d'une correction ne lui sont jamais envoyés** (le statut effectif, lui, reste visible). Admin et auditeur : inchangé. Test : `test_a_terminal_only_reads_recent_calls_and_never_correction_reasons`.

**5** — `config.py` : `SUPERVISOR_BADGE_REQUIRED=true` sans `AUDIT_KEY` → le serveur refuse de démarrer (c'était un avertissement). Docker l'exigeait déjà.

**6** — DM Sans et Manrope (licence OFL) servies depuis `admin/fonts/` (provenance et empreintes dans `admin/fonts/README.md`). CSP de l'admin : `font-src 'self'`, plus aucun domaine externe. Vérifié dans un vrai navigateur : polices chargées, aucun hôte tiers contacté.

**7, 8** — `compose.yaml` : réseau `proxy` (`PROXY_SUBNET`, défaut `172.30.255.0/29`), Caddy à IP fixe (`PROXY_IP`, `172.30.255.2`), `FORWARDED_ALLOW_IPS` = cette seule IP par défaut. Sans le profil HTTPS, aucun conteneur n'a cette IP : rien n'est cru. `docker/Caddyfile` : `encode` limité à `/admin/*` et `/docs/assets/*`.

**9** — `common/security.valid_address` : exactement une adresse, sans nom affiché, virgule, espace ni retour à la ligne ; contrôlée dans `SmtpMailer.send` **avant** toute connexion.

Le **QR-code de démarrage** (nouveau) a été conçu avec ces mêmes règles : voir [QR_DEMARRAGE.md](QR_DEMARRAGE.md#sécurité-du-mécanisme) (jeton haché à usage unique, page sans JavaScript, rien ne démarre sur un simple GET, jeton masqué dans les journaux…).

## Vérifié, rien à corriger

- Chaque route de l'OpenAPI rejette un appel anonyme (test exhaustif existant), y compris les nouvelles `/start-invitations` ; `/qr/{jeton}` testé à part.
- SQL : Bandit signale 18 « Medium », tous des noms de colonnes **fixés dans le code** (revus un par un ; ceux du QR-code passent en plus par une liste blanche) ; aucun « High ». Aucune valeur de requête dans le SQL.
- pip-audit : **aucune vulnérabilité connue** dans `requirements.txt` (avec `segno`).
- Admin : les ~200 insertions de données dans le HTML passent par `escape()` (ou `textContent`) ; aucun script en ligne ; clé en `sessionStorage`, aucun cookie, donc pas de CSRF.
- Secrets de 256 bits comparés en temps constant, seules les empreintes en base ; erreurs génériques ; corps limité à 64 Kio ; conteneurs non root, en lecture seule, sans capacités.

## Checklist de déploiement

À faire **avant** d'ouvrir le service (complète [SECURITE.md](SECURITE.md#checklist-de-mise-en-production)) :

1. **Certificat (constat 11).** Les terminaux (Android 6) et les téléphones du QR-code doivent tous faire confiance au certificat. Au choix :
   - un certificat d'une autorité **présente dans Android 6** (souvent celui du domaine de l'école, chez un fournisseur commercial) : un seul nom pour tout ;
   - ou **deux noms** dans `docker/Caddyfile` : un pour les terminaux en `tls internal` (autorité de Caddy installée sur les FX200 via FMS), un public en Let's Encrypt pour `PUBLIC_URL` et l'admin.
2. App **release** signée (clé hors du dépôt), adresse `https://`, **code d'accès posé** sur chaque terminal, un jeton par terminal.
3. `.env` : `SUPERVISOR_BADGE_REQUIRED=true` (constat 12) avec les badges de la pédagogie enregistrés ; `HSTS=true` ; `ALLOWED_HOSTS=<nom>` ; `API_DOCS=false` ; `PUBLIC_URL=https://<nom>`.
4. QR-code : `QR_START_REQUIRED=true`, SMTP en STARTTLS/SSL, et **SPF / DKIM / DMARC** sur le domaine de `SMTP_FROM` (les e-mails ne doivent pas être pris pour du hameçonnage, ni imitables). Prévenir les responsables : la page ne demande jamais de mot de passe.
5. Ne **pas** déployer `epitech_api` ; `EPITECH_API_URL` en `https://`, avec une clé en lecture seule.
6. `.env` en droits 600, hors dépôt ; sauvegarde **chiffrée** du volume `famoco-data` ; durée de conservation décidée (constat 13).
7. Supervision : lignes `AUDIT WARNING`, `GET /audit-events/verify` (relever `head` chaque jour).
8. À chaque mise à jour : `pip-audit -r requirements.txt`, reconstruire les images, tenir Caddy à jour.
