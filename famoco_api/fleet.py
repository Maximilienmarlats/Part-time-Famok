"""Santé du parc : état envoyé par chaque terminal et alertes calculées pour l'admin.

Le terminal envoie (POST /famocos/{id}/heartbeat, toutes les 5 min environ) : batterie, en charge ou non, NFC activé,
version de l'application. La présence (`last_seen_at`) vient, elle, de toute requête authentifiée du terminal.

Alertes (GET /fleet/health) :
- `silent`         : terminal avec jeton, sans nouvelle depuis FLEET_SILENT_HOURS (2 h) — éteint, hors réseau, perdu ?
- `battery_low`    : batterie < FLEET_LOW_BATTERY (20 %), hors charge, et une activité de sa salle commence dans les
                     FLEET_LOOKAHEAD_HOURS (3 h) — à recharger avant le cours ;
- `battery_critical` : batterie <= 10 %, hors charge ;
- `nfc_off`        : NFC désactivé dans les paramètres : aucune carte ne pourra être lue ;
- `outdated_app`   : version de l'app inférieure à MIN_APP_VERSION ;
- `no_token`       : terminal sans jeton (information : il ne peut pas servir).
"""
from datetime import datetime, timedelta, timezone

from common.database import connect
from common.errors import DomainError
from famoco_api.absence_alerts import tz

CRITICAL_BATTERY = 10


def _utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def _version(text):
    try:
        return tuple(int(part) for part in (text or "").split("."))
    except ValueError:
        return ()


def record_heartbeat(db_path, famoco_id: int, payload) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    with connect(db_path) as connection:
        connection.execute(
            "UPDATE famocos SET battery_percent = ?, charging = ?, nfc_enabled = ?, app_version = ?, health_at = ? WHERE id = ?",
            (payload.battery_percent, None if payload.charging is None else int(payload.charging),
             None if payload.nfc_enabled is None else int(payload.nfc_enabled), payload.app_version, now, famoco_id))
    return {"famoco_id": famoco_id, "received_at": now}


def health(settings, epitech, clock=None) -> dict:
    now = (clock or (lambda: datetime.now(timezone.utc)))()
    with connect(settings.db_path) as connection:
        famocos = [dict(r) for r in connection.execute("SELECT * FROM famocos ORDER BY id")]
    # Prochaine activité de chaque salle (un appel EPITECH par salle). EPITECH injoignable : alertes batterie partielles.
    upcoming, epitech_ok = {}, True
    for room_id in sorted({f["room_id"] for f in famocos}):
        try:
            activities = epitech.room_activities_between(room_id, now, now + timedelta(hours=settings.fleet_lookahead_hours))
        except DomainError:
            epitech_ok = False
            continue
        future = [a for a in activities if datetime.fromisoformat(a["starts_at"]) >= now]
        if future:
            upcoming[room_id] = future[0]
    terminals = []
    for f in famocos:
        issues = []
        seen = _utc(f["last_seen_at"])
        battery, charging = f["battery_percent"], bool(f["charging"])
        if not f["device_token_hash"]:
            issues.append(("no_token", "info", "Aucun jeton : terminal inutilisable"))
        elif seen is None or now - seen > timedelta(hours=settings.fleet_silent_hours):
            since = "jamais vu" if seen is None else f"silencieux depuis {int((now - seen).total_seconds() // 3600)} h"
            issues.append(("silent", "critical", f"Terminal {since}"))
        if battery is not None and not charging:
            next_activity = upcoming.get(f["room_id"])
            if battery <= CRITICAL_BATTERY:
                issues.append(("battery_critical", "critical", f"Batterie à {battery} %"))
            if battery < settings.fleet_low_battery and next_activity:
                starts = datetime.fromisoformat(next_activity["starts_at"]).astimezone(tz(settings.alert_timezone))
                issues.append(("battery_low", "warning", f"Batterie à {battery} % : « {next_activity['nom']} » commence à "
                                                         f"{starts.strftime('%H:%M')}"))
        if f["nfc_enabled"] == 0:
            issues.append(("nfc_off", "critical", "NFC désactivé : aucune carte ne peut être lue"))
        if settings.min_app_version and f["app_version"] and _version(f["app_version"]) < _version(settings.min_app_version):
            issues.append(("outdated_app", "warning", f"Application {f['app_version']} (attendu : {settings.min_app_version} ou plus)"))
        next_activity = upcoming.get(f["room_id"])
        terminals.append({
            "id": f["id"], "nom": f["nom"], "room_id": f["room_id"], "last_seen_at": f["last_seen_at"],
            "battery_percent": battery, "charging": None if f["charging"] is None else charging,
            "nfc_enabled": None if f["nfc_enabled"] is None else bool(f["nfc_enabled"]),
            "app_version": f["app_version"], "health_at": f["health_at"],
            "next_activity": {k: next_activity[k] for k in ("id", "nom", "starts_at")} if next_activity else None,
            "issues": [{"code": c, "severity": sev, "message": m} for c, sev, m in issues]})
    return {"generated_at": now, "epitech_available": epitech_ok, "terminals": terminals,
            "issues": sum(1 for t in terminals for i in t["issues"] if i["severity"] != "info")}
