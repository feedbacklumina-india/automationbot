"""SQLite persistence layer for StockPulse News Bot."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Set, Tuple

from processing.analyzer import AnalyzedArticle
from processing.deduplicator import canonicalize_url, title_hash


class StockPulseDB:
    """Stores collected stories, daily reports, and WhatsApp delivery logs."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    canonical_url TEXT UNIQUE NOT NULL,
                    title_hash TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    company TEXT NOT NULL,
                    sector TEXT NOT NULL,
                    category TEXT NOT NULL,
                    sentiment TEXT NOT NULL,
                    importance INTEGER NOT NULL,
                    potential_impact TEXT NOT NULL,
                    time_horizon TEXT NOT NULL,
                    explanation TEXT NOT NULL,
                    importance_score REAL NOT NULL,
                    selected_for_report INTEGER DEFAULT 0,
                    report_date TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_articles_report_date ON articles(report_date);
                CREATE INDEX IF NOT EXISTS idx_articles_title_hash ON articles(title_hash);

                CREATE TABLE IF NOT EXISTS daily_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_date TEXT NOT NULL,
                    story_count INTEGER NOT NULL,
                    report_text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS delivery_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id INTEGER NOT NULL,
                    target_group_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    response_json TEXT,
                    error_message TEXT,
                    attempted_at TEXT NOT NULL,
                    FOREIGN KEY(report_id) REFERENCES daily_reports(id)
                );
                """
            )

    def get_weekly_stories(
        self,
        days: int = 7,
        limit: int = 28,
        edition_dt: datetime | None = None,
    ) -> List[dict]:
        """Fetch top-ranked stories from Monday 00:00 IST to Sunday of the edition week."""
        ist = timezone(timedelta(hours=5, minutes=30))
        now_ist = (edition_dt or datetime.now(timezone.utc)).astimezone(ist)
        # weekday(): Monday=0 .. Sunday=6
        monday_ist = (now_ist - timedelta(days=now_ist.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        cutoff = monday_ist.astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT canonical_url, title, source, published_at, company, sector,
                       category, sentiment, importance, potential_impact,
                       time_horizon, explanation, importance_score
                FROM articles
                WHERE created_at >= ?
                ORDER BY importance_score DESC, importance DESC
                LIMIT ?
                """,
                (cutoff, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_recently_sent(self, days: int = 3) -> Tuple[Set[str], List[str]]:
        """Return URLs and titles of stories already included in recent reports."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT canonical_url, title
                FROM articles
                WHERE selected_for_report = 1 AND created_at >= ?
                """,
                (cutoff,),
            ).fetchall()
        urls = {row["canonical_url"] for row in rows}
        titles = [row["title"] for row in rows]
        return urls, titles

    def save_articles(self, items: List[AnalyzedArticle], selected_urls: Set[str], report_date: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for item in items:
                c_url = item.article.metadata.get("canonical_url") or canonicalize_url(item.article.url)
                t_hash = item.article.metadata.get("title_hash") or title_hash(item.article.title)
                is_selected = 1 if item.article.url in selected_urls else 0
                conn.execute(
                    """
                    INSERT INTO articles (
                        canonical_url, title_hash, title, source, published_at,
                        company, sector, category, sentiment, importance,
                        potential_impact, time_horizon, explanation, importance_score,
                        selected_for_report, report_date, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(canonical_url) DO UPDATE SET
                        importance = excluded.importance,
                        importance_score = excluded.importance_score,
                        selected_for_report = MAX(articles.selected_for_report, excluded.selected_for_report),
                        report_date = COALESCE(excluded.report_date, articles.report_date)
                    """,
                    (
                        c_url,
                        t_hash,
                        item.article.title,
                        item.article.source,
                        item.article.published_at.isoformat(),
                        item.company,
                        item.sector,
                        item.category,
                        item.sentiment,
                        item.importance,
                        item.potential_impact,
                        item.time_horizon,
                        item.explanation,
                        item.importance_score,
                        is_selected,
                        report_date if is_selected else None,
                        now_iso,
                    ),
                )

    def save_report(self, report_date: str, story_count: int, report_text: str, metadata: dict) -> int:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO daily_reports (report_date, story_count, report_text, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (report_date, story_count, report_text, json.dumps(metadata), now_iso),
            )
            return int(cur.lastrowid)

    def log_delivery(
        self,
        report_id: int,
        target_group_id: str,
        status: str,
        response_payload: dict | None = None,
        error_message: str | None = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO delivery_logs (report_id, target_group_id, status, response_json, error_message, attempted_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    target_group_id,
                    status,
                    json.dumps(response_payload) if response_payload else None,
                    error_message,
                    now_iso,
                ),
            )
