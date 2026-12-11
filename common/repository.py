from pathlib import Path

from common.database import connect


class Repository:
    # Les noms SQL viennent exclusivement de cette liste, jamais des paramètres HTTP.
    tables: frozenset[str] = frozenset()

    def __init__(self, path: Path):
        self.path = path

    def all(self, sql, parameters=()):
        with connect(self.path) as connection:
            return [dict(row) for row in connection.execute(sql, parameters).fetchall()]

    def one(self, sql, parameters=()):
        rows = self.all(sql, parameters)
        return rows[0] if rows else None

    def _table(self, table):
        # Pas d'assert : `python -O` les supprime. Le nom de table entre dans le SQL, il doit être sur la liste blanche.
        if table not in self.tables:
            raise ValueError(f"table non autorisée : {table!r}")
        return table

    def get(self, table, identifier):
        table = self._table(table)
        return self.one(f"SELECT * FROM {table} WHERE id = ?", (identifier,))

    def insert(self, table, data):
        table = self._table(table)
        # data est construit par les services à partir de schémas Pydantic fermés.
        columns = ", ".join(data)
        placeholders = ", ".join("?" for _ in data)
        with connect(self.path) as connection:
            cursor = connection.execute(
                f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(data.values())
            )
            return dict(connection.execute(f"SELECT * FROM {table} WHERE id = ?", (cursor.lastrowid,)).fetchone())
