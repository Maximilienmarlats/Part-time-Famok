"""Récap hebdomadaire de l'état des terminaux Famoco, publié sur le TABLEAU DE BORD de l'administration.

Pas d'e-mail (choix de l'équipe : ne pas surcharger les boîtes de la pédagogie). Le récap est enregistré en base et
affiché sur la page « Vue d'ensemble » de l'admin, avec l'historique des semaines précédentes.

Publié chaque FLEET_REPORT_WEEKDAY (1 = lundi ; 0 = jamais) à partir de FLEET_REPORT_HOUR (8 h, heure de
ALERT_TIMEZONE) par la tâche de fond (jobs.py), au plus une fois par semaine ISO (index unique, même après un
redémarrage), et à la demande par l'admin. Il porte sur les 7 jours précédant la publication et contient :
- l'état actuel de chaque terminal et ses alertes (fleet.health : silencieux, batterie, NFC, version, jeton) ;
- son activité de la semaine : appels lancés, appels oubliés fermés automatiquement, cartes lues, scans hors ligne,
  présences sans carte, badges encadrant refusés, changements d'adresse IP ;
- les échecs d'authentification de la semaine.

Aucune donnée d'étudiant : uniquement des compteurs et l'état du matériel.
"""
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from common.database import connect
from common.errors import DomainError
from famoco_api import fleet
from famoco_api.absence_alerts import tz
from famoco_api.attendance import utc_text

logger = logging.getLogger(__name__)


def week_key(now: datetime, zone) -> str:
    """Semaine ISO locale (ex. 2026-W44) : clé d'unicité du récap automatique."""
    year, week, _ = now.astimezone(zone).isocalendar()
    return f"{year}-W{week:02d}"

def _weekly_activity(db_path, start_text, end_text) -> dict[int, dict]:
    """Compteurs par terminal sur la période (base Famoco seule)."""
    stats: dict[int, dict] = {}

    def bucket(famoco_id):
        return stats.setdefault(famoco_id, {"sessions": 0, "auto_closed": 0, "cards": 0, "offline": 0, "manual": 0,
                                            "badge_refused": 0, "ip_changes": 0})

    with connect(db_path) as connection:
        for row in connection.execute(
                "SELECT famoco_id, COUNT(*) AS sessions, SUM(auto_closed) AS auto_closed FROM attendance_sessions "
                "WHERE famoco_id IS NOT NULL AND started_at >= ? AND started_at < ? GROUP BY famoco_id", (start_text, end_text)):
            b = bucket(row["famoco_id"])
            b["sessions"], b["auto_closed"] = row["sessions"], row["auto_closed"] or 0
        for row in connection.execute(
                "SELECT s.famoco_id, SUM(r.method = 'card') AS cards, SUM(r.offline) AS offline, SUM(r.method = 'manual') AS manual "
                "FROM attendance_records r JOIN attendance_sessions s ON s.id = r.session_id "
                "WHERE s.famoco_id IS NOT NULL AND r.status = 'present' AND r.scanned_at >= ? AND r.scanned_at < ? "
                "GROUP BY s.famoco_id", (start_text, end_text)):
            b = bucket(row["famoco_id"])
            b["cards"], b["offline"], b["manual"] = row["cards"] or 0, row["offline"] or 0, row["manual"] or 0
        for action, key, column in (("supervisor.badge_refused", "badge_refused", "actor"),
                                    ("device.ip_changed", "ip_changes", "target")):
            for row in connection.execute(
                    f"SELECT {column} AS who, COUNT(*) AS n FROM audit_events WHERE action = ? AND at >= ? AND at < ? "
                    f"AND {column} LIKE 'famoco:%' GROUP BY {column}", (action, start_text, end_text)):
                try:
                    bucket(int(row["who"].split(":", 1)[1]))[key] = row["n"]
                except ValueError:
                    continue
        auth_failures = connection.execute(
            "SELECT COUNT(*) FROM audit_events WHERE action IN ('auth.failed', 'auth.locked') AND at >= ? AND at < ?",
            (start_text, end_text)).fetchone()[0]
    return {"terminals": stats, "auth_failures": auth_failures}


