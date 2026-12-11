"""Statistiques de présence et export CSV d'un appel (lecture seule, base Famoco uniquement)."""
import csv
import io
from datetime import datetime, timedelta

from common.database import connect
from common.errors import DomainError
from famoco_api.attendance import utc_text

MAX_STATS_WINDOW = timedelta(days=366)
STATUS_LABELS = {"present": "Présent", "absent": "Absent", "pending": "Non scanné"}
# Une cellule qui commence par l'un de ces caractères est interprétée comme une formule par Excel / LibreOffice
# (injection CSV, CWE-1236) : on la préfixe d'une apostrophe.
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")


def safe_cell(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_TRIGGERS) else text


def _rate(present: int, absent: int, justified: int = 0) -> float | None:
    """Une absence justifiée ne compte ni pour ni contre : elle sort du dénominateur."""
    decided = present + absent - justified
    return round(present / decided, 4) if decided else None


def overview(db_path, start: datetime, end: datetime, room_id: int | None = None, at_risk_min_sessions: int = 2) -> dict:
    """Agrégats sur les appels dont l'activité commence dans [start, end[. Les appels encore ouverts comptent
    dans `sessions` mais leurs « non scannés » ne sont pas des absences : le taux ne porte que sur présents + absents."""
    if end <= start or end - start > MAX_STATS_WINDOW:
        raise DomainError(422, "Fenêtre invalide : from < to et 366 jours maximum")
    where, values = "s.activity_starts_at >= ? AND s.activity_starts_at < ?", [utc_text(start), utc_text(end)]
    if room_id is not None:
        where += " AND s.room_id = ?"
        values.append(room_id)
    counts = ("COUNT(r.id) AS registered, COALESCE(SUM(r.status = 'present'), 0) AS present, "
              "COALESCE(SUM(r.status = 'absent'), 0) AS absent, COALESCE(SUM(r.status = 'pending'), 0) AS pending, "
              "COALESCE(SUM(r.late_minutes IS NOT NULL), 0) AS late, COALESCE(SUM(r.justified), 0) AS justified, "
              "COALESCE(SUM(r.early_leave_minutes IS NOT NULL), 0) AS early_leave, "
              "COALESCE(SUM(r.method = 'manual'), 0) AS manual")
    with connect(db_path) as connection:
        totals = dict(connection.execute(
            f"SELECT COUNT(DISTINCT s.id) AS sessions, COUNT(DISTINCT CASE WHEN s.status = 'open' THEN s.id END) AS open_sessions, "
            f"{counts} FROM attendance_sessions s LEFT JOIN attendance_effective r ON r.session_id = s.id WHERE {where}",
            values).fetchone())
        rooms = [dict(row) for row in connection.execute(
            f"SELECT s.room_id, COUNT(DISTINCT s.id) AS sessions, {counts} FROM attendance_sessions s "
            f"LEFT JOIN attendance_effective r ON r.session_id = s.id WHERE {where} GROUP BY s.room_id ORDER BY s.room_id",
            values)]
        activities = [dict(row) for row in connection.execute(
            f"SELECT s.id AS session_id, s.activity_id, s.activity_nom AS nom, s.activity_starts_at AS starts_at, s.room_id, "
            f"s.status, {counts} FROM attendance_sessions s LEFT JOIN attendance_effective r ON r.session_id = s.id "
            f"WHERE {where} GROUP BY s.id ORDER BY s.activity_starts_at DESC LIMIT 50", values)]
        students = [dict(row) for row in connection.execute(
            f"SELECT r.student_id, MAX(r.student_nom) AS nom, COUNT(*) AS sessions, "
            f"SUM(r.status = 'present') AS present, SUM(r.status = 'absent') AS absent, "
            f"SUM(r.late_minutes IS NOT NULL) AS late, SUM(r.justified) AS justified, "
            f"SUM(r.early_leave_minutes IS NOT NULL) AS early_leave "
            f"FROM attendance_effective r JOIN attendance_sessions s ON s.id = r.session_id "
            f"WHERE {where} AND r.status != 'pending' GROUP BY r.student_id HAVING COUNT(*) - SUM(r.justified) >= ? "
            f"ORDER BY CAST(SUM(r.status = 'present') AS REAL) / (COUNT(*) - SUM(r.justified)), "
            f"SUM(r.status = 'absent') - SUM(r.justified) DESC, r.student_id LIMIT 10",
            (*values, at_risk_min_sessions))]
    for row in (totals, *rooms, *activities, *students):
        row["presence_rate"] = _rate(row["present"], row["absent"], row.get("justified", 0))
    return {"from": start, "to": end, "room_id": room_id, "totals": totals, "rooms": rooms,
            "activities": activities, "students_at_risk": [s for s in students if s["presence_rate"] is not None and s["presence_rate"] < 1]}


def session_csv(session: dict) -> str:
    """CSV « ; » + BOM UTF-8 : s'ouvre correctement dans Excel en français."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(["session_id", "activite", "debut_utc", "salle", "statut_appel", "etudiant_id", "etudiant", "presence",
                     "scanne_a_utc", "retard_min", "hors_ligne", "corrige", "motif_correction", "methode", "sortie_utc",
                     "depart_anticipe_min"])
    activity = session["activity"]
    for record in session["records"]:
        label = "Absent (justifié)" if record.get("justified") else STATUS_LABELS[record["status"]]
        correction = record.get("correction")
        writer.writerow([safe_cell(v) for v in (
            session["id"], activity["nom"], activity["starts_at"], session["salle"]["nom"],
            "terminé" if session["status"] == "closed" else "en cours",
            record["student_id"], record["nom"], label, record["scanned_at"] or "",
            record.get("late_minutes") or "", "oui" if record.get("offline") else "",
            "oui" if correction else "", correction["reason"] if correction else "",
            {"card": "carte", "manual": "sans carte (encadrant)"}.get(record.get("method"), ""),
            record.get("left_at") or "", record.get("early_leave_minutes") or "")])
    return "﻿" + buffer.getvalue()
