"""Configuration loaded from the project `.env`.

The token is only ever returned by `api_token()` / `require_token()`; it is
never stored in a module constant and never logged.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

# Real environment variables win over `.env` (load_dotenv does not override).
load_dotenv(ENV_PATH)

DEFAULT_API_URL = "https://space-race.durableintel.com"
API_URL = (os.environ.get("SPACERACE_API_URL") or DEFAULT_API_URL).strip().rstrip("/")

DATA_DIR = PROJECT_ROOT / "data"


def _resolve(path: str | os.PathLike) -> Path:
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


DB_PATH = _resolve(os.environ.get("GROUND_SEGMENT_DB") or "data/ground_segment.db")
CATALOG_CACHE_PATH = DATA_DIR / "catalog.json"
STATUS_PORT = int(os.environ.get("GROUND_SEGMENT_STATUS_PORT") or 8080)


class ConfigError(RuntimeError):
    """Raised when required configuration is missing."""


def api_token() -> str:
    """The team token, or an empty string when it is not configured."""
    return (os.environ.get("SPACERACE_API_TOKEN") or "").strip()


def require_token() -> str:
    token = api_token()
    if not token:
        raise ConfigError(
            "SPACERACE_API_TOKEN is empty. Put the team token (sr-...) in "
            f"{ENV_PATH} as SPACERACE_API_TOKEN=... and start again."
        )
    return token


def ws_url(api_url: str | None = None) -> str:
    url = (api_url or API_URL).rstrip("/")
    if url.startswith("https://"):
        return "wss://" + url[len("https://"):]
    if url.startswith("http://"):
        return "ws://" + url[len("http://"):]
    return url


_SECRET_RE = re.compile(
    r"\b(?:wst|sr)-[A-Za-z0-9_.\-]+"
    r"|(?<=ticket=)[^&\s\"']+"
    r"|(?<=token=)[^&\s\"']+"
    r"|(?<=Bearer )\S+"
)


def scrub(text: object) -> str:
    """Remove anything that looks like a token or a WebSocket ticket."""
    out = _SECRET_RE.sub("<redacted>", str(text))
    token = api_token()
    if token:
        out = out.replace(token, "<redacted>")
    return out
