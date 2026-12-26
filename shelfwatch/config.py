"""Paths and settings. Paths are absolute so the MCP server works from any folder."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORES_FILE = Path(os.environ.get("SHELFWATCH_STORES", ROOT / "stores.json"))
DB_FILE = Path(os.environ.get("SHELFWATCH_DB", ROOT / "data" / "shelfwatch.db"))
PROMPTS = ROOT / "prompts"
MODEL = os.environ.get("SHELFWATCH_MODEL", "claude-sonnet-5-6")
PROMPT_VERSION = os.environ.get("SHELFWATCH_PROMPT", "v2")


def has_api_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))
