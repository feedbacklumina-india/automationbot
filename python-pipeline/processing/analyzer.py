"""Stage 3: Local rule-based & lexicon NLP analyser for Indian financial news."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Tuple

from scrapers.base import RawArticle

# Major NSE/BSE companies & institutions -> (Canonical Name, Sector, IsIndexBellwether)
ENTITY_CATALOG: Dict[str, Tuple[str, str, bool]] = {
    "reliance industries": ("Reliance Industries", "Energy", True),
    "reliance": ("Reliance Industries", "Energy", True),
    "ril": ("Reliance Industries", "Energy", True),
    "jio": ("Reliance Industries", "Telecom", True),
    "tcs": ("TCS", "IT & Technology", True),
    "tata consultancy": ("TCS", "IT & Technology", True),
    "infosys": ("Infosys", "IT & Technology", True),
    "infy": ("Infosys", "IT & Technology", True),
    "hdfc bank": ("HDFC Bank", "Banking", True),
    "icici bank": ("ICICI Bank", "Banking", True),
    "state bank of india": ("SBI", "Banking", True),
    "sbi": ("SBI", "Banking", True),
    "axis bank": ("Axis Bank", "Banking", True),
    "kotak mahindra": ("Kotak Mahindra Bank", "Banking", True),
    "indusind bank": ("IndusInd Bank", "Banking", True),
    "bajaj finance": ("Bajaj Finance", "Financial Services", True),
    "bajaj finserv": ("Bajaj Finserv", "Financial Services", True),
    "jio financial": ("Jio Financial Services", "Financial Services", True),
    "larsen & toubro": ("Larsen & Toubro", "Infrastructure", True),
    "l&t": ("Larsen & Toubro", "Infrastructure", True),
    "bharti airtel": ("Bharti Airtel", "Telecom", True),
    "airtel": ("Bharti Airtel", "Telecom", True),
    "vodafone idea": ("Vodafone Idea", "Telecom", False),
    "itc": ("ITC", "FMCG", True),
    "hindustan unilever": ("Hindustan Unilever", "FMCG", True),
    "hul": ("Hindustan Unilever", "FMCG", True),
    "nestle india": ("Nestle India", "FMCG", True),
    "tata motors": ("Tata Motors", "Automobile", True),
    "maruti suzuki": ("Maruti Suzuki", "Automobile", True),
    "mahindra & mahindra": ("Mahindra & Mahindra", "Automobile", True),
    "m&m": ("Mahindra & Mahindra", "Automobile", True),
    "bajaj auto": ("Bajaj Auto", "Automobile", True),
    "eicher motors": ("Eicher Motors", "Automobile", True),
    "hero motocorp": ("Hero MotoCorp", "Automobile", True),
    "sun pharma": ("Sun Pharma", "Pharma & Healthcare", True),
    "dr reddy": ("Dr. Reddy's Labs", "Pharma & Healthcare", True),
    "cipla": ("Cipla", "Pharma & Healthcare", True),
    "lupin": ("Lupin", "Pharma & Healthcare", False),
    "aurobindo pharma": ("Aurobindo Pharma", "Pharma & Healthcare", False),
    "apollo hospitals": ("Apollo Hospitals", "Pharma & Healthcare", True),
    "tata steel": ("Tata Steel", "Metals & Mining", True),
    "jsw steel": ("JSW Steel", "Metals & Mining", True),
    "hindalco": ("Hindalco", "Metals & Mining", True),
    "vedanta": ("Vedanta", "Metals & Mining", False),
    "coal india": ("Coal India", "Metals & Mining", True),
    "ntpc": ("NTPC", "Energy & Power", True),
    "power grid": ("Power Grid", "Energy & Power", True),
    "ongc": ("ONGC", "Energy", True),
    "oil & natural gas corporation": ("ONGC", "Energy", True),
    "oil and natural gas corporation": ("ONGC", "Energy", True),
    "indian oil": ("Indian Oil Corp", "Energy", False),
    "bpcl": ("BPCL", "Energy", False),
    "hpcl": ("HPCL", "Energy", False),
    "gail": ("GAIL", "Energy", False),
    "tata power": ("Tata Power", "Energy & Power", False),
    "adani enterprises": ("Adani Enterprises", "Conglomerate", True),
    "adani ports": ("Adani Ports", "Infrastructure", True),
    "adani green": ("Adani Green Energy", "Energy & Power", False),
    "adani power": ("Adani Power", "Energy & Power", False),
    "wipro": ("Wipro", "IT & Technology", True),
    "hcltech": ("HCLTech", "IT & Technology", True),
    "hcl tech": ("HCLTech", "IT & Technology", True),
    "tech mahindra": ("Tech Mahindra", "IT & Technology", True),
    "ltimindtree": ("LTIMindtree", "IT & Technology", False),
    "asian paints": ("Asian Paints", "Consumer & Paints", True),
    "titan": ("Titan Company", "Consumer & Retail", True),
    "trent": ("Trent", "Consumer & Retail", True),
    "ultratech cement": ("UltraTech Cement", "Cement & Infra", True),
    "ambuja cements": ("Ambuja Cements", "Cement & Infra", False),
    "grasim": ("Grasim Industries", "Diversified", True),
    "hindustan aeronautics": ("HAL", "Defence & Aerospace", True),
    "bharat electronics": ("BEL", "Defence & Aerospace", True),
    "mazagon dock": ("Mazagon Dock", "Defence & Aerospace", False),
    "bhel": ("BHEL", "Capital Goods", False),
    "suzlon": ("Suzlon Energy", "Energy & Power", False),
    "zomato": ("Eternal (Zomato)", "New-Age Tech", True),
    "eternal": ("Eternal (Zomato)", "New-Age Tech", True),
    "swiggy": ("Swiggy", "New-Age Tech", False),
    "paytm": ("Paytm (One97)", "Fintech", False),
    "interglobe aviation": ("IndiGo", "Aviation", False),
    "indigo": ("IndiGo", "Aviation", False),
    "dlf": ("DLF", "Real Estate", False),
    "macrotech": ("Lodha (Macrotech)", "Real Estate", False),
    "godrej properties": ("Godrej Properties", "Real Estate", False),
    "irctc": ("IRCTC", "Railways & Travel", False),
    "rvnl": ("RVNL", "Infrastructure", False),
    "rbi": ("RBI / Monetary Policy", "Macro & Banking", True),
    "reserve bank of india": ("RBI / Monetary Policy", "Macro & Banking", True),
    "sebi": ("SEBI / Market Regulation", "Capital Markets", True),
    "finance ministry": ("Government Policy", "Macro Economy", True),
    "fii": ("FII / Market Flows", "Capital Markets", True),
    "fpi": ("FPI / Market Flows", "Capital Markets", True),
    "nifty": ("Indian Equities (Nifty/Sensex)", "Broad Market", True),
    "sensex": ("Indian Equities (Nifty/Sensex)", "Broad Market", True),
    "federal reserve": ("US Fed / Global Rates", "Geopolitics", True),
    "us fed": ("US Fed / Global Rates", "Geopolitics", True),
    "opec": ("Crude Oil & OPEC", "Geopolitics", True),
    "brent crude": ("Crude Oil & OPEC", "Geopolitics", True),
    "crude oil": ("Crude Oil & OPEC", "Geopolitics", True),
    "trump": ("Global Trade & Tariffs", "Geopolitics", True),
    "tariff": ("Global Trade & Tariffs", "Geopolitics", True),
    "middle east": ("Global Geopolitics", "Geopolitics", True),
    "russia": ("Global Geopolitics", "Geopolitics", True),
    "china": ("Global Geopolitics", "Geopolitics", True),
    "ukraine": ("Global Geopolitics", "Geopolitics", True),
}

SECTOR_KEYWORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("Banking", ("bank", "npa", "credit growth", "deposit", "lender", "nbfc", "rbi", "repo rate", "liquidity")),
    ("IT & Technology", ("software", "it services", "ai ", "cloud", "outsourcing", "tech ", "semiconductor")),
    ("Energy & Power", ("oil", "gas", "refinery", "solar", "renewable", "power", "electricity", "green hydrogen", "mw", "gw")),
    ("Pharma & Healthcare", ("pharma", "usfda", "drug", "hospital", "fda", "clinical", "medicine", "vaccine")),
    ("Automobile", ("auto", "ev ", "electric vehicle", "car", "two-wheeler", "suv", "sales volume", "tractor")),
    ("Infrastructure", ("highway", "road", "rail", "metro", "port", "airport", "epc", "construction", "cement")),
    ("Defence & Aerospace", ("defence", "defense", "aircraft", "missile", "naval", "radar", "drdo", "hal")),
    ("Metals & Mining", ("steel", "aluminium", "copper", "zinc", "iron ore", "mining", "coal")),
    ("Telecom", ("5g", "spectrum", "arpu", "telecom", "subscriber")),
    ("FMCG", ("fmcg", "consumer", "rural demand", "volume growth", "packaged food")),
    ("Capital Markets", ("sebi", "ipo", "fii", "fpi", "dii", "mutual fund", "nse", "bse", "listing")),
    ("Geopolitics", ("geopolit", "tariff", "sanction", "opec", "brent", "crude oil", "middle east", "red sea", "us fed", "federal reserve", "trade war", "ukraine", "russia", "china")),
    ("Macro Economy", ("gdp", "inflation", "cpi", "wpi", "fiscal deficit", "gst", "rupee", "export", "import")),
]

CATEGORY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("Geopolitics & Global", ("geopolit", "tariff", "sanction", "opec", "brent", "crude oil", "middle east", "red sea", "us fed", "federal reserve", "trade war", "ukraine", "russia", "china")),
    ("Earnings & Results", ("q1", "q2", "q3", "q4", "quarter", "net profit", "pat ", "ebitda", "revenue", "results", "margin")),
    ("Regulatory & Policy", ("rbi", "sebi", "repo rate", "policy", "penalty", "show cause", "usfda", "approval", "guideline", "tax", "gst", "tariff")),
    ("M&A & Investment", ("acquire", "acquisition", "merger", "demerger", "stake", "buyout", "joint venture", "invest", "capex", "expansion")),
    ("Order Win & Contract", ("order", "contract", "bagged", "wins", "awarded", "mou", "loa", "letter of award", "project")),
    ("Dividend & Capital Action", ("dividend", "buyback", "bonus", "stock split", "qip", "fund raise", "fundraise", "rights issue", "preferential")),
    ("FII/DII & Market Flows", ("fii", "fpi", "dii", "block deal", "bulk deal", "inflow", "outflow")),
    ("IPO & Listing", ("ipo", "listing", "grey market", "gmp", "subscription", "drhp", "rhp")),
    ("Macro Economy", ("gdp", "inflation", "cpi", "pmi", "rupee", "forex", "trade deficit", "fiscal")),
]

POSITIVE_WORDS = {
    "surge", "surges", "surged", "jump", "jumps", "jumped", "rise", "rises", "rose",
    "gain", "gains", "gained", "beat", "beats", "record", "wins", "win", "won",
    "bagged", "bags", "awarded", "approval", "approved", "nod", "clearance",
    "expansion", "invests", "investment", "growth", "grows", "profit rises",
    "upgrade", "upgraded", "outperform", "dividend", "buyback", "bonus", "inflow",
    "inflows", "rate cut", "boost", "boosts", "partnership", "alliance", "strong",
    "robust", "healthy", "all-time high", "milestone", "order book", "raises",
}

NEGATIVE_WORDS = {
    "fall", "falls", "fell", "drop", "drops", "dropped", "slump", "slumps", "slumped",
    "decline", "declines", "declined", "miss", "misses", "missed", "loss", "losses",
    "penalty", "fine", "fined", "fines", "probe", "investigation", "raid", "sebi order",
    "downgrade", "downgraded", "default", "defaults", "recall", "warning letter",
    "observation", "form 483", "outflow", "outflows", "sells", "cuts stake",
    "resigns", "resignation", "fraud", "scam", "weak", "slowdown", "contraction",
    "tariff", "ban", "banned", "reject", "rejected", "shutdown", "plunge",
}

_POS_REGEX = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(POSITIVE_WORDS, key=len, reverse=True)) + r")\b")
_NEG_REGEX = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(NEGATIVE_WORDS, key=len, reverse=True)) + r")\b")

HIGH_IMPACT_KEYWORDS = (
    "repo rate", "rbi", "sebi", "gdp", "inflation", "acquisition", "merger",
    "demerger", "q1", "q2", "q3", "q4", "net profit", "usfda", "fii", "fpi",
    "block deal", "ipo", "buyback", "bonus", "capex", "order", "contract",
    "lakh crore", "billion", "policy", "tariff", "crude oil", "brent",
    "opec", "us fed", "federal reserve", "sanction", "middle east",
)


@dataclass
class AnalyzedArticle:
    """Fully analysed story ready for ranking, storage, and WhatsApp reporting."""

    article: RawArticle
    company: str
    sector: str
    category: str
    sentiment: str
    importance: int
    potential_impact: str
    time_horizon: str
    is_factual: bool
    explanation: str
    importance_score: float = 0.0
    extracted_figures: List[str] = field(default_factory=list)


class NewsAnalyzer:
    """Classifies, scores sentiment/importance, and writes grounded explanations."""

    def analyze_many(self, articles: List[RawArticle]) -> List[AnalyzedArticle]:
        return [self.analyze(a) for a in articles]

    def analyze(self, article: RawArticle) -> AnalyzedArticle:
        text = f"{article.title}. {article.summary}".strip()
        text_lower = text.lower()

        company, inferred_sector, is_bellwether = self._detect_entity(article, text_lower)
        sector = inferred_sector or self._detect_sector(text_lower)
        category = self._detect_category(text_lower, article.raw_category)
        sentiment = self._detect_sentiment(text_lower)
        is_factual = not bool(article.metadata.get("is_speculative", False))
        figures = self._extract_figures(text)

        importance = self._compute_importance(
            article=article,
            text_lower=text_lower,
            category=category,
            is_bellwether=is_bellwether,
            is_factual=is_factual,
            figures=figures,
        )

        if importance >= 8:
            impact = "High"
        elif importance >= 5:
            impact = "Medium"
        else:
            impact = "Low"

        long_term_categories = {"M&A & Investment", "Regulatory & Policy", "Macro Economy"}
        long_term_kws = ("capex", "expansion", "plant", "multi-year", "long-term", "5-year", "10-year", "policy")
        if category in long_term_categories or any(k in text_lower for k in long_term_kws):
            horizon = "Long-term"
        else:
            horizon = "Short-term"

        explanation = self._build_explanation(
            article=article,
            company=company,
            sector=sector,
            category=category,
            sentiment=sentiment,
            horizon=horizon,
            figures=figures,
        )

        return AnalyzedArticle(
            article=article,
            company=company,
            sector=sector,
            category=category,
            sentiment=sentiment,
            importance=importance,
            potential_impact=impact,
            time_horizon=horizon,
            is_factual=is_factual,
            explanation=explanation,
            extracted_figures=figures,
        )

    @staticmethod
    def _detect_entity(article: RawArticle, text_lower: str) -> Tuple[str, str, bool]:
        # Official NSE/BSE filings explicitly name the reporting company in company_hint
        if article.is_official_filing and article.company_hint:
            hint_lower = article.company_hint.lower()
            for key in sorted(ENTITY_CATALOG.keys(), key=len, reverse=True):
                if re.search(rf"\b{re.escape(key)}\b", hint_lower):
                    name, sector, bellwether = ENTITY_CATALOG[key]
                    return name, sector, bellwether
            cleaned = re.sub(r"\s+(Limited|Ltd\.?)$", "", article.company_hint, flags=re.I).strip()
            if cleaned:
                return cleaned.title(), "", False

        # Longest keyword match first in title, then full text
        title_lower = article.title.lower()
        for search_space in (title_lower, text_lower):
            for key in sorted(ENTITY_CATALOG.keys(), key=len, reverse=True):
                if re.search(rf"\b{re.escape(key)}\b", search_space):
                    name, sector, bellwether = ENTITY_CATALOG[key]
                    return name, sector, bellwether

        if article.company_hint:
            cleaned = re.sub(r"\s+(Limited|Ltd\.?)$", "", article.company_hint, flags=re.I).strip()
            if cleaned:
                return cleaned.title(), "", False

        # Regex fallback for "<Company> Ltd/Limited"
        m = re.search(r"\b([A-Z][A-Za-z0-9&.\-]{2,}(?:\s+[A-Z][A-Za-z0-9&.\-]{1,}){0,3})\s+(?:Limited|Ltd\.?)\b", article.title)
        if m:
            return m.group(1).strip(), "", False

        return "Indian Market", "", False

    @staticmethod
    def _detect_sector(text_lower: str) -> str:
        for sector, kws in SECTOR_KEYWORDS:
            for k in kws:
                if re.search(rf"\b{re.escape(k.strip())}\b", text_lower):
                    return sector
        return "Broad Market"

    @staticmethod
    def _detect_category(text_lower: str, raw_category: str) -> str:
        for category, kws in CATEGORY_RULES:
            for k in kws:
                if re.search(rf"\b{re.escape(k.strip())}\b", text_lower):
                    return category
        if raw_category:
            return raw_category
        return "Corporate Announcement"

    @staticmethod
    def _detect_sentiment(text_lower: str) -> str:
        pos = len(_POS_REGEX.findall(text_lower))
        neg = len(_NEG_REGEX.findall(text_lower))

        # Negation adjustments
        if "not " in text_lower or "no " in text_lower:
            if "no impact" in text_lower or "not approved" in text_lower:
                neg += 1

        if pos > neg:
            return "Positive"
        if neg > pos:
            return "Negative"
        return "Neutral"

    @staticmethod
    def _extract_figures(text: str) -> List[str]:
        patterns = [
            r"(?:₹|Rs\.?|INR)\s?[\d,]+(?:\.\d+)?\s?(?:lakh\s+crore|crore|lakh|cr|million|billion)?",
            r"\$\s?[\d,]+(?:\.\d+)?\s?(?:million|billion|mn|bn)?",
            r"[\d]+(?:\.\d+)?\s?(?:%|percent|bps)",
        ]
        found: List[str] = []
        for pat in patterns:
            for match in re.findall(pat, text, flags=re.IGNORECASE):
                cleaned = re.sub(r"\s+", " ", match).strip()
                if cleaned and cleaned not in found:
                    found.append(cleaned)
                if len(found) >= 3:
                    return found
        return found

    @staticmethod
    def _compute_importance(
        article: RawArticle,
        text_lower: str,
        category: str,
        is_bellwether: bool,
        is_factual: bool,
        figures: List[str],
    ) -> int:
        score = 4.5
        if article.is_official_filing:
            score += 1.4
        if is_bellwether:
            score += 1.3
        if is_factual:
            score += 0.8
        else:
            score -= 1.5
        if any(k in text_lower for k in HIGH_IMPACT_KEYWORDS):
            score += 1.1
        if figures:
            score += 0.7
        if any("lakh crore" in f.lower() or "billion" in f.lower() for f in figures):
            score += 0.8
        if len(article.metadata.get("corroborating_sources", [])) >= 1:
            score += 0.7
        score += (article.source_credibility - 0.75) * 2.0

        return max(1, min(10, int(round(score))))

    @staticmethod
    def _build_explanation(
        article: RawArticle,
        company: str,
        sector: str,
        category: str,
        sentiment: str,
        horizon: str,
        figures: List[str],
    ) -> str:
        fig_note = f" ({', '.join(figures[:2])})" if figures else ""

        # Use a clean, concise sentence from article summary if informative and distinct from title
        summary = (article.summary or "").strip()
        if summary and len(summary) > 35 and summary.lower()[:30] != article.title.lower()[:30]:
            first_sentence = re.split(r"(?<=[.!?])\s+", summary)[0].strip()
            if 30 <= len(first_sentence) <= 145:
                return first_sentence.rstrip(".") + "."

        text_lower = f"{article.title} {summary}".lower()
        if category == "Geopolitics & Global" or sector == "Geopolitics":
            if any(k in text_lower for k in ("crude", "brent", "opec", "oil")):
                return f"Oil price shifts directly move India's import bill, OMCs, paints & aviation.{fig_note}"
            if any(k in text_lower for k in ("fed", "rate", "yield", "dollar")):
                return f"Global rate cues steer FII flows, rupee stability & Indian IT stocks.{fig_note}"
            if any(k in text_lower for k in ("tariff", "trade", "china", "trump")):
                return f"Global trade & tariff shifts impact Indian IT, pharma & export margins.{fig_note}"
            return f"Global geopolitical shifts can drive FII risk appetite, oil & rupee volatility.{fig_note}"

        templates = {
            "Earnings & Results": f"Shapes earnings visibility & near-term valuation for {company}.{fig_note}",
            "Regulatory & Policy": f"Direct compliance, cost or liquidity impact on {sector}.{fig_note}",
            "M&A & Investment": f"Signals strategic expansion & capital allocation for {company}.{fig_note}",
            "Order Win & Contract": f"Strengthens revenue visibility & order book in {sector}.{fig_note}",
            "Dividend & Capital Action": f"Directly impacts shareholder payout or equity structure at {company}.{fig_note}",
            "FII/DII & Market Flows": f"Drives institutional liquidity & benchmark index momentum.{fig_note}",
            "Macro Economy": f"Guides RBI policy stance, rupee trend & broader equity sentiment.{fig_note}",
        }
        return templates.get(
            category,
            f"Material {sentiment.lower()} trigger for {company} in {sector}{fig_note}.",
        )
