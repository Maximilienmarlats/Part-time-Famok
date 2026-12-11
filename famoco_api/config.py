import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from common.config import env_bool
from common.security import parse_keys, valid_address, validate_keys

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
logger = logging.getLogger(__name__)


EMAIL = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    seed_demo: bool = True
    epitech_api_url: str = "http://127.0.0.1:8001"   # URL vue par ce service
    epitech_public_url: str = ""                      # URL de l'EPITECH FICTIF vue par le navigateur (admin) ; vide = aucune
    epitech_timeout: float = 5.0
    scan_early_minutes: int = 15    # activité suggérée au terminal dès N minutes avant son début
    # --- sécurité (voir docs/SECURITE.md)
    admin_api_keys: tuple[str, ...] = ()   # clés de l'administration (Authorization: Bearer) ; obligatoire
    epitech_api_key: str = ""              # clé envoyée à l'API EPITECH (lecture seule suffit)
    api_docs: bool = True                  # /docs, /redoc, /openapi.json
    hsts: bool = False                     # à activer seulement derrière HTTPS
    allowed_hosts: tuple[str, ...] = ()    # vide = tout nom d'hôte accepté
    auth_failures_per_window: int = 20     # échecs d'authentification tolérés par IP…
    auth_failure_window_seconds: int = 300  # …sur cette fenêtre, puis 429
    scans_per_minute: int = 120            # par terminal
    auditor_api_keys: tuple[str, ...] = ()  # clés en LECTURE SEULE (rôle auditeur)
    audit_key: str = ""                     # clé HMAC du journal d'audit chaîné (recommandée)
    live_max_seconds: int = 900             # durée max d'un flux /events avant reconnexion
    live_poll_seconds: float = 1.0          # fréquence de lecture de la base pour le direct
    live_streams_per_client: int = 3        # flux simultanés par appelant…
    live_streams_total: int = 50            # …et au total
    # --- v3
    late_after_minutes: int = 10            # scan plus de N min après le début de l'activité = présence « en retard »
    offline_grace_hours: int = 24           # scan hors ligne accepté jusqu'à N h après la fin de l'appel (s'il a été lu avant)
    # --- alertes d'absences (e-mail à l'étudiant)
    absence_alert_threshold: int = 3        # absences NON justifiées sur la fenêtre déclenchant un e-mail ; 0 = désactivé
    absence_alert_window_days: int = 30     # fenêtre glissante de décompte
    absence_alert_cooldown_days: int = 7    # au plus un e-mail par étudiant sur cette durée (et seulement si nouvelles absences)
    pedago_email: str = ""                  # adresse de la pédagogie : citée dans le message et en Reply-To
    alert_timezone: str = "Indian/Reunion"  # fuseau des dates écrites dans l'e-mail
    smtp_host: str = ""                     # vide = aucun envoi (alertes enregistrées, état « non envoyé »)
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""                     # expéditeur, ex. "Pédagogie EPITECH <noreply@exemple.fr>"
    smtp_security: str = "starttls"         # starttls (587), ssl (465) ou none (serveur local de test uniquement)
    # --- v4
    supervisor_badge_required: bool = False  # true : ouvrir / terminer un appel et valider sans carte exigent un badge encadrant
    early_leave_minutes: int = 10           # pointage de sortie plus de N min avant la fin = départ anticipé
    fleet_silent_hours: int = 2             # terminal (avec jeton) sans nouvelle depuis N h -> alerte « silencieux »
    fleet_low_battery: int = 20             # batterie (hors charge) sous N % avec une activité imminente -> alerte
    fleet_lookahead_hours: int = 3          # « imminente » = dans les N prochaines heures
    min_app_version: str = ""               # ex. 0.3.0 : version minimale attendue de l'app terminal (vide = pas de contrôle)
    # --- v5 : tâches de fond
    jobs_interval_seconds: int = 0          # fréquence des tâches de fond ; 0 = aucune (tests). Défaut serveur : 60
    auto_close_after_minutes: int = 30      # appel encore ouvert N min après la fin de l'activité -> terminé par le serveur ; 0 = jamais
    fleet_report_weekday: int = 1           # récap du parc publié sur le tableau de bord : 1 = lundi … 7 = dimanche, 0 = jamais
    fleet_report_hour: int = 8              # heure de publication (0-23, heure de ALERT_TIMEZONE)
    # --- v6 : démarrage de l'appel par QR-code (voir docs/QR_DEMARRAGE.md)
    qr_start_required: bool = False         # true : l'appel ne s'ouvre qu'après le scan du QR-code envoyé au responsable
    public_url: str = ""                    # adresse du serveur vue depuis un téléphone (lien du QR-code), ex. https://famoco.campus.example

    @property
    def db_path(self) -> Path:
        return self.data_dir / "famoco.sqlite3"

    @property
    def admin_epitech_url(self) -> str:
        # Pas de repli sur EPITECH_API_URL : l'admin envoie sa clé à cette URL. Elle ne doit viser
        # que l'EPITECH fictif, jamais la vraie API (la clé admin y fuirait). Vide = admin sans données EPITECH.
        return self.epitech_public_url.rstrip("/")

    @property
    def admin_epitech_origin(self) -> str:
        parts = urlsplit(self.admin_epitech_url)
        return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""

    def validate(self):
        """Appelée au démarrage du serveur : refuse une configuration non sécurisée."""
        validate_keys("ADMIN_API_KEYS", self.admin_api_keys)
        validate_keys("AUDITOR_API_KEYS", self.auditor_api_keys, required=False)
        for name, keys in (("ADMIN_API_KEYS", self.admin_api_keys), ("AUDITOR_API_KEYS", self.auditor_api_keys)):
            if any(key.startswith("fmc_") for key in keys):
                raise RuntimeError(f"{name} : le préfixe fmc_ est réservé aux jetons terminal")
        if set(self.admin_api_keys) & set(self.auditor_api_keys):
            raise RuntimeError("Une même clé ne peut pas être à la fois admin et auditeur")
        if not 1 <= self.live_max_seconds <= 3600:
            raise RuntimeError("LIVE_MAX_SECONDS doit être entre 1 et 3600")
        if not 0 <= self.late_after_minutes <= 240:
            raise RuntimeError("LATE_AFTER_MINUTES doit être entre 0 et 240")
        if not 0 <= self.offline_grace_hours <= 168:
            raise RuntimeError("OFFLINE_GRACE_HOURS doit être entre 0 et 168")
        if not 0 <= self.absence_alert_threshold <= 50:
            raise RuntimeError("ABSENCE_ALERT_THRESHOLD doit être entre 0 (désactivé) et 50")
        if not 1 <= self.absence_alert_window_days <= 366:
            raise RuntimeError("ABSENCE_ALERT_WINDOW_DAYS doit être entre 1 et 366")
        if not 0 <= self.absence_alert_cooldown_days <= 90:
            raise RuntimeError("ABSENCE_ALERT_COOLDOWN_DAYS doit être entre 0 et 90")
        if self.pedago_email and not valid_address(self.pedago_email):
            raise RuntimeError("PEDAGO_EMAIL n'est pas une adresse e-mail valide")
        if not 0 <= self.early_leave_minutes <= 240:
            raise RuntimeError("EARLY_LEAVE_MINUTES doit être entre 0 et 240")
        if not 1 <= self.fleet_silent_hours <= 168 or not 1 <= self.fleet_lookahead_hours <= 24:
            raise RuntimeError("FLEET_SILENT_HOURS (1-168) ou FLEET_LOOKAHEAD_HOURS (1-24) invalide")
        if not 0 <= self.fleet_low_battery <= 100:
            raise RuntimeError("FLEET_LOW_BATTERY doit être entre 0 et 100")
        if self.min_app_version and not re.fullmatch(r"\d+(\.\d+){0,3}", self.min_app_version):
            raise RuntimeError("MIN_APP_VERSION doit ressembler à 0.3.0")
        if not 0 <= self.jobs_interval_seconds <= 3600:
            raise RuntimeError("JOBS_INTERVAL_SECONDS doit être entre 0 (aucune tâche) et 3600")
        if not 0 <= self.auto_close_after_minutes <= 1440:
            raise RuntimeError("AUTO_CLOSE_AFTER_MINUTES doit être entre 0 (jamais) et 1440")
        if not 0 <= self.fleet_report_weekday <= 7 or not 0 <= self.fleet_report_hour <= 23:
            raise RuntimeError("FLEET_REPORT_WEEKDAY (0 = jamais, 1-7) ou FLEET_REPORT_HOUR (0-23) invalide")
        if self.supervisor_badge_required and not self.audit_key:
            # Sans clé, l'empreinte d'un badge est un SHA-256 simple : avec une copie de la base, un UID de 4 octets
            # se retrouve en quelques secondes par essais successifs (puis se clone sur une carte vierge).
            raise RuntimeError("SUPERVISOR_BADGE_REQUIRED=true exige AUDIT_KEY (empreintes des badges signées)")
        if self.public_url:
            parts = urlsplit(self.public_url)
            if (parts.scheme not in ("https", "http") or not parts.hostname or "@" in parts.netloc
                    or parts.query or parts.fragment or self.public_url.endswith("/")):
                raise RuntimeError("PUBLIC_URL doit ressembler à https://famoco.campus.example (sans / final)")
            if parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1", "::1"):
                logger.warning("PUBLIC_URL en http:// : le lien du QR-code circule en clair (utiliser https://)")
        if self.qr_start_required:
            if not self.public_url:
                raise RuntimeError("QR_START_REQUIRED=true exige PUBLIC_URL (adresse du lien contenu dans le QR-code)")
            if not self.smtp_host:
                raise RuntimeError("QR_START_REQUIRED=true exige SMTP_HOST : sans e-mail, aucun appel ne pourrait s'ouvrir")
            if not self.jobs_interval_seconds:
                logger.warning("QR_START_REQUIRED sans tâches de fond (JOBS_INTERVAL_SECONDS=0) : "
                               "les QR-codes ne partent qu'avec POST /jobs/run")
        if self.smtp_security not in ("starttls", "ssl", "none"):
            raise RuntimeError("SMTP_SECURITY doit valoir starttls, ssl ou none")
        if self.smtp_host:
            if not EMAIL.search(self.smtp_from) or any(c in self.smtp_from for c in "\r\n"):
                raise RuntimeError("SMTP_FROM est obligatoire avec SMTP_HOST (ex. Pédagogie <noreply@exemple.fr>)")
            if not 1 <= self.smtp_port <= 65535:
                raise RuntimeError("SMTP_PORT invalide")
            if self.smtp_security == "none":
                logger.warning("SMTP_SECURITY=none : e-mails envoyés en clair (serveur de test local uniquement)")
        elif self.absence_alert_threshold:
            logger.warning("SMTP_HOST vide : les alertes d'absences sont enregistrées mais aucun e-mail n'est envoyé")
        if self.audit_key:
            validate_keys("AUDIT_KEY", (self.audit_key,))
            if self.audit_key in (*self.admin_api_keys, *self.auditor_api_keys, self.epitech_api_key):
                raise RuntimeError("AUDIT_KEY doit être une clé dédiée")
        else:
            logger.warning("AUDIT_KEY vide : journal d'audit chaîné en SHA-256 simple (non signé)")
        if self.epitech_api_key:
            validate_keys("EPITECH_API_KEY", (self.epitech_api_key,))
            if self.epitech_api_key in (*self.admin_api_keys, *self.auditor_api_keys):
                raise RuntimeError("EPITECH_API_KEY doit être différente des clés d'administration")
        else:
            logger.warning("EPITECH_API_KEY vide : les appels à l'API EPITECH partent sans authentification")
        epitech = urlsplit(self.epitech_api_url)
        if epitech.scheme == "http" and epitech.hostname not in ("localhost", "127.0.0.1", "::1", "epitech"):
            logger.warning("EPITECH_API_URL en http:// hors de la machine : clé EPITECH et données des étudiants "
                           "circulent en clair (utiliser https://)")
        if os.getenv("DEVICE_TOKEN"):
            logger.warning("DEVICE_TOKEN est obsolète et ignoré : chaque terminal a désormais son propre jeton")

    @classmethod
    def from_env(cls):
        return cls(
            Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data"))).resolve(),
            env_bool("SEED_DEMO", True),
            os.getenv("EPITECH_API_URL", cls.epitech_api_url),
            os.getenv("EPITECH_PUBLIC_URL", ""),
            float(os.getenv("EPITECH_TIMEOUT", "5")),
            int(os.getenv("SCAN_EARLY_MINUTES", "15")),
            admin_api_keys=parse_keys(os.getenv("ADMIN_API_KEYS", "")),
            epitech_api_key=os.getenv("EPITECH_API_KEY", "").strip(),
            api_docs=env_bool("API_DOCS", True),
            hsts=env_bool("HSTS", False),
            allowed_hosts=parse_keys(os.getenv("ALLOWED_HOSTS", "")),
            auth_failures_per_window=int(os.getenv("AUTH_FAILURES_PER_WINDOW", "20")),
            auth_failure_window_seconds=int(os.getenv("AUTH_FAILURE_WINDOW_SECONDS", "300")),
            scans_per_minute=int(os.getenv("SCANS_PER_MINUTE", "120")),
            auditor_api_keys=parse_keys(os.getenv("AUDITOR_API_KEYS", "")),
            audit_key=os.getenv("AUDIT_KEY", "").strip(),
            live_max_seconds=int(os.getenv("LIVE_MAX_SECONDS", "900")),
            late_after_minutes=int(os.getenv("LATE_AFTER_MINUTES", "10")),
            offline_grace_hours=int(os.getenv("OFFLINE_GRACE_HOURS", "24")),
            absence_alert_threshold=int(os.getenv("ABSENCE_ALERT_THRESHOLD", "3")),
            absence_alert_window_days=int(os.getenv("ABSENCE_ALERT_WINDOW_DAYS", "30")),
            absence_alert_cooldown_days=int(os.getenv("ABSENCE_ALERT_COOLDOWN_DAYS", "7")),
            pedago_email=os.getenv("PEDAGO_EMAIL", "").strip(),
            alert_timezone=os.getenv("ALERT_TIMEZONE", "Indian/Reunion").strip(),
            smtp_host=os.getenv("SMTP_HOST", "").strip(),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", "").strip(),
            smtp_password=os.getenv("SMTP_PASSWORD", ""),
            smtp_from=os.getenv("SMTP_FROM", "").strip(),
            smtp_security=os.getenv("SMTP_SECURITY", "starttls").strip().lower(),
            supervisor_badge_required=env_bool("SUPERVISOR_BADGE_REQUIRED", False),
            early_leave_minutes=int(os.getenv("EARLY_LEAVE_MINUTES", "10")),
            fleet_silent_hours=int(os.getenv("FLEET_SILENT_HOURS", "2")),
            fleet_low_battery=int(os.getenv("FLEET_LOW_BATTERY", "20")),
            fleet_lookahead_hours=int(os.getenv("FLEET_LOOKAHEAD_HOURS", "3")),
            min_app_version=os.getenv("MIN_APP_VERSION", "").strip(),
            jobs_interval_seconds=int(os.getenv("JOBS_INTERVAL_SECONDS", "60")),
            auto_close_after_minutes=int(os.getenv("AUTO_CLOSE_AFTER_MINUTES", "30")),
            fleet_report_weekday=int(os.getenv("FLEET_REPORT_WEEKDAY", "1")),
            fleet_report_hour=int(os.getenv("FLEET_REPORT_HOUR", "8")),
            qr_start_required=env_bool("QR_START_REQUIRED", False),
            public_url=os.getenv("PUBLIC_URL", "").strip(),
        )
