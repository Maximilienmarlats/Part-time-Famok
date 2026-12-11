import json

from common.database import connect
from epitech_api.config import ROOT
from epitech_api.schemas import Activity, RegistrationCreate, Room, Student, utc_text

MODELS = {"rooms": Room, "students": Student, "activities": Activity, "registrations": RegistrationCreate}


def seed_demo(settings):
    """Insère database/demo.json une seule fois (une transaction ; une relance reprend si interrompu)."""
    data = json.loads((ROOT / "database" / "demo.json").read_text())
    with connect(settings.db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM seed_history WHERE name = 'demo-v1'").fetchone():
            return
        for table, rows in data.items():
            model = MODELS[table]  # Refuse les tables non prévues.
            for row in rows:
                if table == "registrations":
                    validated = model.model_validate({k: v for k, v in row.items() if k != "id"}).model_dump()
                    validated["id"] = row["id"]
                else:
                    validated = model.model_validate(row).model_dump()
                if table == "activities":
                    for key in ("starts_at", "ends_at"):
                        validated[key] = utc_text(validated[key])
                columns = ", ".join(validated)
                marks = ", ".join("?" for _ in validated)
                connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(validated.values()))
        connection.execute("INSERT INTO seed_history(name) VALUES ('demo-v1')")
