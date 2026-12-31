"""Scraper for NSE India post-market Top 10 Gainers, Top 10 Losers, and Index Summary."""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Tuple

from config import Settings
from scrapers.base import build_http_session, clean_html_text

logger = logging.getLogger(__name__)


class MarketMoversScraper:
    """Fetches NSE India Top 10 Gainers, Top 10 Losers, and key index closes."""

    BASE_URL = "https://www.nseindia.com"
    GAINERS_URL = "https://www.nseindia.com/api/live-analysis-variations?index=gainers"
    LOSERS_URL = "https://www.nseindia.com/api/live-analysis-variations?index=loosers"
    INDICES_URL = "https://www.nseindia.com/api/allIndices"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = build_http_session(settings.user_agent)

    def _prime_session(self) -> None:
        self.session.headers.update(
            {
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": "https://www.nseindia.com/",
            }
        )
        self.session.get(self.BASE_URL, timeout=self.settings.request_timeout)
        self.session.headers.update(
            {
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://www.nseindia.com/market-data/top-gainers-losers",
            }
        )

    def fetch(self) -> Dict[str, object]:
        gainers: List[dict] = []
        losers: List[dict] = []
        indices: List[dict] = []

        try:
            self._prime_session()
            gainers = self._fetch_variations(self.GAINERS_URL, limit=10)
            losers = self._fetch_variations(self.LOSERS_URL, limit=10)
            indices = self._fetch_key_indices()
            logger.info(
                "MarketMovers fetched %d gainers, %d losers, %d indices",
                len(gainers),
                len(losers),
                len(indices),
            )
        except Exception as exc:
            logger.warning("MarketMovers scraper failed: %s", exc)

        return {"gainers": gainers, "losers": losers, "indices": indices}

    def _fetch_variations(self, url: str, limit: int = 10) -> List[dict]:
        resp = self.session.get(url, timeout=self.settings.request_timeout)
        resp.raise_for_status()
        payload = resp.json()

        # NSE returns buckets like {"NIFTY": {"data": [...]}, "FOSec": {"data": [...]}, "allSec": {"data": [...]}}
        rows: List[dict] = []
        if isinstance(payload, dict):
            for key in ("FOSec", "NIFTY", "allSec", "BANKNIFTY"):
                bucket = payload.get(key)
                if isinstance(bucket, dict) and isinstance(bucket.get("data"), list) and bucket["data"]:
                    rows = bucket["data"]
                    break
            if not rows and isinstance(payload.get("data"), list):
                rows = payload["data"]

        parsed: List[dict] = []
        for item in rows:
            symbol = clean_html_text(str(item.get("symbol") or ""))
            if not symbol or "-RE" in symbol or symbol.endswith("-BE"):
                continue
            ltp = float(item.get("ltp") or item.get("lastPrice") or 0)
            if ltp < 20.0:
                continue
            pchange = float(item.get("perChange") or item.get("pChange") or 0)
            prev_close = float(item.get("prev_price") or item.get("previousClose") or 0)
            parsed.append(
                {
                    "symbol": symbol,
                    "ltp": ltp,
                    "pchange": pchange,
                    "prev_close": prev_close,
                }
            )
            if len(parsed) >= limit:
                break
        return parsed

    def _fetch_key_indices(self) -> List[dict]:
        targets = {
            "NIFTY 50", "NIFTY BANK", "INDIA VIX", "NIFTY MIDCAP 100",
            "NIFTY IT", "NIFTY PHARMA", "NIFTY AUTO", "NIFTY METAL",
            "NIFTY ENERGY", "NIFTY FMCG", "NIFTY PSU BANK", "NIFTY REALTY",
        }
        results: List[dict] = []
        try:
            resp = self.session.get(self.INDICES_URL, timeout=self.settings.request_timeout)
            resp.raise_for_status()
            data = resp.json().get("data", [])
            for row in data:
                name = clean_html_text(str(row.get("index") or ""))
                if name in targets:
                    results.append(
                        {
                            "name": name,
                            "last": float(row.get("last") or 0),
                            "pchange": float(row.get("percentChange") or 0),
                        }
                    )
        except Exception as exc:
            logger.warning("NSE indices fetch failed (non-fatal): %s", exc)
        return results

    @staticmethod
    def attach_reasons(movers: List[dict], recent_articles: List[dict]) -> List[dict]:
        """Match each gainer/loser against recent news/filings to infer a possible reason."""
        for m in movers:
            sym = m["symbol"].lower()
            sym_clean = re.sub(r"[^a-z0-9]", "", sym)
            matched_reason = ""
            for art in recent_articles:
                title = str(art.get("title") or "")
                company = str(art.get("company") or "")
                haystack = f"{title} {company}".lower()
                if re.search(rf"\b{re.escape(sym)}\b", haystack) or (
                    len(sym_clean) >= 4 and sym_clean in re.sub(r"[^a-z0-9]", "", haystack)
                ):
                    expl = str(art.get("explanation") or "").strip()
                    matched_reason = expl if expl else title
                    break
            if not matched_reason:
                direction = "buying interest" if m["pchange"] >= 0 else "profit-booking / selling pressure"
                matched_reason = f"Sectoral momentum or {direction} (no specific exchange filing today)."
            m["reason"] = matched_reason[:140]
        return movers
