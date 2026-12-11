"""Tâches de fond du serveur Famoco (un thread, toutes les JOBS_INTERVAL_SECONDS, 60 s par défaut ; 0 = aucune).

À chaque tour :
0. (QR_START_REQUIRED) envoi du QR-code de démarrage au responsable de chaque activité qui commence (qr_start.py) ;
1. fermeture automatique des appels oubliés (AUTO_CLOSE_AFTER_MINUTES après la fin de l'activité) ;
2. envoi des e-mails d'alerte d'absences en attente (ceux créés par ces fermetures, et les échecs à retenter) ;
3. publication du récap hebdomadaire du parc sur le tableau de bord, le bon jour à la bonne heure (FLEET_REPORT_*).

Chaque étape est isolée : une erreur est journalisée et n'empêche ni les suivantes ni le tour suivant.
Un seul processus (`--workers 1`, imposé par SQLite) : un seul thread de tâches, aucune double exécution.
"""
import logging
import threading

from famoco_api import fleet_report
from famoco_api.attendance import AttendanceService

logger = logging.getLogger(__name__)


def run_once(state) -> dict:
    """Un tour complet. Utilisé par le thread et par POST /jobs/run (admin, tests, démonstration)."""
    settings = state.settings
    clock = getattr(state, "clock", None)
    result = {"auto_closed": [], "auto_close_failed": [], "alerts": None, "fleet_report": None, "qr_start": None}
    try:
        qr = getattr(state, "qr_start", None)
        if qr is not None and qr.enabled:
            result["qr_start"] = qr.dispatch_due()
    except Exception:  # noqa: BLE001
        logger.exception("Tâche de fond : QR-codes de démarrage")
    try:
        service = AttendanceService(settings, state.epitech, clock, state.audit_log, state.alerts,
                                    getattr(state, "supervisors", None), getattr(state, "badge_failures", None))
        closed = service.auto_close_overdue()
        result["auto_closed"], result["auto_close_failed"] = closed["closed"], closed["failed"]
    except Exception:  # noqa: BLE001
        logger.exception("Tâche de fond : fermeture automatique")
    try:
        if state.alerts.enabled:
            result["alerts"] = state.alerts.dispatch()
    except Exception:  # noqa: BLE001
        logger.exception("Tâche de fond : alertes d'absences")
    try:
        published = fleet_report.maybe_publish_scheduled(settings, state.epitech, state.audit_log, clock)
        result["fleet_report"] = {k: published[k] for k in ("id", "week", "title", "issues")} if published else None
    except Exception:  # noqa: BLE001
        logger.exception("Tâche de fond : récap du parc")
    if result["auto_closed"]:
        logger.info("Appels oubliés fermés automatiquement : %s", result["auto_closed"])
    return result


class BackgroundJobs:
    def __init__(self, state, interval_seconds: float):
        self.state, self.interval = state, interval_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="famoco-jobs", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=10)

    def _loop(self):
        while not self._stop.wait(self.interval):  # premier tour après un intervalle : démarrage rapide
            run_once(self.state)
