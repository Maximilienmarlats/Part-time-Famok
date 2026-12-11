from common.database import connect
from common.repository import Repository


class FamocoRepository(Repository):
    tables = frozenset({"famocos"})

    def list(self, room_id=None, limit=None, offset=0):
        sql, values = "SELECT * FROM famocos", []
        if room_id is not None:
            sql += " WHERE room_id = ?"
            values.append(room_id)
        sql += " ORDER BY id"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            values.extend((limit, offset))
        return self.all(sql, values)

    def replace(self, identifier, data):
        with connect(self.path) as connection:
            cursor = connection.execute("UPDATE famocos SET nom = ?, room_id = ? WHERE id = ?", (data["nom"], data["room_id"], identifier))
            return cursor.rowcount > 0

    def delete(self, identifier):
        with connect(self.path) as connection:
            return connection.execute("DELETE FROM famocos WHERE id = ?", (identifier,)).rowcount > 0
