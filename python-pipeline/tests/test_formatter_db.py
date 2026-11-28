"""Tests for Stage 5 WhatsApp report formatting and SQLite persistence."""

from datetime import datetime, timezone
from pathlib import Path

from processing.analyzer import NewsAnalyzer
from reporting.formatter import ReportFormatter
from scrapers.base import RawArticle
from storage.db import StockPulseDB


def test_formatter_and_sqlite_persistence(tmp_path: Path):
    db_file = tmp_path / "test_stockpulse.db"
    db = StockPulseDB(db_file)

    art1 = RawArticle(
        title="Reliance Industries announces Rs 15,000 crore refinery upgrade",
        url="https://www.business-standard.com/companies/ril-upgrade",
        source="Business Standard",
        published_at=datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc),
        source_credibility=0.90,
    )
    art2 = RawArticle(
        title="SEBI fines firm Rs 2 crore over disclosure delay",
        url="https://www.moneycontrol.com/news/sebi-fine",
        source="Moneycontrol",
        published_at=datetime(2026, 11, 28, 11, 0, tzinfo=timezone.utc),
        source_credibility=0.85,
    )

    analyzed = NewsAnalyzer().analyze_many([art1, art2])
    for idx, item in enumerate(analyzed):
        item.importance_score = 90.0 - idx

    report_text, meta = ReportFormatter().format_daily_brief(
        analyzed,
        report_dt=datetime(2026, 11, 28, 12, 30, tzinfo=timezone.utc),
    )

    assert "⚡ *StockPulse Update*" in report_text
    assert "28 Nov 2026" in report_text
    assert "*1. RELIANCE INDUSTRIES*" in report_text
    assert "🔗 https://www.business-standard.com/companies/ril-upgrade" in report_text
    assert "📈 *Market Pulse*" in report_text
    assert "⚠️ _Info only, not investment advice._" in report_text
    assert meta["positive"] == 1
    assert meta["negative"] == 1

    db.save_articles(analyzed, selected_urls={art1.url, art2.url}, report_date="2026-11-28")
    report_id = db.save_report("2026-11-28", len(analyzed), report_text, meta)
    db.log_delivery(report_id, "120363000000000000@g.us", "sent", {"ok": True})

    sent_urls, sent_titles = db.get_recently_sent(days=3)
    assert "https://business-standard.com/companies/ril-upgrade" in sent_urls
    assert len(sent_titles) == 2

    messages, msg_meta = ReportFormatter().format_daily_brief_messages(
        analyzed,
        report_dt=datetime(2026, 11, 28, 12, 30, tzinfo=timezone.utc),
    )
    # 1 header + 2 stories + 1 overview = 4 separate messages
    assert len(messages) == 4
    assert "📌 *2 Key Market & Geopolitical Alerts*" in messages[0]
    assert "*1. RELIANCE INDUSTRIES*" in messages[1]
    assert "*2. SEBI / MARKET REGULATION*" in messages[2]
    assert "📈 *Market Pulse*" in messages[3]
    assert msg_meta["story_count"] == 2
