"""BSE India corporate announcements scraper."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import List

from dateutil import parser as date_parser

from config import Settings
from .base import RawArticle, build_http_session, clean_html_text
from .nse_india import MATERIAL_SUBJECT_KEYWORDS, ROUTINE_SKIP_KEYWORDS

logger = logging.getLogger(__name__)


class BseAnnouncementsScraper:
    """Fetches recent corporate filings from BSE India's announcements API."""

    API_URL = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = build_http_session(settings.user_agent)

    def fetch(self) -> List[RawArticle]:
        articles: List[RawArticle] = []
        now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
        prev_ist = now_ist - timedelta(days=1)

        params = {
            "pageno": "1",
            "strCat": "-1",
            "strPrevDate": prev_ist.strftime("%Y%m%d"),
            "strScrip": "",
            "strSearch": "P",
            "strToDate": now_ist.strftime("%Y%m%d"),
            "strType": "C",
            "subcategory": "-1",
        }

        try:
            self.session.headers.update(
                {
                    "Accept": "application/json, text/plain, */*",
                    "Referer": "https://www.bseindia.com/",
                    "Origin": "https://www.bseindia.com",
                }
            )
            resp = self.session.get(self.API_URL, params=params, timeout=self.settings.request_timeout)
            resp.raise_for_status()
            data = resp.json()
            rows = data.get("Table", []) if isinstance(data, dict) else []

            for row in rows[:250]:
                article = self._parse_row(row)
                if article is not None:
                    articles.append(article)

            logger.info("BSE India fetched %d material announcements", len(articles))
        except Exception as exc:
            logger.warning("BSE India scraper failed (non-fatal): %s", exc)

        return articles

    def _parse_row(self, row: dict) -> RawArticle | None:
        company = clean_html_text(row.get("SLONGNAME") or row.get("SNAME"))
        headline = clean_html_text(row.get("HEADLINE") or row.get("NEWSSUB"))
        category = clean_html_text(row.get("CATEGORYNAME") or "Corporate Announcement")
        more = clean_html_text(row.get("MORE") or "")

        combined_lower = f"{headline} {more} {category}".lower()
        if any(skip in combined_lower for skip in ROUTINE_SKIP_KEYWORDS):
            return None
        if not any(kw in combined_lower for kw in MATERIAL_SUBJECT_KEYWORDS):
            return None

        att = clean_html_text(row.get("ATTACHMENTNAME"))
        scrip_cd = clean_html_text(str(row.get("SCRIP_CD") or ""))
        if att:
            url = f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{att.lstrip('/')}"
        elif row.get("NSURL"):
            url = clean_html_text(row.get("NSURL"))
        elif scrip_cd:
            url = f"https://www.bseindia.com/stock-share-price/x/x/{scrip_cd}/"
        else:
            return None

        published_at = self._parse_bse_date(row.get("DT_TM") or row.get("NEWS_DT"))
        title = f"{company}: {headline}" if company and headline and not headline.lower().startswith(company.lower()) else (headline or company)
        if not title:
            return None

        summary = more[:500] if more else f"Official BSE filing ({category}) by {company}: {headline}."

        return RawArticle(
            title=title,
            url=url,
            source="BSE India",
            published_at=published_at,
            summary=summary,
            raw_category=category,
            company_hint=company,
            is_official_filing=True,
            source_credibility=self.settings.credibility.get("BSE India"),
            metadata={"scrip_code": scrip_cd, "category": category},
        )

    @staticmethod
    def _parse_bse_date(dt_str: str | None) -> datetime:
        if not dt_str:
            return datetime.now(timezone.utc)
        try:
            dt = date_parser.parse(dt_str)
            if dt.tzinfo is None:
                ist = timezone(timedelta(hours=5, minutes=30))
                dt = dt.replace(tzinfo=ist)
            return dt.astimezone(timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)
