"""Tests for Stage 3 NLP analysis and Stage 4 ranking/selection."""

from datetime import datetime, timedelta, timezone

from config import Settings
from processing.analyzer import NewsAnalyzer
from processing.ranker import NewsRanker
from scrapers.base import RawArticle


def test_analyzer_extracts_company_sector_sentiment_and_figures():
    article = RawArticle(
        title="Reliance Industries announces Rs 30,000 crore solar expansion investment",
        url="https://www.nseindia.com/announcement/123",
        source="NSE India",
        published_at=datetime.now(timezone.utc) - timedelta(hours=1),
        summary="Reliance Industries approved a Rs 30,000 crore capex plan for renewable energy manufacturing.",
        is_official_filing=True,
        source_credibility=1.0,
    )

    analyzed = NewsAnalyzer().analyze(article)
    assert analyzed.company == "Reliance Industries"
    assert analyzed.sector == "Energy"
    assert analyzed.sentiment == "Positive"
    assert analyzed.importance >= 8
    assert analyzed.potential_impact == "High"
    assert analyzed.time_horizon == "Long-term"
    assert analyzed.is_factual is True
    assert any("30,000 crore" in f.lower() for f in analyzed.extracted_figures)


def test_ranker_selects_between_min_and_max_stories_with_diversity():
    settings = Settings(min_stories=10, max_stories=12)
    analyzer = NewsAnalyzer()
    ranker = NewsRanker(settings)

    sample_titles = [
        ("RBI cuts repo rate by 25 bps to boost banking liquidity", "Economic Times", 0.88),
        ("Infosys Q4 net profit rises 11% YoY to Rs 7,100 crore", "Business Standard", 0.90),
        ("HDFC Bank posts 15% loan growth in Q3 update", "Moneycontrol", 0.85),
        ("Tata Motors bags Rs 2,500 crore electric bus order", "NSE India", 1.00),
        ("Sun Pharma receives USFDA approval for key specialty drug", "BSE India", 1.00),
        ("Larsen & Toubro wins Rs 5,000 crore defence infrastructure contract", "Business Standard", 0.90),
        ("Bharti Airtel ARPU rises 8% YoY on 5G tariff hikes", "Economic Times", 0.88),
        ("ITC board approves Rs 1,200 crore FMCG plant expansion", "Moneycontrol", 0.85),
        ("Tata Steel reports 14% drop in quarterly profit amid weak steel prices", "Business Standard", 0.90),
        ("SEBI imposes Rs 5 crore penalty on brokerage for compliance lapses", "Moneycontrol", 0.85),
        ("FIIs net buyers of Rs 3,400 crore in Indian equities on Friday", "Economic Times", 0.88),
        ("ONGC signs joint venture agreement for offshore gas block", "NSE India", 1.00),
        ("HAL wins Rs 8,000 crore aircraft maintenance contract", "BSE India", 1.00),
        ("Wipro wins $500 million cloud transformation deal", "Business Standard", 0.90),
    ]

    analyzed = []
    for idx, (title, src, cred) in enumerate(sample_titles):
        art = RawArticle(
            title=title,
            url=f"https://example.com/story/{idx}",
            source=src,
            published_at=datetime.now(timezone.utc) - timedelta(hours=idx % 6),
            is_official_filing=src in {"NSE India", "BSE India"},
            source_credibility=cred,
        )
        analyzed.append(analyzer.analyze(art))

    selected = ranker.select_top_stories(analyzed)
    assert 10 <= len(selected) <= 12
    assert selected[0].importance_score >= selected[-1].importance_score
