"""Stage 5b: Generate 'The Weekly Express' Sunday newspaper-style multi-column PDF."""

from __future__ import annotations

import io
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urljoin
from xml.sax.saxutils import escape

import requests
from dateutil import parser as date_parser
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    HRFlowable,
    Image as RLImage,
    NextPageTemplate,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from scrapers.base import make_soup

logger = logging.getLogger(__name__)

# Classic broadsheet newspaper palette
INK = colors.HexColor("#1A1A1A")
MUTED = colors.HexColor("#555555")
PAPER_BG = colors.HexColor("#FAF7F0")
ACCENT_RED = colors.HexColor("#9B1B1B")
ACCENT_BLUE = colors.HexColor("#1B3B6F")
RULE_GRAY = colors.HexColor("#CCCCCC")


class WeeklyExpressPDFGenerator:
    """Renders a real broadsheet-style Sunday newspaper PDF: 'THE WEEKLY EXPRESS'."""

    SECTIONS = [
        ("MARKETS & EQUITIES", "Markets, Indices, FII/DII Flows & Movers"),
        ("CORPORATE & EARNINGS", "NSE/BSE Filings, Results, M&A & Order Wins"),
        ("BANKING, RBI & POLICY", "Monetary Policy, SEBI, Regulation & Macro"),
        ("GEOPOLITICS & GLOBAL MACRO", "Crude Oil, US Fed, Tariffs & Global Cues"),
    ]

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )

    def generate(
        self,
        stories: List[dict],
        output_path: Path,
        edition_dt: datetime | None = None,
        fetch_images: bool = True,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ist = timezone(timedelta(hours=5, minutes=30))
        now_ist = (edition_dt or datetime.now(timezone.utc)).astimezone(ist)
        date_str = now_ist.strftime("%A, %d %B %Y").lstrip("0")

        page_w, page_h = A4
        margin = 14 * mm
        col_gap = 6 * mm
        usable_w = page_w - 2 * margin
        col_w = (usable_w - col_gap) / 2.0

        # Front page: top banner frame (masthead + pulse strip + lead story) + 2 columns below
        top_h = 104 * mm
        bottom_h = page_h - 2 * margin - top_h - 8 * mm

        front_frames = [
            Frame(margin, page_h - margin - top_h, usable_w, top_h, id="front_top", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
            Frame(margin, margin + 6 * mm, col_w, bottom_h, id="front_col1", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=2),
            Frame(margin + col_w + col_gap, margin + 6 * mm, col_w, bottom_h, id="front_col2", topPadding=0, bottomPadding=0, leftPadding=2, rightPadding=0),
        ]

        # Inner pages: full-height 2-column broadsheet layout
        inner_h = page_h - 2 * margin - 10 * mm
        inner_frames = [
            Frame(margin, margin + 6 * mm, col_w, inner_h, id="inner_col1", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=2),
            Frame(margin + col_w + col_gap, margin + 6 * mm, col_w, inner_h, id="inner_col2", topPadding=0, bottomPadding=0, leftPadding=2, rightPadding=0),
        ]

        def draw_page_chrome(canvas, doc):
            canvas.saveState()
            canvas.setFillColor(PAPER_BG)
            canvas.rect(0, 0, page_w, page_h, stroke=0, fill=1)

            center_x = margin + col_w + (col_gap / 2.0)
            canvas.setStrokeColor(RULE_GRAY)
            canvas.setLineWidth(0.5)
            if doc.page == 1:
                canvas.line(center_x, margin + 8 * mm, center_x, page_h - margin - top_h - 4 * mm)
            else:
                canvas.line(center_x, margin + 8 * mm, center_x, page_h - margin - 4 * mm)
                canvas.setFont("Times-Bold", 8.5)
                canvas.setFillColor(MUTED)
                canvas.drawString(margin, page_h - margin + 2 * mm, "THE WEEKLY EXPRESS  •  SUNDAY EDITION")
                canvas.drawRightString(page_w - margin, page_h - margin + 2 * mm, date_str.upper())
                canvas.line(margin, page_h - margin, page_w - margin, page_h - margin)

            canvas.setStrokeColor(INK)
            canvas.setLineWidth(0.6)
            canvas.line(margin, margin + 4 * mm, page_w - margin, margin + 4 * mm)
            canvas.setFont("Times-Roman", 8)
            canvas.setFillColor(MUTED)
            canvas.drawString(margin, margin + 0.5 * mm, "StockPulse News Bot  •  Informational purposes only, not investment advice.")
            canvas.drawRightString(page_w - margin, margin + 0.5 * mm, f"Page {doc.page}")
            canvas.restoreState()

        doc = BaseDocTemplate(
            str(output_path),
            pagesize=A4,
            title=f"The Weekly Express - {date_str}",
            author="StockPulse News Bot",
        )
        doc.addPageTemplates([
            PageTemplate(id="FrontPage", frames=front_frames, onPage=draw_page_chrome),
            PageTemplate(id="InnerPage", frames=inner_frames, onPage=draw_page_chrome),
        ])

        styles = self._build_styles()
        flowables = []

        # --- Masthead ---
        flowables.append(Paragraph("THE WEEKLY EXPRESS", styles["Masthead"]))
        flowables.append(
            Paragraph(
                f"SUNDAY EDITION  •  INDIAN MARKETS, ECONOMY & GEOPOLITICS  •  {escape(date_str.upper())}",
                styles["SubMasthead"],
            )
        )
        flowables.append(HRFlowable(width="100%", thickness=2.0, color=INK, spaceBefore=2, spaceAfter=1.5))
        flowables.append(HRFlowable(width="100%", thickness=0.6, color=INK, spaceBefore=0, spaceAfter=4))

        # --- Market Pulse Strip ---
        pos_c = sum(1 for s in stories if s.get("sentiment") == "Positive")
        neg_c = sum(1 for s in stories if s.get("sentiment") == "Negative")
        neu_c = sum(1 for s in stories if s.get("sentiment") == "Neutral")
        top_sec = Counter(s.get("sector", "Broad Market") for s in stories).most_common(1)[0][0] if stories else "Broad Market"
        pulse_data = [[
            Paragraph(f"<b>WEEK IN NUMBERS:</b>  {len(stories)} Top Stories", styles["PulseText"]),
            Paragraph(f"<b>POSITIVE:</b> {pos_c}   |   <b>NEGATIVE:</b> {neg_c}   |   <b>NEUTRAL:</b> {neu_c}", styles["PulseText"]),
            Paragraph(f"<b>TOP FOCUS:</b> {escape(top_sec)}", styles["PulseText"]),
        ]]
        pulse_table = Table(pulse_data, colWidths=[usable_w * 0.30, usable_w * 0.42, usable_w * 0.28])
        pulse_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EFECE4")),
                ("BOX", (0, 0), (-1, -1), 0.6, INK),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ])
        )
        flowables.append(pulse_table)
        flowables.append(Spacer(1, 5))

        # --- Pre-fetch article images for non-PDF news stories ---
        image_cache: Dict[str, Optional[bytes]] = {}
        if fetch_images:
            session = requests.Session()
            session.headers.update({"User-Agent": self.USER_AGENT})
            fetched_count = 0
            for s in stories:
                if fetched_count >= 10:
                    break
                url = str(s.get("canonical_url", ""))
                if not url or url.lower().endswith(".pdf") or "news.google.com" in url:
                    continue
                img_bytes = self._fetch_og_image_bytes(session, url)
                if img_bytes:
                    image_cache[url] = img_bytes
                    fetched_count += 1

        # --- Lead Story (Page 1 Top Banner) ---
        if stories:
            lead = stories[0]
            lead_url = str(lead.get("canonical_url", ""))
            lead_src = escape(str(lead.get("source", "Market Wire")))
            lead_dt = escape(self._format_ist_dt(lead.get("published_at")))
            lead_meta = (
                f"<b>{escape(str(lead.get('company', 'Indian Market')).upper())}</b>  •  "
                f"{escape(str(lead.get('sector', 'Broad Market')))}  •  "
                f"From: <b>{lead_src}</b> ({lead_dt})  •  "
                f"{escape(str(lead.get('sentiment', 'Neutral')))} ({lead.get('importance', 8)}/10)"
            )
            lead_text_col = [
                Paragraph("LEAD STORY OF THE WEEK", styles["KickerRed"]),
                Paragraph(escape(lead.get("title", "")), styles["LeadHeadline"]),
                Paragraph(lead_meta, styles["Byline"]),
                Paragraph(escape(lead.get("explanation", "")), styles["LeadBody"]),
            ]
            if lead_url:
                lead_text_col.append(
                    Paragraph(f'<a href="{escape(lead_url)}" color="#1B3B6F"><u>Read Full Article &amp; Details →</u></a>', styles["ReadLink"])
                )

            lead_img_bytes = image_cache.get(lead_url)
            if lead_img_bytes:
                rl_img = self._make_rl_image(lead_img_bytes, max_w=58 * mm, max_h=42 * mm)
                if rl_img:
                    lead_tbl = Table([[lead_text_col, rl_img]], colWidths=[usable_w - 62 * mm, 62 * mm])
                    lead_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
                    flowables.append(lead_tbl)
                else:
                    flowables.extend(lead_text_col)
            else:
                flowables.extend(lead_text_col)

        flowables.append(NextPageTemplate("InnerPage"))
        flowables.append(FrameBreak())

        # --- Section-Wise Broadsheet Columns ---
        remaining = stories[1:] if len(stories) > 1 else []
        bucketed = self._bucket_by_section(remaining)

        for sec_title, sec_subtitle in self.SECTIONS:
            items = bucketed.get(sec_title, [])
            if not items:
                continue

            flowables.append(HRFlowable(width="100%", thickness=1.2, color=ACCENT_BLUE, spaceBefore=4, spaceAfter=2))
            flowables.append(Paragraph(sec_title, styles["SectionHeader"]))
            flowables.append(Paragraph(sec_subtitle, styles["SectionSub"]))
            flowables.append(HRFlowable(width="100%", thickness=0.5, color=RULE_GRAY, spaceBefore=1, spaceAfter=5))

            for item in items:
                flowables.extend(self._render_article_block(item, styles, image_cache, col_w - 4))

        doc.build(flowables)
        return output_path

    @staticmethod
    def _format_ist_dt(raw_dt: str | None) -> str:
        if not raw_dt:
            return "Recent"
        try:
            dt = date_parser.parse(str(raw_dt))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ist = timezone(timedelta(hours=5, minutes=30))
            return dt.astimezone(ist).strftime("%d %b %Y, %I:%M %p IST").lstrip("0")
        except Exception:
            return "Recent"

    @staticmethod
    def _fetch_og_image_bytes(session: requests.Session, article_url: str) -> Optional[bytes]:
        try:
            resp = session.get(article_url, timeout=4)
            if resp.status_code != 200 or "text/html" not in resp.headers.get("Content-Type", ""):
                return None
            soup = make_soup(resp.text[:80000])
            img_url = None
            for attrs in ({"property": "og:image"}, {"name": "twitter:image"}, {"property": "twitter:image"}):
                tag = soup.find("meta", attrs=attrs)
                if tag and tag.get("content"):
                    img_url = urljoin(article_url, tag["content"].strip())
                    break
            if not img_url or not img_url.startswith("http"):
                return None
            img_resp = session.get(img_url, timeout=4)
            if img_resp.status_code != 200 or len(img_resp.content) > 4_000_000:
                return None
            # Normalize to clean RGB JPEG in memory so ReportLab renders any format (WebP/PNG/JPG)
            pil_img = PILImage.open(io.BytesIO(img_resp.content)).convert("RGB")
            out = io.BytesIO()
            pil_img.save(out, format="JPEG", quality=80)
            return out.getvalue()
        except Exception:
            return None

    @staticmethod
    def _make_rl_image(img_bytes: bytes, max_w: float, max_h: float) -> Optional[RLImage]:
        try:
            pil_img = PILImage.open(io.BytesIO(img_bytes))
            w, h = pil_img.size
            if w <= 0 or h <= 0:
                return None
            scale = min(max_w / w, max_h / h)
            return RLImage(io.BytesIO(img_bytes), width=w * scale, height=h * scale)
        except Exception:
            return None

    def _bucket_by_section(self, stories: List[dict]) -> Dict[str, List[dict]]:
        buckets: Dict[str, List[dict]] = {name: [] for name, _ in self.SECTIONS}
        for s in stories:
            sec = (s.get("sector") or "").lower()
            cat = (s.get("category") or "").lower()
            if "geopolit" in sec or "geopolit" in cat:
                buckets["GEOPOLITICS & GLOBAL MACRO"].append(s)
            elif "bank" in sec or "macro" in sec or "policy" in cat or "regulatory" in cat:
                buckets["BANKING, RBI & POLICY"].append(s)
            elif "earnings" in cat or "m&a" in cat or "order" in cat or "corporate" in cat or "dividend" in cat:
                buckets["CORPORATE & EARNINGS"].append(s)
            else:
                buckets["MARKETS & EQUITIES"].append(s)
        return buckets

    @staticmethod
    def _sentiment_hex(sentiment: str) -> str:
        if sentiment == "Positive":
            return "#166534"
        if sentiment == "Negative":
            return "#991B1B"
        return "#92400E"

    def _render_article_block(
        self,
        item: dict,
        styles: dict,
        image_cache: Dict[str, Optional[bytes]],
        max_img_w: float,
    ) -> list:
        company = escape(str(item.get("company", "Indian Market")).upper())
        sector = escape(str(item.get("sector", "Broad Market")))
        source = escape(str(item.get("source", "Market Wire")))
        pub_dt = escape(self._format_ist_dt(item.get("published_at")))
        sentiment = str(item.get("sentiment", "Neutral"))
        imp = item.get("importance", 7)
        title = escape(str(item.get("title", "")))
        expl = escape(str(item.get("explanation", "")))
        url = str(item.get("canonical_url", ""))
        s_color = self._sentiment_hex(sentiment)

        block: list = [
            Paragraph(
                f'<b>{company}</b> <font color="#666666">| {sector}</font>  '
                f'<font color="{s_color}"><b>[{escape(sentiment)} {imp}/10]</b></font>',
                styles["ArticleKicker"],
            ),
            Paragraph(f"From: <b>{source}</b>  •  {pub_dt}", styles["ArticleSourceDate"]),
        ]

        img_bytes = image_cache.get(url)
        if img_bytes:
            rl_img = self._make_rl_image(img_bytes, max_w=max_img_w, max_h=34 * mm)
            if rl_img:
                block.append(rl_img)
                block.append(Spacer(1, 2))

        block.extend([
            Paragraph(title, styles["ArticleHeadline"]),
            Paragraph(expl, styles["ArticleBody"]),
        ])
        if url:
            block.append(
                Paragraph(f'<a href="{escape(url)}" color="#1B3B6F"><u>Read Full Details →</u></a>', styles["ReadLink"])
            )
        block.append(HRFlowable(width="100%", thickness=0.4, color=RULE_GRAY, spaceBefore=3, spaceAfter=5))
        return block

    @staticmethod
    def _build_styles() -> dict:
        base = getSampleStyleSheet()
        return {
            "Masthead": ParagraphStyle(
                "Masthead", parent=base["Title"], fontName="Times-Bold", fontSize=26, leading=28,
                alignment=TA_CENTER, textColor=INK, spaceAfter=2,
            ),
            "SubMasthead": ParagraphStyle(
                "SubMasthead", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=10,
                alignment=TA_CENTER, textColor=MUTED, spaceAfter=2,
            ),
            "PulseText": ParagraphStyle(
                "PulseText", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, leading=10,
                alignment=TA_LEFT, textColor=INK,
            ),
            "KickerRed": ParagraphStyle(
                "KickerRed", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10,
                textColor=ACCENT_RED, spaceAfter=2,
            ),
            "LeadHeadline": ParagraphStyle(
                "LeadHeadline", parent=base["Heading1"], fontName="Times-Bold", fontSize=14, leading=16.5,
                textColor=INK, spaceAfter=2,
            ),
            "Byline": ParagraphStyle(
                "Byline", parent=base["Normal"], fontName="Helvetica", fontSize=7.2, leading=9.5,
                textColor=MUTED, spaceAfter=3,
            ),
            "LeadBody": ParagraphStyle(
                "LeadBody", parent=base["Normal"], fontName="Times-Roman", fontSize=9.2, leading=12,
                alignment=TA_JUSTIFY, textColor=INK, spaceAfter=2,
            ),
            "SectionHeader": ParagraphStyle(
                "SectionHeader", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=10, leading=12,
                textColor=ACCENT_BLUE, spaceAfter=1,
            ),
            "SectionSub": ParagraphStyle(
                "SectionSub", parent=base["Normal"], fontName="Times-Italic", fontSize=8, leading=10,
                textColor=MUTED, spaceAfter=2,
            ),
            "ArticleKicker": ParagraphStyle(
                "ArticleKicker", parent=base["Normal"], fontName="Helvetica", fontSize=7, leading=9,
                textColor=INK, spaceAfter=1,
            ),
            "ArticleSourceDate": ParagraphStyle(
                "ArticleSourceDate", parent=base["Normal"], fontName="Helvetica", fontSize=6.5, leading=8.5,
                textColor=MUTED, spaceAfter=2,
            ),
            "ArticleHeadline": ParagraphStyle(
                "ArticleHeadline", parent=base["Normal"], fontName="Times-Bold", fontSize=9.5, leading=11.5,
                textColor=INK, spaceAfter=2,
            ),
            "ArticleBody": ParagraphStyle(
                "ArticleBody", parent=base["Normal"], fontName="Times-Roman", fontSize=8.5, leading=11,
                alignment=TA_JUSTIFY, textColor=INK, spaceAfter=1,
            ),
            "ReadLink": ParagraphStyle(
                "ReadLink", parent=base["Normal"], fontName="Helvetica", fontSize=7.2, leading=9,
                textColor=ACCENT_BLUE, spaceAfter=1,
            ),
        }
