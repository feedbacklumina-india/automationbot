"""Duplicate news detection and cross-source clustering."""

from __future__ import annotations

import hashlib
import logging
import re
from typing import List, Set
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from scrapers.base import RawArticle

logger = logging.getLogger(__name__)

STOPWORDS: Set[str] = {
    "a", "an", "the", "and", "or", "for", "of", "in", "on", "to", "with", "by", "at",
    "from", "as", "is", "are", "was", "were", "be", "has", "have", "had", "will",
    "its", "it", "after", "over", "amid", "into", "says", "said", "report", "reports",
    "ltd", "limited", "india", "indian", "corp", "corporation", "co", "company",
    "inc", "plc", "shares", "share", "stock", "stocks", "market", "news",
}


def canonicalize_url(url: str) -> str:
    """Strip tracking query params and normalize URL for deduplication."""
    try:
        parsed = urlparse(url.strip())
        clean_query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith(("utm_", "fbclid", "gclid", "ref", "ocid"))
        ]
        normalized = parsed._replace(
            scheme=parsed.scheme.lower(),
            netloc=parsed.netloc.lower().removeprefix("www."),
            path=parsed.path.rstrip("/"),
            query=urlencode(clean_query),
            fragment="",
        )
        return urlunparse(normalized)
    except Exception:
        return url.strip()


def normalize_title(title: str) -> str:
    text = title.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    tokens = [t for t in text.split() if t not in STOPWORDS and len(t) > 1]
    return " ".join(tokens)


def title_tokens(title: str) -> Set[str]:
    return set(normalize_title(title).split())


def title_hash(title: str) -> str:
    return hashlib.sha256(normalize_title(title).encode("utf-8")).hexdigest()


def jaccard_similarity(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


class NewsDeduplicator:
    """Deduplicates articles across sources and against previously delivered history."""

    def __init__(self, similarity_threshold: float = 0.50) -> None:
        self.similarity_threshold = similarity_threshold

    def deduplicate(
        self,
        articles: List[RawArticle],
        previously_sent_urls: Set[str] | None = None,
        previously_sent_titles: List[str] | None = None,
    ) -> List[RawArticle]:
        prev_urls = {canonicalize_url(u) for u in (previously_sent_urls or set())}
        prev_token_sets = [title_tokens(t) for t in (previously_sent_titles or []) if t]

        # Sort so preferred/credible/official/richer articles become cluster leaders
        sorted_articles = sorted(
            articles,
            key=lambda a: (
                1 if a.is_official_filing else 0,
                a.source_credibility,
                0 if "Google News" in a.source else 1,
                len(a.summary),
                a.published_at.timestamp(),
            ),
            reverse=True,
        )

        seen_urls: Set[str] = set()
        clusters: List[tuple[RawArticle, Set[str]]] = []
        dropped_history = 0
        dropped_dups = 0

        for article in sorted_articles:
            c_url = canonicalize_url(article.url)
            if c_url in prev_urls:
                dropped_history += 1
                continue
            if c_url in seen_urls:
                dropped_dups += 1
                continue

            tokens = title_tokens(article.title)
            if not tokens:
                continue

            # Check against previously sent stories from recent days
            if any(jaccard_similarity(tokens, pt) >= self.similarity_threshold for pt in prev_token_sets):
                dropped_history += 1
                continue

            # Check against current run's clusters
            matched_idx = -1
            for idx, (leader, leader_tokens) in enumerate(clusters):
                if self._is_same_story(article, tokens, leader, leader_tokens):
                    matched_idx = idx
                    break

            if matched_idx >= 0:
                leader, _ = clusters[matched_idx]
                leader.metadata.setdefault("corroborating_sources", [])
                if article.source not in leader.metadata["corroborating_sources"] and article.source != leader.source:
                    leader.metadata["corroborating_sources"].append(article.source)
                # Keep richer summary if leader lacked one
                if len(article.summary) > len(leader.summary) + 40:
                    leader.summary = article.summary
                # Prefer non-Google News direct publisher URL when leader is Google News
                if "Google News" in leader.source and "Google News" not in article.source and article.source_credibility >= 0.78:
                    leader.url = article.url
                    leader.source = article.source
                    leader.source_credibility = article.source_credibility
                seen_urls.add(c_url)
                dropped_dups += 1
            else:
                article.metadata["canonical_url"] = c_url
                article.metadata["title_hash"] = title_hash(article.title)
                article.metadata["corroborating_sources"] = []
                clusters.append((article, tokens))
                seen_urls.add(c_url)

        result = [leader for leader, _ in clusters]
        logger.info(
            "Deduplication reduced %d -> %d unique stories (duplicates=%d, already_sent=%d)",
            len(articles),
            len(result),
            dropped_dups,
            dropped_history,
        )
        return result

    def _is_same_story(
        self,
        a: RawArticle,
        tokens_a: Set[str],
        b: RawArticle,
        tokens_b: Set[str],
    ) -> bool:
        sim = jaccard_similarity(tokens_a, tokens_b)
        if sim >= self.similarity_threshold:
            return True

        # Overlap coefficient catches short headline vs detailed headline for the same event
        min_len = min(len(tokens_a), len(tokens_b))
        if min_len >= 4:
            overlap = len(tokens_a & tokens_b) / min_len
            if overlap >= 0.72:
                return True

        return False
