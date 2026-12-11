import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(path: Path):
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def migrate(path: Path, migrations_dir: Path):
    """Applique database/NNN_*.sql dans l'ordre, suivi par PRAGMA user_version."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        migrations = sorted(migrations_dir.glob("[0-9]*.sql"))
        if version > len(migrations):
            raise RuntimeError("Base plus récente que le code : démarrage refusé")
        for expected, migration in enumerate(migrations, start=1):
            if int(migration.name.split("_")[0]) != expected:
                raise RuntimeError("Numérotation des migrations non consécutive")
            if expected > version:
                connection.executescript(
                    "BEGIN IMMEDIATE;\n" + migration.read_text()
                    + f"\nPRAGMA user_version = {expected};\nCOMMIT;"
                )
