"""Main entrypoint for StockPulse News Bot Python intelligence pipeline."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

from config import Settings, get_settings
from processing import NewsAnalyzer, NewsDeduplicator, NewsFilter, NewsRanker
from reporting import ReportFormatter, WeeklyExpressPDFGenerator, WhatsAppReportSender
from scrapers import (
    BseAnnouncementsScraper,
    IpoScraper,
    MarketMoversScraper,
    NseAnnouncementsScraper,
    RawArticle,
    RssNewsScraper,
)
from storage import StockPulseDB


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def run_pipeline(
    settings: Settings,
    dry_run: bool = False,
    skip_nse: bool = False,
    skip_bse: bool = False,
    save_report_path: Path | None = None,
) -> int:
    logger = logging.getLogger("stockpulse.main")
    db = StockPulseDB(settings.db_path)

    # Stage 1: Collect news
    raw_articles: List[RawArticle] = []
    if not skip_nse:
        raw_articles.extend(NseAnnouncementsScraper(settings).fetch())
    if not skip_bse:
        raw_articles.extend(BseAnnouncementsScraper(settings).fetch())
    raw_articles.extend(RssNewsScraper(settings).fetch())

    logger.info("Stage 1 complete: collected %d raw items", len(raw_articles))

    # Stage 2: Filter noise & stale articles
    filtered = NewsFilter(settings).filter_articles(raw_articles)

    # Stage 2b / 4b: Deduplicate across sources & recent history
    prev_urls, prev_titles = db.get_recently_sent(days=3)
    unique_articles = NewsDeduplicator().deduplicate(
        filtered,
        previously_sent_urls=prev_urls,
        previously_sent_titles=prev_titles,
    )

    # Stage 3: Analyse news locally
    analyzed = NewsAnalyzer().analyze_many(unique_articles)

    # Stage 4: Rank & select top 10-12 stories
    selected = NewsRanker(settings).select_top_stories(analyzed)

    # Stage 5: Generate daily report
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    report_date_iso = now_ist.strftime("%Y-%m-%d")

    formatter = ReportFormatter()
    report_text, metadata = formatter.format_daily_brief(selected)
    individual_messages = None
    if settings.send_mode == "one-by-one":
        individual_messages, _ = formatter.format_daily_brief_messages(selected)

    selected_urls = set() if dry_run else {item.article.url for item in selected}
    db.save_articles(analyzed, selected_urls=selected_urls, report_date=report_date_iso)
    report_id = db.save_report(
        report_date=report_date_iso,
        story_count=len(selected),
        report_text=report_text,
        metadata=metadata,
    )

    if save_report_path:
        save_report_path.parent.mkdir(parents=True, exist_ok=True)
        save_report_path.write_text(report_text, encoding="utf-8")
        logger.info("Saved formatted report to %s", save_report_path)

    if dry_run:
        logger.info("DRY_RUN enabled: skipping WhatsApp delivery (report_id=%d, send_mode=%s).", report_id, settings.send_mode)
        preview_output = report_text
        if individual_messages:
            preview_output = "\n\n".join(
                f"--- [Message {i}/{len(individual_messages)}] ---\n{msg}"
                for i, msg in enumerate(individual_messages, start=1)
            )
        try:
            print(preview_output)
        except UnicodeEncodeError:
            sys.stdout.buffer.write((preview_output + "\n").encode("utf-8"))
        db.log_delivery(report_id, settings.whatsapp_target_group_id or "DRY_RUN", "dry_run")
        return 0

    if not selected:
        logger.warning("No stories selected; skipping WhatsApp send.")
        db.log_delivery(report_id, settings.whatsapp_target_group_id, "skipped", error_message="0 stories selected")
        return 0

    # Stage 6: Send to WhatsApp group via Baileys service
    sender = WhatsAppReportSender(settings)
    try:
        response = sender.send_report(
            report_text=report_text,
            report_date=report_date_iso,
            messages=individual_messages,
        )
        db.log_delivery(report_id, settings.whatsapp_target_group_id, "sent", response_payload=response)
        return 0
    except Exception as exc:
        logger.error("WhatsApp delivery failed: %s", exc)
        db.log_delivery(report_id, settings.whatsapp_target_group_id, "failed", error_message=str(exc))
        return 1


def run_weekly_express(
    settings: Settings,
    dry_run: bool = False,
    skip_nse: bool = False,
    skip_bse: bool = False,
    save_report_path: Path | None = None,
) -> int:
    logger = logging.getLogger("stockpulse.weekly")
    db = StockPulseDB(settings.db_path)

    stories = db.get_weekly_stories(days=7, limit=28)
    if len(stories) < 8:
        logger.info("Weekly DB has %d stories; running fresh collection to enrich edition.", len(stories))
        raw_articles: List[RawArticle] = []
        if not skip_nse:
            raw_articles.extend(NseAnnouncementsScraper(settings).fetch())
        if not skip_bse:
            raw_articles.extend(BseAnnouncementsScraper(settings).fetch())
        raw_articles.extend(RssNewsScraper(settings).fetch())
        filtered = NewsFilter(settings).filter_articles(raw_articles)
        unique_articles = NewsDeduplicator().deduplicate(filtered)
        analyzed = NewsAnalyzer().analyze_many(unique_articles)
        for item in analyzed:
            item.importance_score = item.importance * 10.0
        db.save_articles(analyzed, selected_urls=set(), report_date=None)
        stories = db.get_weekly_stories(days=7, limit=28)

    ipo_data = IpoScraper(settings).fetch()

    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    date_iso = now_ist.strftime("%Y-%m-%d")
    pdf_path = save_report_path or (Path(__file__).resolve().parent.parent / "reports" / f"The_Weekly_Express_{date_iso}.pdf")

    WeeklyExpressPDFGenerator().generate(stories, pdf_path, ipo_data=ipo_data)
    logger.info("Generated The Weekly Express PDF (%d stories): %s", len(stories), pdf_path)

    if dry_run:
        logger.info("DRY_RUN enabled: skipping WhatsApp PDF delivery.")
        print(f"Weekly Express PDF generated: {pdf_path}")
        return 0

    sender = WhatsAppReportSender(settings)
    caption = (
        f"📰 *THE WEEKLY EXPRESS* — Sunday Edition ({now_ist.strftime('%d %b %Y')})\n"
        f"📊 {len(stories)} Top Market, Corporate & Geopolitical Stories\n"
        "⚠️ _Informational purposes only._"
    )
    sender.send_pdf(pdf_path=pdf_path, caption=caption, report_date=date_iso)
    return 0


def run_market_close(
    settings: Settings,
    dry_run: bool = False,
) -> int:
    logger = logging.getLogger("stockpulse.market_close")
    db = StockPulseDB(settings.db_path)

    movers_data = MarketMoversScraper(settings).fetch()
    gainers = movers_data.get("gainers", [])
    losers = movers_data.get("losers", [])
    indices = movers_data.get("indices", [])

    if not gainers and not losers:
        logger.warning("No market movers data returned from NSE.")
        return 1

    recent_articles = db.get_weekly_stories(days=2, limit=100)
    # Also fetch live NSE corporate announcements so movers get real-time filing reasons
    try:
        live_nse = NseAnnouncementsScraper(settings).fetch()
        for art in live_nse:
            recent_articles.append({
                "title": art.title,
                "company": art.company_hint,
                "explanation": art.summary,
            })
    except Exception:
        pass
    MarketMoversScraper.attach_reasons(gainers, recent_articles)
    MarketMoversScraper.attach_reasons(losers, recent_articles)

    messages = ReportFormatter().format_market_close_messages(gainers, losers, indices)
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    date_iso = now_ist.strftime("%Y-%m-%d")

    if dry_run:
        preview = "\n\n".join(f"--- [Message {i}/{len(messages)}] ---\n{m}" for i, m in enumerate(messages, 1))
        try:
            print(preview)
        except UnicodeEncodeError:
            sys.stdout.buffer.write((preview + "\n").encode("utf-8"))
        return 0

    sender = WhatsAppReportSender(settings)
    sender.send_report(report_text="\n\n".join(messages), report_date=date_iso, messages=messages)
    logger.info("Sent Market Close Top 10 Gainers & Losers (%d messages).", len(messages))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="StockPulse Indian Stock Market WhatsApp Bot Pipeline")
    parser.add_argument("--dry-run", action="store_true", help="Run full pipeline and print report without sending")
    parser.add_argument("--weekly", action="store_true", help="Generate and send The Weekly Express Sunday PDF")
    parser.add_argument("--market-close", action="store_true", help="Send post-market Top 10 Gainers & Losers")
    parser.add_argument("--skip-nse", action="store_true", help="Skip NSE India scraper")
    parser.add_argument("--skip-bse", action="store_true", help="Skip BSE India scraper")
    parser.add_argument("--output", type=Path, default=None, help="Optional path to save generated report text or PDF")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    cfg = get_settings()
    configure_logging(cfg.log_level)
    if args.weekly:
        exit_code = run_weekly_express(
            settings=cfg,
            dry_run=args.dry_run or cfg.dry_run,
            skip_nse=args.skip_nse,
            skip_bse=args.skip_bse,
            save_report_path=args.output,
        )
    elif args.market_close:
        exit_code = run_market_close(
            settings=cfg,
            dry_run=args.dry_run or cfg.dry_run,
        )
    else:
        exit_code = run_pipeline(
            settings=cfg,
            dry_run=args.dry_run or cfg.dry_run,
            skip_nse=args.skip_nse,
            skip_bse=args.skip_bse,
            save_report_path=args.output,
        )
    sys.exit(exit_code)
