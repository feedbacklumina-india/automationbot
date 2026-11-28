"""Base data model and HTTP utilities for news scrapers."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import unescape
from typing import Optional

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)


@dataclass
class RawArticle:
    """Normalized article record returned by all scrapers."""

    title: str
    url: str
    source: str
    published_at: datetime
    summary: str = ""
    raw_category: str = ""
    company_hint: str = ""
    is_official_filing: bool = False
    source_credibility: float = 0.75
    metadata: dict = field(default_factory=dict)


def make_soup(html: str) -> BeautifulSoup:
    """Create BeautifulSoup using lxml when available, falling back to stdlib html.parser."""
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


def clean_html_text(raw: Optional[str]) -> str:
    """Strip HTML tags, entities, and extra whitespace."""
    if not raw:
        return ""
    text = unescape(raw)
    if "<" in text and ">" in text:
        soup = make_soup(text)
        text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def build_http_session(user_agent: str) -> requests.Session:
    """Create a requests Session with retries and sensible browser headers."""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.8,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(
        {
            "User-Agent": user_agent,
            "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
    )
    return session


def ensure_utc(dt: Optional[datetime]) -> datetime:
    """Ensure datetime is timezone-aware UTC."""
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
