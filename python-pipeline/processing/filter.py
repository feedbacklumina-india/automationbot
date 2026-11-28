"""Stage 2: Filter out noise, clickbait, stale stories, and speculative chatter."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import List

from config import Settings
from scrapers.base import RawArticle

logger = logging.getLogger(__name__)

# Noise / clickbait / generic personal finance patterns to reject
EXCLUDE_PATTERNS = [
    r"\btop\s+\d+\s+stocks?\s+to\s+buy\b",
    r"\bstocks?\s+to\s+watch\s+(today|tomorrow|this\s+week)\b",
    r"\bstocks?\s+in\s+focus\b",
    r"\bshould\s+you\s+(buy|sell|hold|invest)\b",
    r"\bmultibagger\b",
    r"\bpenny\s+stock",
    r"\bshare\s+price\s+target\b",
    r"\btrade\s+setup\b",
    r"\bnifty\s+prediction\b",
    r"\bmarket\s+live\b",
    r"\blive\s+updates\b",
    r"\bopening\s+bell\b",
    r"\bclosing\s+bell\b",
    r"\bhoroscope\b",
    r"\bwebinar\b",
    r"\bpodcast\b",
    r"\bquiz\b",
    r"\bcrypto\b",
    r"\bbitcoin\b",
    r"\bmutual\s+fund\s+calculator\b",
    r"\bsip\s+calculator\b",
    r"\bgold\s+rate\s+today\b",
    r"\bpetrol\s+diesel\s+price\b",
    r"\btechnical\s+view\b",
    r"\bchart\s+check\b",
    r"\bstock\s+pick\s+of\s+the\s+(day|week)\b",
    r"\bamong\s+\d+\s+(?:smallcap|midcap|largecap|stocks?)\b",
    r"\bhow\s+many\s+do\s+you\s+own\b",
    r"/slideshow/",
]

# Strong Indian market / corporate relevance signals
INDIAN_MARKET_SIGNALS = (
    "nse",
    "bse",
    "sensex",
    "nifty",
    "rbi",
    "sebi",
    "rupee",
    "india",
    "indian",
    "crore",
    "lakh",
    "fii",
    "dii",
    "fpi",
    "ipo",
    "q1",
    "q2",
    "q3",
    "q4",
    "fy25",
    "fy26",
    "fy27",
    "quarter",
    "earnings",
    "revenue",
    "profit",
    "ebitda",
    "dividend",
    "buyback",
    "bonus",
    "acquisition",
    "merger",
    "order",
    "contract",
    "stake",
    "repo rate",
    "inflation",
    "gdp",
    "gst",
    "capex",
    "investment",
    "subsidiary",
    "usfda",
    "plant",
    "reliance",
    "tata",
    "infosys",
    "hdfc",
    "icici",
    "sbi",
    "adani",
    "bajaj",
    "bharti",
    "wipro",
    "hcl",
    "mahindra",
    "maruti",
    "lt ",
    "l&t",
    "ntpc",
    "ongc",
    "hal",
    "bel",
    "itc",
    "sun pharma",
)

GEOPOLITICAL_SIGNALS = (
    "geopolit",
    "crude oil",
    "brent",
    "opec",
    "us fed",
    "federal reserve",
    "powell",
    "trump",
    "tariff",
    "tariffs",
    "sanction",
    "sanctions",
    "trade war",
    "middle east",
    "red sea",
    "ukraine",
    "russia",
    "china",
    "taiwan",
    "dollar index",
    "treasury yield",
    "us inflation",
    "imf",
    "world bank",
)

MARKET_IMPACT_SIGNALS = (
    "market",
    "stock",
    "equit",
    "sensex",
    "nifty",
    "rupee",
    "oil",
    "gold",
    "export",
    "import",
    "fii",
    "fpi",
    "rate",
    "inflation",
    "economy",
    "supply chain",
    "pharma",
    "it sector",
    "energy",
)

SPECULATIVE_MARKERS = (
    "may rally",
    "could surge",
    "might fall",
    "analysts expect",
    "experts say",
    "brokerage sees",
    "rumour",
    "rumor",
    "buzz",
    "speculation",
    "sources say",
    "likely to",
    "expected to",
    "target price",
    "upside of",
)


class NewsFilter:
    """Filters collected raw articles down to material Indian market developments."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._exclude_re = re.compile("|".join(EXCLUDE_PATTERNS), re.IGNORECASE)

    def filter_articles(self, articles: List[RawArticle]) -> List[RawArticle]:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=self.settings.lookback_hours)

        kept: List[RawArticle] = []
        rejected_stale = 0
        rejected_noise = 0
        rejected_irrelevant = 0

        for article in articles:
            if article.published_at < cutoff:
                rejected_stale += 1
                continue

            text = f"{article.title} {article.summary}".strip()
            text_lower = text.lower()

            if len(article.title.strip()) < 18:
                rejected_noise += 1
                continue

            if not article.is_official_filing and (
                self._exclude_re.search(text_lower) or self._exclude_re.search(article.url.lower())
            ):
                rejected_noise += 1
                continue

            if not article.is_official_filing and not self._has_indian_market_relevance(text_lower):
                rejected_irrelevant += 1
                continue

            # Annotate speculative opinion vs factual announcement
            is_speculative = (
                not article.is_official_filing
                and any(marker in text_lower for marker in SPECULATIVE_MARKERS)
                and not self._has_hard_fact_indicator(text_lower)
            )
            article.metadata["is_speculative"] = is_speculative
            kept.append(article)

        logger.info(
            "Filter kept %d/%d articles (stale=%d, noise=%d, off-topic=%d)",
            len(kept),
            len(articles),
            rejected_stale,
            rejected_noise,
            rejected_irrelevant,
        )
        return kept

    @staticmethod
    def _has_indian_market_relevance(text_lower: str) -> bool:
        if any(sig in text_lower for sig in INDIAN_MARKET_SIGNALS):
            return True
        # Geopolitical news that affects crude, rupee, tariffs, Fed rates, or global equities
        has_geo = any(g in text_lower for g in GEOPOLITICAL_SIGNALS)
        has_mkt = any(m in text_lower for m in MARKET_IMPACT_SIGNALS)
        return has_geo and has_mkt

    @staticmethod
    def _has_hard_fact_indicator(text_lower: str) -> bool:
        fact_markers = (
            "announces",
            "announced",
            "reports",
            "reported",
            "wins",
            "won",
            "bagged",
            "acquires",
            "acquired",
            "approves",
            "approved",
            "raises",
            "raised",
            "launches",
            "launched",
            "signs",
            "signed",
            "cuts",
            "hikes",
            "imposes",
            "imposed",
            "fines",
            "net profit",
            "revenue",
            "crore",
            "q1",
            "q2",
            "q3",
            "q4",
        )
        return any(m in text_lower for m in fact_markers)
