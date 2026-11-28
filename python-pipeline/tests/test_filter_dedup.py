"""Tests for Stage 2 filtering and duplicate detection."""

from datetime import datetime, timedelta, timezone

from config import Settings
from processing.deduplicator import NewsDeduplicator
from processing.filter import NewsFilter
from scrapers.base import RawArticle


def _make_article(
    title: str,
    url: str = "https://example.com/news/1",
    source: str = "Moneycontrol",
    summary: str = "",
    hours_ago: float = 2.0,
    credibility: float = 0.85,
    is_official: bool = False,
) -> RawArticle:
    return RawArticle(
        title=title,
        url=url,
        source=source,
        published_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
        summary=summary,
        is_official_filing=is_official,
        source_credibility=credibility,
    )


def test_filter_rejects_clickbait_and_stale_keeps_material_news():
    settings = Settings(lookback_hours=24)
    filt = NewsFilter(settings)

    articles = [
        _make_article("Top 5 stocks to buy today for multibagger returns"),
        _make_article("Reliance Industries announces Rs 25,000 crore green energy investment", hours_ago=3),
        _make_article("OPEC supply cuts push Brent crude oil higher, impacting Asian markets", hours_ago=2),
        _make_article("Infosys Q3 net profit rises 12% YoY", hours_ago=40),  # stale
        _make_article("Bitcoin surges past $90k amid crypto rally", hours_ago=1),
    ]

    kept = filt.filter_articles(articles)
    assert len(kept) == 2
    assert any("Reliance Industries" in a.title for a in kept)
    assert any("OPEC" in a.title for a in kept)


def test_deduplicator_clusters_cross_source_duplicates_and_respects_history():
    dedup = NewsDeduplicator()

    articles = [
        _make_article(
            "HDFC Bank Q3 net profit jumps 18% to Rs 17,200 crore",
            url="https://news.google.com/rss/articles/abc?utm_source=1",
            source="Google News",
            credibility=0.72,
        ),
        _make_article(
            "HDFC Bank Q3 net profit jumps 18% YoY to Rs 17,200 crore on strong loan growth",
            url="https://www.business-standard.com/finance/hdfc-bank-q3-results?utm_medium=rss",
            source="Business Standard",
            summary="HDFC Bank reported an 18% increase in net profit for the December quarter.",
            credibility=0.90,
        ),
        _make_article(
            "Larsen & Toubro wins Rs 4,500 crore metro rail contract in Maharashtra",
            url="https://www.moneycontrol.com/news/lt-order-win.html",
            source="Moneycontrol",
            credibility=0.85,
        ),
    ]

    unique = dedup.deduplicate(
        articles,
        previously_sent_urls={"https://www.moneycontrol.com/news/lt-order-win.html"},
    )
    assert len(unique) == 1
    assert unique[0].source == "Business Standard"
    assert "Google News" in unique[0].metadata["corroborating_sources"]
