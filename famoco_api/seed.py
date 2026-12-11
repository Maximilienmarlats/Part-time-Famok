import json

from common.database import connect
from famoco_api.config import ROOT
from famoco_api.schemas import FamocoCreate


def seed_demo(settings):
    """Insère database/demo.json une seule fois.

    Les salles ne sont pas vérifiées ici (EPITECH peut ne pas être encore démarré) :
    un Famoco orphelin est signalé en 409 à la lecture.
    """
    data = json.loads((ROOT / "database" / "demo.json").read_text())
    with connect(settings.db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM seed_history WHERE name = 'demo-v1'").fetchone():
            return
        for row in data["famocos"]:
            validated = FamocoCreate.model_validate({k: v for k, v in row.items() if k != "id"}).model_dump()
            validated["id"] = row["id"]
            connection.execute("INSERT INTO famocos (id, nom, room_id) VALUES (:id, :nom, :room_id)", validated)
        connection.execute("INSERT INTO seed_history(name) VALUES ('demo-v1')")
