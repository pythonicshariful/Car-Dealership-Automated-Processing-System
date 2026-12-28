"""Environment-based configuration.

Values are read from environment variables first. For local development you
may also drop a gitignored ``config.py`` next to this file (see
``config.py.example``) or a ``.env`` file; real secrets must never be
committed to the repository.
"""

from __future__ import annotations

import os
from pathlib import Path

_BASE_DIR = Path(__file__).parent


def _load_dotenv() -> None:
    env_file = _BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

try:  # Optional local fallback; config.py is gitignored.
    import config as _local_config  # type: ignore
except Exception:  # pragma: no cover - config.py is optional
    _local_config = None


def _get(env_name: str, *config_names: str) -> str:
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    if _local_config is not None:
        for name in config_names:
            value = str(getattr(_local_config, name, "") or "").strip()
            if value:
                return value
    return ""


GEMINI_API_KEY = _get("GEMINI_API_KEY", "GEMINI_API_KEY")
FACEBOOK_PAGE_ID = _get("FACEBOOK_PAGE_ID", "page_id", "FACEBOOK_PAGE_ID")
FACEBOOK_ACCESS_TOKEN = _get(
    "FACEBOOK_ACCESS_TOKEN", "access_token", "FACEBOOK_ACCESS_TOKEN"
)
INSTAGRAM_BUSINESS_ID = _get(
    "INSTAGRAM_BUSINESS_ID", "instagram_business_id", "INSTAGRAM_BUSINESS_ID"
)
INSTAGRAM_ACCESS_TOKEN = _get(
    "INSTAGRAM_ACCESS_TOKEN", "instagram_access_token", "INSTAGRAM_ACCESS_TOKEN"
)