def build(settings, epitech, clock=None) -> dict:
    now = (clock or (lambda: datetime.now(timezone.utc)))()
    zone = tz(settings.alert_timezone)
    start, end = now - timedelta(days=7), now
    health = fleet.health(settings, epitech, clock)
    activity = _weekly_activity(settings.db_path, utc_text(start), utc_text(end))

    def local(value, fmt):
        return value.astimezone(zone).strftime(fmt)

    def seen_text(text):
        if not text:
            return "jamais vu"
        return "vu le " + local(datetime.fromisoformat(text.replace("Z", "+00:00")), "%d/%m à %H:%M")

    rooms = {}
    for t in health["terminals"]:
        if t["room_id"] not in rooms:
            try:
                room = epitech.get_room(t["room_id"])
            except DomainError:
                room = None
            rooms[t["room_id"]] = room["nom"] if room else f"salle {t['room_id']}"
    totals = {k: sum(a[k] for a in activity["terminals"].values())
              for k in ("sessions", "auto_closed", "cards", "offline", "manual")}
    # Récap hebdomadaire = planification : une batterie faible est signalée même sans activité imminente.
    for t in health["terminals"]:
        battery = t["battery_percent"]
        if (battery is not None and not t["charging"] and battery < settings.fleet_low_battery
                and not any(i["code"] in ("battery_low", "battery_critical") for i in t["issues"])):
            t["issues"].append({"code": "battery_low", "severity": "warning", "message": f"Batterie à {battery} %, à recharger"})
    issues = sum(1 for t in health["terminals"] for i in t["issues"] if i["severity"] != "info")
    to_fix = [t for t in health["terminals"] if any(i["severity"] != "info" for i in t["issues"])]
    period = f"du {local(start, '%d/%m')} au {local(end, '%d/%m/%Y')}"
    lines = [
        f"Récap hebdomadaire du parc Famoco — {period} ({local(start, '%H:%M')} → {local(end, '%H:%M')})",
        "",
        f"En bref : {len(health['terminals'])} terminaux · {issues} alerte(s) en cours · {totals['sessions']} appel(s) "
        f"· {totals['auto_closed']} appel(s) oublié(s) fermé(s) automatiquement · {totals['cards']} carte(s) lue(s) "
        f"· {totals['offline']} scan(s) hors ligne · {totals['manual']} présence(s) sans carte",
        "",
    ]
    if to_fix:
        lines.append("À TRAITER")
        for t in to_fix:
            problems = "; ".join(i["message"] for i in t["issues"] if i["severity"] != "info")
            lines.append(f"  - {t['nom']} ({rooms[t['room_id']]}) : {problems}")
    else:
        lines.append("Aucune alerte en cours : tous les terminaux en service sont en ordre.")
    if not health["epitech_available"]:
        lines.append("  (API EPITECH injoignable : alertes « batterie avant une activité » incomplètes)")
    lines += ["", "DÉTAIL PAR TERMINAL"]
    for t in health["terminals"]:
        a = activity["terminals"].get(t["id"], {"sessions": 0, "auto_closed": 0, "cards": 0, "offline": 0, "manual": 0,
                                                "badge_refused": 0, "ip_changes": 0})
        battery = "batterie ?" if t["battery_percent"] is None else (
            f"batterie {t['battery_percent']} %" + (" (en charge)" if t["charging"] else ""))
        nfc = "NFC ?" if t["nfc_enabled"] is None else ("NFC activé" if t["nfc_enabled"] else "NFC DÉSACTIVÉ")
        info = [i["message"] for i in t["issues"] if i["severity"] == "info"]
        lines += [
            f"{t['nom']} — {rooms[t['room_id']]} (FAM-{t['id']:03d})",
            f"  État : {seen_text(t['last_seen_at'])} · {battery} · {nfc} · app {t['app_version'] or '?'}"
            + (f" · {'; '.join(info)}" if info else ""),
            f"  Semaine : {a['sessions']} appel(s)" + (f" dont {a['auto_closed']} oublié(s)" if a["auto_closed"] else "")
            + f" · {a['cards']} carte(s) · {a['offline']} hors ligne · {a['manual']} sans carte"
            + (f" · {a['badge_refused']} badge(s) encadrant refusé(s)" if a["badge_refused"] else "")
            + (f" · {a['ip_changes']} changement(s) d'IP" if a["ip_changes"] else ""),
        ]
    lines += ["", f"Sécurité : {activity['auth_failures']} échec(s) d'authentification sur la semaine.",
              "", "Publié automatiquement par le serveur Famoco (tableau de bord de l'administration)."]
    title = f"Récap du parc {period}"
    empty = {"sessions": 0, "auto_closed": 0, "cards": 0, "offline": 0, "manual": 0, "badge_refused": 0, "ip_changes": 0}
    data = {
        "summary": {"terminals": len(health["terminals"]), "issues": issues, **totals, "auth_failures": activity["auth_failures"]},
        "to_fix": [{"id": t["id"], "nom": t["nom"], "salle": rooms[t["room_id"]],
                    "problems": [i["message"] for i in t["issues"] if i["severity"] != "info"]} for t in to_fix],
        "terminals": [{"id": t["id"], "nom": t["nom"], "salle": rooms[t["room_id"]], "last_seen_at": t["last_seen_at"],
                       "battery_percent": t["battery_percent"], "charging": t["charging"], "nfc_enabled": t["nfc_enabled"],
                       "app_version": t["app_version"],
                       "issues": [{"severity": i["severity"], "message": i["message"]} for i in t["issues"]],
                       "week": {**empty, **activity["terminals"].get(t["id"], {})}} for t in health["terminals"]],
        "epitech_available": health["epitech_available"],
    }
    return {"title": title, "body": "\n".join(lines), "period_start": start, "period_end": end, "issues": issues,
            "week": week_key(now, zone), "data": data}


