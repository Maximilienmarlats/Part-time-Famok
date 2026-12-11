"""Émettre ou révoquer le jeton d'un terminal depuis le serveur, sans passer par l'admin web.

    python -m scripts.device_token issue 1     # affiche le jeton UNE fois
    python -m scripts.device_token revoke 1
    docker compose exec famoco python -m scripts.device_token issue 1
"""
import argparse
import sys

from famoco_api.auth import issue_device_token, revoke_device_token
from famoco_api.config import Settings
from famoco_api.main import initialize


def main():
    parser = argparse.ArgumentParser(description="Jeton d'un terminal Famoco")
    parser.add_argument("action", choices=("issue", "revoke"))
    parser.add_argument("famoco_id", type=int)
    args = parser.parse_args()
    settings = Settings.from_env()
    initialize(settings)  # applique les migrations si besoin (sans semer si SEED_DEMO=false)
    if args.action == "issue":
        issued = issue_device_token(settings.db_path, args.famoco_id)
        if issued is None:
            sys.exit(f"Famoco {args.famoco_id} introuvable")
        print(issued["token"])
        print("À saisir dans les réglages de l'application du terminal. Il ne sera plus affiché.", file=sys.stderr)
    elif not revoke_device_token(settings.db_path, args.famoco_id):
        sys.exit(f"Famoco {args.famoco_id} introuvable")
    else:
        print(f"Jeton du Famoco {args.famoco_id} révoqué.", file=sys.stderr)


if __name__ == "__main__":
    main()
