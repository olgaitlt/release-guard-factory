"""Конфігурація. Ключ береться з .env — у код нічого не зашивається."""

import os
import pathlib
from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).parent
load_dotenv(ROOT / ".env")

API_KEY = os.getenv("ANTHROPIC_API_KEY")
if not API_KEY:
    raise SystemExit(
        "Не знайдено ANTHROPIC_API_KEY.\n"
        "  cp .env.example .env   і впишіть ключ у .env"
    )

MODEL      = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
MODEL_FAST = os.getenv("ANTHROPIC_MODEL_FAST", "claude-haiku-4-5-20251001")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", 1000))
MAX_TURNS  = int(os.getenv("MAX_TURNS", 6))

OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(exist_ok=True)
