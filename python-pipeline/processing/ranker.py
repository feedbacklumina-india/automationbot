"""Stage 4: Rank analysed stories and select the best 10-12 daily stories."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, List

from config import Settings
from .analyzer import AnalyzedArticle

logger = logging.getLogger(__name__)


class NewsRanker:
    """Ranks analysed stories across 5 criteria and picks top 10-12 diverse stories."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def select_top_stories(self, analyzed: List[AnalyzedArticle]) -> List[AnalyzedArticle]:
        now = datetime.now(timezone.utc)

        for item in analyzed:
            item.importance_score = self._score_story(item, now)

        ranked = sorted(analyzed, key=lambda x: x.importance_score, reverse=True)

        selected: List[AnalyzedArticle] = []
        sector_counts: Dict[str, int] = {}
        company_counts: Dict[str, int] = {}
        official_filing_count = 0
        max_official_filings = max(2, self.settings.max_stories // 2)

        # Ensure at least 1-2 high-signal Geopolitics stories are included when available
        geo_candidates = [item for item in ranked if item.sector == "Geopolitics" or item.category == "Geopolitics & Global"]
        for geo_item in geo_candidates[:2]:
            if len(selected) >= max(1, self.settings.max_stories // 3):
                break
            selected.append(geo_item)
            comp_key = geo_item.company.lower()
            sec_key = geo_item.sector.lower()
            company_counts[comp_key] = company_counts.get(comp_key, 0) + 1
            sector_counts[sec_key] = sector_counts.get(sec_key, 0) + 1

        selected_urls = {s.article.url for s in selected}

        # First pass: enforce diversity (max 1 per company, max 3 per sector, balanced filings vs news)
        for item in ranked:
            if len(selected) >= self.settings.max_stories:
                break
            if item.article.url in selected_urls:
                continue
            comp_key = item.company.lower()
            sec_key = item.sector.lower()
            if company_counts.get(comp_key, 0) >= 1 and comp_key not in {"indian market", "indian equities (nifty/sensex)", "global geopolitics"}:
                continue
            if sector_counts.get(sec_key, 0) >= 3 and len(ranked) > self.settings.max_stories:
                continue
            if item.article.is_official_filing and official_filing_count >= max_official_filings and len(ranked) > self.settings.max_stories:
                continue
            selected.append(item)
            selected_urls.add(item.article.url)
            company_counts[comp_key] = company_counts.get(comp_key, 0) + 1
            sector_counts[sec_key] = sector_counts.get(sec_key, 0) + 1
            if item.article.is_official_filing:
                official_filing_count += 1

        # Second pass: backfill up to min_stories/max_stories if diversity caps left room
        if len(selected) < self.settings.min_stories:
            selected_urls = {s.article.url for s in selected}
            for item in ranked:
                if len(selected) >= self.settings.max_stories:
                    break
                if item.article.url not in selected_urls:
                    selected.append(item)
                    selected_urls.add(item.article.url)

        logger.info("Ranker selected %d top stories from %d candidates", len(selected), len(analyzed))
        return selected

    @staticmethod
    def _score_story(item: AnalyzedArticle, now: datetime) -> float:
        # 1. Financial significance (0 - 40)
        financial_sig = (item.importance / 10.0) * 35.0 + (5.0 if item.extracted_figures else 0.0)

        # 2. Company / sector impact & corroboration (0 - 20)
        corrob = min(len(item.article.metadata.get("corroborating_sources", [])), 3)
        impact_score = (10.0 if item.potential_impact == "High" else 6.0 if item.potential_impact == "Medium" else 2.0)
        impact_score += corrob * 3.3

        # 3. Source credibility (0 - 15)
        credibility_score = item.article.source_credibility * 15.0

        # 4. Freshness (0 - 15)
        age_hours = max(0.0, (now - item.article.published_at).total_seconds() / 3600.0)
        freshness_score = max(0.0, 15.0 * (1.0 - min(age_hours, 36.0) / 36.0))

        # 5. Market relevance & factuality (0 - 10)
        relevance_score = 10.0 if item.is_factual else 2.5

        return round(financial_sig + impact_score + credibility_score + freshness_score + relevance_score, 3)
