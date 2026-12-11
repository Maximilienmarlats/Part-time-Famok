"""Crée .env à partir de .env.example en générant des clés aléatoires, ou complète un .env existant.

    python3 scripts/init_env.py

- .env absent : créé en droits 600, toutes les clés générées.
- .env présent (mise à jour depuis une version précédente) : seules les clés MANQUANTES ou vides sont
  ajoutées. Une clé existante n'est jamais modifiée (changer ADMIN_API_KEY déconnecterait l'admin,
  changer AUDIT_KEY rendrait le journal d'audit invérifiable).
"""
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GENERATED = ("ADMIN_API_KEY", "EPITECH_API_KEY", "AUDITOR_API_KEY", "AUDIT_KEY")


def _values(text: str) -> dict:
    values = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            name, value = line.split("=", 1)
            values[name.strip()] = value.split("#", 1)[0].strip()
    return values


def create(target: Path):
    lines = []
    for line in (ROOT / ".env.example").read_text().splitlines():
        name = line.split("=", 1)[0].strip()
        if name in GENERATED:
            line = f"{name}={secrets.token_urlsafe(32)}"
        lines.append(line)
    # Créé directement en 600 (pas de fenêtre où le fichier serait lisible par d'autres) ; O_EXCL : jamais d'écrasement.
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print(".env créé (droits 600). Clé d'administration : voir ADMIN_API_KEY dans .env")


def complete(target: Path):
    text = target.read_text()
    current = _values(text)
    missing = [name for name in GENERATED if not current.get(name)]
    if not missing:
        sys.exit(".env est déjà complet : rien n'est modifié.")
    lines = [line for line in text.splitlines() if line.split("=", 1)[0].strip() not in missing]
    lines += [f"{name}={secrets.token_urlsafe(32)}" for name in missing]
    target.write_text("\n".join(lines) + "\n")
    target.chmod(0o600)
    print(f".env complété ({', '.join(missing)}) ; les clés existantes sont conservées.")


def main():
    target = ROOT / ".env"
    if target.exists():
        complete(target)
    else:
        create(target)


if __name__ == "__main__":
    main()
