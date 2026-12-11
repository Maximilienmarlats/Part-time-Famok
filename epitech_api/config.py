import os
from dataclasses import dataclass
from pathlib import Path

from common.config import env_bool
from common.security import parse_keys, validate_keys

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    seed_demo: bool = True
    cors_origins: tuple[str, ...] = ()
    api_keys: tuple[str, ...] = ()           # lecture + écriture (administration du jeu fictif)
    readonly_api_keys: tuple[str, ...] = ()  # lecture seule (le service Famoco)
    api_docs: bool = True
    auth_failures_per_window: int = 20
    auth_failure_window_seconds: int = 300

    @property
    def db_path(self) -> Path:
        return self.data_dir / "epitech.sqlite3"

    def validate(self):
        validate_keys("API_KEYS", self.api_keys)
        validate_keys("READONLY_API_KEYS", self.readonly_api_keys, required=False)
        if set(self.api_keys) & set(self.readonly_api_keys):
            raise RuntimeError("Une même clé ne peut pas être à la fois dans API_KEYS et READONLY_API_KEYS")
        if "*" in self.cors_origins:
            raise RuntimeError("CORS_ORIGINS=* interdit : lister les origines exactes")

    @classmethod
    def from_env(cls):
        return cls(Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data"))).resolve(),
                   env_bool("SEED_DEMO", True), parse_keys(os.getenv("CORS_ORIGINS", "")),
                   api_keys=parse_keys(os.getenv("API_KEYS", "")),
                   readonly_api_keys=parse_keys(os.getenv("READONLY_API_KEYS", "")),
                   api_docs=env_bool("API_DOCS", True),
                   auth_failures_per_window=int(os.getenv("AUTH_FAILURES_PER_WINDOW", "20")),
                   auth_failure_window_seconds=int(os.getenv("AUTH_FAILURE_WINDOW_SECONDS", "300")))
