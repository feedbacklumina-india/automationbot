"""Stage 5: Generate compact, attractive WhatsApp market & geopolitics updates."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Tuple

from processing.analyzer import AnalyzedArticle


class ReportFormatter:
    """Formats selected stories into compact, attractive WhatsApp messages."""

    DIVIDER = "━━━━━━━━━━"

    @staticmethod
    def _ist_date_string(dt: datetime | None = None) -> str:
        ist = timezone(timedelta(hours=5, minutes=30))
        now_ist = (dt or datetime.now(timezone.utc)).astimezone(ist)
        return now_ist.strftime("%d %b %Y, %I:%M %p IST").lstrip("0")

    @staticmethod
    def _sentiment_badge(sentiment: str) -> str:
        if sentiment == "Positive":
            return "🟢"
        if sentiment == "Negative":
            return "🔴"
        return "🟡"

    @staticmethod
    def _short_headline(title: str, limit: int = 105) -> str:
        text = " ".join(title.split())
        if len(text) <= limit:
            return text
        return text[: limit - 1].rstrip(" ,;:-") + "…"

    def _format_story_card(self, idx: int, item: AnalyzedArticle) -> str:
        badge = self._sentiment_badge(item.sentiment)
        sector_icon = "🌍" if item.sector == "Geopolitics" else "🏭"
        company_upper = item.company.upper()
        headline = self._short_headline(item.article.title)
        takeaway = self._short_headline(item.explanation, limit=145)

        return "\n".join(
            [
                f"{badge} *{idx}. {company_upper}* • {sector_icon} {item.sector}",
                f"*{headline}*",
                f"💡 {takeaway}",
                f"📊 {item.sentiment} • ⭐ {item.importance}/10",
                f"🔗 {item.article.url}",
            ]
        )

    def format_daily_brief_messages(
        self,
        stories: List[AnalyzedArticle],
        report_dt: datetime | None = None,
    ) -> Tuple[List[str], Dict]:
        """Return compact header, individual story cards, and short overview as separate messages."""
        date_str = self._ist_date_string(report_dt)

        if not stories:
            return [], {
                "date": date_str,
                "story_count": 0,
                "positive": 0,
                "negative": 0,
                "neutral": 0,
                "top_sector": "N/A",
            }

        sentiment_counts = Counter(s.sentiment for s in stories)
        sector_counts = Counter(s.sector for s in stories)
        top_sector = sector_counts.most_common(1)[0][0] if sector_counts else "Broad Market"
        geo_count = sum(1 for s in stories if s.sector == "Geopolitics" or s.category == "Geopolitics & Global")

        header_msg = "\n".join(
            [
                f"⚡ *StockPulse Update* • {date_str}",
                f"📌 *{len(stories)} Key Market & Geopolitical Alerts*",
            ]
        )

        messages: List[str] = [header_msg]
        for idx, item in enumerate(stories, start=1):
            messages.append(self._format_story_card(idx, item))

        pos_count = sentiment_counts.get("Positive", 0)
        neg_count = sentiment_counts.get("Negative", 0)
        neu_count = sentiment_counts.get("Neutral", 0)
        geo_tag = f" • 🌍 {geo_count} Global" if geo_count else ""

        overview_msg = "\n".join(
            [
                "📈 *Market Pulse*",
                f"🟢 {pos_count} Pos • 🔴 {neg_count} Neg • 🟡 {neu_count} Neu",
                f"🏭 Focus: *{top_sector}*{geo_tag}",
                "⚠️ _Info only, not investment advice._",
            ]
        )
        messages.append(overview_msg)

        metadata = {
            "date": date_str,
            "story_count": len(stories),
            "positive": pos_count,
            "negative": neg_count,
            "neutral": neu_count,
            "top_sector": top_sector,
            "geopolitics_count": geo_count,
        }
        return messages, metadata

    def format_daily_brief(
        self,
        stories: List[AnalyzedArticle],
        report_dt: datetime | None = None,
    ) -> Tuple[str, Dict]:
        messages, metadata = self.format_daily_brief_messages(stories, report_dt=report_dt)
        if not messages:
            return (
                f"⚡ *StockPulse Update* • {metadata['date']}\nNo new high-impact stories since last update.",
                metadata,
            )
        return f"\n\n{self.DIVIDER}\n\n".join(messages), metadata