def publish(settings, epitech, audit_log=None, clock=None, trigger="manual", actor="admin") -> dict | None:
    """Construit le récap et le publie sur le tableau de bord. None si le récap automatique de la semaine existe déjà."""
    report = build(settings, epitech, clock)
    now = (clock or (lambda: datetime.now(timezone.utc)))()
    try:
        with connect(settings.db_path) as connection:
            report_id = connection.execute(
                "INSERT INTO fleet_reports (week, period_start, period_end, created_at, trigger, created_by, issues, title, "
                "body, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (report["week"], utc_text(report["period_start"]), utc_text(report["period_end"]), utc_text(now), trigger,
                 actor[:64], report["issues"], report["title"], report["body"],
                 json.dumps(report["data"], ensure_ascii=False, default=str))).lastrowid
    except sqlite3.IntegrityError:
        return None  # récap automatique de cette semaine déjà publié
    if audit_log:
        audit_log.record("fleet_report.published", actor, f"fleet_report:{report_id}", None,
                         {"issues": report["issues"], "trigger": trigger})
    return get(settings.db_path, report_id)


def maybe_publish_scheduled(settings, epitech, audit_log=None, clock=None):
    """Appelée à chaque tour de la tâche de fond : publie le récap si c'est le bon jour, l'heure passée, et qu'il
    n'existe pas encore pour cette semaine. Renvoie le récap publié, ou None."""
    if not settings.fleet_report_weekday:
        return None
    now = (clock or (lambda: datetime.now(timezone.utc)))()
    zone = tz(settings.alert_timezone)
    local = now.astimezone(zone)
    if local.isoweekday() != settings.fleet_report_weekday or local.hour < settings.fleet_report_hour:
        return None
    with connect(settings.db_path) as connection:
        done = connection.execute("SELECT 1 FROM fleet_reports WHERE trigger = 'schedule' AND week = ?",
                                  (week_key(now, zone),)).fetchone()
    if done:
        return None
    return publish(settings, epitech, audit_log, clock, trigger="schedule", actor="system")


def _row(row) -> dict:
    out = dict(row)
    out["data"] = json.loads(out["data"])
    return out


def get(db_path, report_id: int) -> dict:
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM fleet_reports WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise DomainError(404, "Récap introuvable")
    return _row(row)


def latest(db_path) -> dict:
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM fleet_reports ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        raise DomainError(404, "Aucun récap publié pour l'instant")
    return _row(row)


def history(db_path, limit=20):
    """Liste légère (sans le détail) : pour choisir une semaine sur le tableau de bord."""
    with connect(db_path) as connection:
        return [dict(r) for r in connection.execute(
            "SELECT id, week, period_start, period_end, created_at, trigger, created_by, issues, title FROM fleet_reports "
            "ORDER BY id DESC LIMIT ?", (limit,))]
