"""Configuration settings for StockPulse News Bot Python pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

# Load root .env if present
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class SourceCredibility:
    """Credibility weights (0.0 - 1.0) for each news source."""

    weights: dict[str, float] = field(
        default_factory=lambda: {
            "NSE India": 1.00,
            "BSE India": 1.00,
            "RBI": 1.00,
            "SEBI": 1.00,
            "Business Standard": 0.90,
            "Economic Times": 0.88,
            "Moneycontrol": 0.85,
            "Livemint": 0.85,
            "Reuters": 0.92,
            "Bloomberg": 0.92,
            "CNBC-TV18": 0.82,
            "Financial Express": 0.80,
            "Google News": 0.72,
        }
    )

    def get(self, source: str) -> float:
        for key, val in self.weights.items():
            if key.lower() in source.lower():
                return val
        return 0.68


@dataclass
class Settings:
    """Runtime configuration loaded from environment variables."""

    db_path: Path = Path(os.getenv("DB_PATH", str(ROOT_DIR / "data" / "stockpulse.db")))
    min_stories: int = int(os.getenv("MIN_STORIES", "10"))
    max_stories: int = int(os.getenv("MAX_STORIES", "12"))
    lookback_hours: int = int(os.getenv("LOOKBACK_HOURS", "36"))
    request_timeout: int = int(os.getenv("REQUEST_TIMEOUT", "18"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    whatsapp_api_url: str = os.getenv("WHATSAPP_API_URL", "http://localhost:3000").rstrip("/")
    whatsapp_api_secret: str = os.getenv("WHATSAPP_API_SECRET", "")
    whatsapp_target_group_id: str = os.getenv("WHATSAPP_TARGET_GROUP_ID", "")
    send_mode: str = os.getenv("SEND_MODE", "one-by-one").strip().lower()
    dry_run: bool = os.getenv("DRY_RUN", "0").strip().lower() in {"1", "true", "yes"}

    credibility: SourceCredibility = field(default_factory=SourceCredibility)

    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )


def get_settings() -> Settings:
    return Settings()
