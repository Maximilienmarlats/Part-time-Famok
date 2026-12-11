import argparse
import dataclasses
import importlib


def main():
    parser = argparse.ArgumentParser(description="Initialiser les bases sans lancer les API")
    parser.add_argument("--service", choices=("epitech", "famoco", "all"), default="all")
    parser.add_argument("--seed", action="store_true", help="Insérer les données fictives une seule fois")
    args = parser.parse_args()
    for name in ("epitech", "famoco") if args.service == "all" else (args.service,):
        # Import à la demande : l'image Famoco ne contient pas epitech_api, et inversement.
        config = importlib.import_module(f"{name}_api.config")
        main_module = importlib.import_module(f"{name}_api.main")
        settings = config.Settings.from_env()
        main_module.initialize(dataclasses.replace(settings, seed_demo=args.seed))
        print(f"{name} : base prête ({settings.db_path})")


if __name__ == "__main__":
    main()
