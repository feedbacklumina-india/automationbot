"""Stage 5b: Generate 'The Weekly Express' Sunday broadsheet PDF (The Hindu style)."""

from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urljoin
from xml.sax.saxutils import escape

import requests
from dateutil import parser as date_parser
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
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

# Classic crisp white broadsheet palette (The Hindu style)
INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#555555")
WHITE = colors.HexColor("#FFFFFF")
ACCENT_RED = colors.HexColor("#B91C1C")
ACCENT_BLUE = colors.HexColor("#1E3A8A")
RULE_DARK = colors.HexColor("#222222")
RULE_LIGHT = colors.HexColor("#D1D5DB")


class WeeklyExpressPDFGenerator:
    """Renders 'THE WEEKLY EXPRESS' in a classic Indian broadsheet newspaper layout."""

    SECTIONS = [
        ("GEOPOLITICS & GLOBAL SHOCKWAVES", "Crude Oil, US Fed, Tariffs & Global Cues"),
        ("DALAL STREET & MARKET MOVERS", "Nifty, Sensex, FII/DII Flows & Movers"),
        ("CORPORATE DEALS & EARNINGS", "NSE/BSE Filings, Results, M&A & Orders"),
        ("RBI, SEBI & POLICY WATCH", "Rates, Regulation & Macro Economy"),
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
        ipo_data: Dict[str, List[dict]] | None = None,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ist = timezone(timedelta(hours=5, minutes=30))
        now_ist = (edition_dt or datetime.now(timezone.utc)).astimezone(ist)
        monday_ist = now_ist - timedelta(days=now_ist.weekday())
        week_range_str = f"{monday_ist.strftime('%d %b').lstrip('0')} - {now_ist.strftime('%d %b %Y').lstrip('0')}"
        date_str = now_ist.strftime("%A, %d %B %Y").lstrip("0")

        page_w, page_h = A4
        margin = 11 * mm
        usable_w = page_w - 2 * margin
        col_gap = 4 * mm

        # Page 1: Full-width Masthead + Top Teaser Strip + Lead Grid, then 3-column inner pages
        front_top_h = page_h - 2 * margin - 8 * mm
        front_frames = [
            Frame(margin, margin + 7 * mm, usable_w, front_top_h, id="front_full", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
        ]

        col2_w = (usable_w - col_gap) / 2.0
        inner_h = page_h - 2 * margin - 11 * mm
        inner_frames = [
            Frame(margin, margin + 7 * mm, col2_w, inner_h, id="c1", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=3),
            Frame(margin + col2_w + col_gap, margin + 7 * mm, col2_w, inner_h, id="c2", topPadding=0, bottomPadding=0, leftPadding=3, rightPadding=0),
        ]

        def draw_page_chrome(canvas, doc):
            canvas.saveState()
            canvas.setFillColor(WHITE)
            canvas.rect(0, 0, page_w, page_h, stroke=0, fill=1)

            if doc.page > 1:
                # 2-column vertical divider
                x1 = margin + col2_w + col_gap / 2.0
                canvas.setStrokeColor(RULE_LIGHT)
                canvas.setLineWidth(0.6)
                canvas.line(x1, margin + 8 * mm, x1, page_h - margin - 5 * mm)

                # Inner page running header
                canvas.setFont("Times-Bold", 8)
                canvas.setFillColor(MUTED)
                canvas.drawString(margin, page_h - margin + 1.5 * mm, f"THE WEEKLY EXPRESS  |  {week_range_str.upper()}")
                canvas.drawRightString(page_w - margin, page_h - margin + 1.5 * mm, date_str.upper())
                canvas.setStrokeColor(RULE_DARK)
                canvas.setLineWidth(0.7)
                canvas.line(margin, page_h - margin, page_w - margin, page_h - margin)

            # Footer
            canvas.setStrokeColor(RULE_DARK)
            canvas.setLineWidth(0.6)
            canvas.line(margin, margin + 4.5 * mm, page_w - margin, margin + 4.5 * mm)
            canvas.setFont("Times-Roman", 7.5)
            canvas.setFillColor(MUTED)
            canvas.drawString(margin, margin + 1 * mm, "BULLS by InvestQ India  |  Monday-Sunday Edition  |  Informational purposes only.")
            canvas.drawRightString(page_w - margin, margin + 1 * mm, f"Page {doc.page}")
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
            PageTemplate(
                id="IpoPage",
                frames=[Frame(margin, margin + 7 * mm, usable_w, inner_h, id="ipo_full", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)],
                onPage=draw_page_chrome,
            ),
        ])

        styles = self._build_styles()
        flowables: list = []

        # --- Pre-fetch article images ---
        image_cache: Dict[str, Optional[bytes]] = {}
        if fetch_images:
            session = requests.Session()
            session.headers.update({"User-Agent": self.USER_AGENT})
            fetched_count = 0
            for s in stories:
                if fetched_count >= 12:
                    break
                url = str(s.get("canonical_url", ""))
                if not url or url.lower().endswith(".pdf") or "news.google.com" in url:
                    continue
                img_bytes = self._fetch_og_image_bytes(session, url)
                if img_bytes:
                    image_cache[url] = img_bytes
                    fetched_count += 1

        # === 1. THE HINDU-STYLE MASTHEAD ===
        masthead_tbl = Table(
            [[
                Paragraph(f"<b>BULLS by InvestQ India</b><br/>Indian Markets<br/>{self._pdf_safe(week_range_str)}", styles["MastLeft"]),
                Paragraph(f"<font size=7.5>{self._pdf_safe(date_str.upper())}</font><br/>THE WEEKLY EXPRESS", styles["Masthead"]),
                Paragraph("<b>SUNDAY EDITION</b><br/>Mon-Sun Digest<br/>Price: Rs. 5 / Free", styles["MastRight"]),
            ]],
            colWidths=[usable_w * 0.22, usable_w * 0.56, usable_w * 0.22],
        )
        masthead_tbl.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        flowables.append(masthead_tbl)
        flowables.append(HRFlowable(width="100%", thickness=2.0, color=INK, spaceBefore=1, spaceAfter=1))
        flowables.append(
            Paragraph(
                f"Vol. I, No. {now_ist.isocalendar()[1]}  |  MUMBAI / NEW DELHI EDITION  |  "
                f"WEEKLY COVERAGE: {self._pdf_safe(week_range_str.upper())}  |  NSE | BSE | GLOBAL MACRO",
                styles["FolioBar"],
            )
        )
        flowables.append(HRFlowable(width="100%", thickness=0.6, color=INK, spaceBefore=1, spaceAfter=4))

        # === 2. TOP 4-BOX TEASER STRIP (like The Hindu front-page ears) ===
        teasers = stories[1:5] if len(stories) > 4 else stories[:4]
        if teasers:
            teaser_cells = []
            for t in teasers:
                t_url = str(t.get("canonical_url", ""))
                t_img = self._make_rl_image(image_cache[t_url], 16 * mm, 13 * mm) if t_url in image_cache else None
                t_title = self._pdf_safe(self._short_text(str(t.get("title", "")), 58))
                t_sec = self._pdf_safe(str(t.get("sector", "Market")))
                t_txt = Paragraph(f"<b>{t_title}</b><br/><font color='#B91C1C' size=6.5>{t_sec}</font>", styles["TeaserText"])
                if t_img:
                    cell = Table([[t_img, t_txt]], colWidths=[17 * mm, (usable_w / len(teasers)) - 19 * mm])
                    cell.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
                    teaser_cells.append(cell)
                else:
                    teaser_cells.append(t_txt)

            teaser_tbl = Table([teaser_cells], colWidths=[usable_w / len(teasers)] * len(teasers))
            teaser_tbl.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEAFTER", (0, 0), (-2, -1), 0.5, RULE_LIGHT),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            flowables.append(teaser_tbl)
            flowables.append(HRFlowable(width="100%", thickness=1.2, color=INK, spaceBefore=2, spaceAfter=5))

        # === 3. FRONT PAGE ASYMMETRIC BROADSHEET GRID ===
        # Left sidebar (22%): "MARKET BRIEF" red box + 3 short items
        # Center Lead Story (53%): Big headline + photo + summary + source/date/link
        # Right Column (25%): Secondary top story
        left_w = usable_w * 0.22
        center_w = usable_w * 0.53
        right_w = usable_w * 0.25

        sidebar_items = stories[5:8] if len(stories) > 7 else stories[1:3]
        sidebar_flow: list = [
            Table(
                [[Paragraph("<b>MARKET BRIEF</b>", styles["RedBoxHeader"])]],
                colWidths=[left_w - 4],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), ACCENT_RED),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]),
            ),
            Spacer(1, 4),
        ]
        for sb in sidebar_items:
            sb_src = self._pdf_safe(str(sb.get("source", "")))
            sb_dt = self._pdf_safe(self._format_ist_dt(sb.get("published_at")))
            sb_url = str(sb.get("canonical_url", ""))
            sidebar_flow.append(Paragraph(f"<b>{self._pdf_safe(self._short_text(str(sb.get('title', '')), 75))}</b>", styles["SideHeadline"]))
            sidebar_flow.append(Paragraph(f"{sb_src} | {sb_dt}", styles["MetaTiny"]))
            sidebar_flow.append(Paragraph(self._pdf_safe(self._short_text(str(sb.get("explanation", "")), 100)), styles["SideBody"]))
            if sb_url:
                sidebar_flow.append(Paragraph(f'<a href="{escape(sb_url)}" color="#1E3A8A"><u>Details >></u></a>', styles["ReadLink"]))
            sidebar_flow.append(HRFlowable(width="100%", thickness=0.4, color=RULE_LIGHT, spaceBefore=2, spaceAfter=4))

        # "INSIDE THIS ISSUE" index box in left sidebar
        pos_c = sum(1 for s in stories if s.get("sentiment") == "Positive")
        neg_c = sum(1 for s in stories if s.get("sentiment") == "Negative")
        neu_c = sum(1 for s in stories if s.get("sentiment") == "Neutral")
        sidebar_flow.append(
            Table(
                [[Paragraph(
                    "<b>INSIDE THIS ISSUE</b><br/>"
                    "• Markets &amp; Equities .... P. 2<br/>"
                    "• Corporate &amp; Earnings .. P. 2<br/>"
                    "• Banking, RBI &amp; Policy . P. 3<br/>"
                    "• Geopolitics &amp; Global .. P. 3<br/>"
                    f"<b>PULSE:</b> +{pos_c} / -{neg_c} / ~{neu_c}",
                    styles["IndexBox"],
                )]],
                colWidths=[left_w - 4],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F4F6")),
                    ("BOX", (0, 0), (-1, -1), 0.5, RULE_DARK),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]),
            )
        )

        # Center Lead Story
        center_flow: list = []
        if stories:
            lead = stories[0]
            lead_url = str(lead.get("canonical_url", ""))
            lead_src = self._pdf_safe(str(lead.get("source", "Market Wire")))
            lead_dt = self._pdf_safe(self._format_ist_dt(lead.get("published_at")))
            center_flow.append(Paragraph(self._pdf_safe(str(lead.get("title", ""))), styles["LeadHeadline"]))
            center_flow.append(
                Paragraph(
                    f"<b>{self._pdf_safe(str(lead.get('company', 'Indian Market')).upper())}</b>  |  "
                    f"From: <b>{lead_src}</b>  |  {lead_dt}  |  "
                    f"{self._pdf_safe(str(lead.get('sentiment', 'Neutral')))} ({lead.get('importance', 8)}/10)",
                    styles["Byline"],
                )
            )
            if lead_url in image_cache and image_cache[lead_url]:
                lead_img = self._make_rl_image(image_cache[lead_url], center_w - 6, 46 * mm)
                if lead_img:
                    center_flow.append(lead_img)
                    center_flow.append(
                        Paragraph(
                            f"<i>File Photo ({lead_src}): {self._pdf_safe(str(lead.get('company', 'Indian Market')))} - {self._pdf_safe(str(lead.get('sector', 'Markets')))}</i>",
                            styles["PhotoCaption"],
                        )
                    )
            expl_txt = str(lead.get("explanation", "")).strip()
            if expl_txt:
                drop_cap = f'<font size="16" face="Times-Bold"><b>{self._pdf_safe(expl_txt[0])}</b></font>{self._pdf_safe(expl_txt[1:])}'
                center_flow.append(Paragraph(drop_cap, styles["LeadBody"]))
            if lead_url:
                center_flow.append(Paragraph(f'<a href="{escape(lead_url)}" color="#1E3A8A"><u>Read Full Article &amp; Details >></u></a>', styles["ReadLink"]))

        # Right Column Story
        right_flow: list = []
        right_story = stories[8] if len(stories) > 8 else (stories[1] if len(stories) > 1 else None)
        if right_story:
            r_url = str(right_story.get("canonical_url", ""))
            r_src = self._pdf_safe(str(right_story.get("source", "")))
            r_dt = self._pdf_safe(self._format_ist_dt(right_story.get("published_at")))
            right_flow.append(Paragraph(self._pdf_safe(str(right_story.get("sector", "MARKET")).upper()), styles["KickerRed"]))
            right_flow.append(Paragraph(self._pdf_safe(str(right_story.get("title", ""))), styles["RightHeadline"]))
            right_flow.append(Paragraph(f"From: <b>{r_src}</b> | {r_dt}", styles["MetaTiny"]))
            if r_url in image_cache and image_cache[r_url]:
                r_img = self._make_rl_image(image_cache[r_url], right_w - 6, 28 * mm)
                if r_img:
                    right_flow.append(r_img)
                    right_flow.append(Spacer(1, 2))
            right_flow.append(Paragraph(self._pdf_safe(str(right_story.get("explanation", ""))), styles["ArticleBody"]))
            if r_url:
                right_flow.append(Paragraph(f'<a href="{escape(r_url)}" color="#1E3A8A"><u>Read Full Details >></u></a>', styles["ReadLink"]))

        grid_tbl = Table([[sidebar_flow, center_flow, right_flow]], colWidths=[left_w, center_w, right_w])
        grid_tbl.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEAFTER", (0, 0), (1, -1), 0.5, RULE_LIGHT),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
        ]))
        flowables.append(grid_tbl)
        flowables.append(HRFlowable(width="100%", thickness=1.0, color=INK, spaceBefore=6, spaceAfter=5))

        # === 4. BOTTOM FRONT-PAGE FEATURED STRIP (3 stories side by side to fill space cleanly) ===
        bottom_pair = stories[9:12] if len(stories) > 11 else stories[9:11]
        if bottom_pair:
            bp_cells = []
            for bp in bottom_pair:
                bp_url = str(bp.get("canonical_url", ""))
                bp_src = self._pdf_safe(str(bp.get("source", "")))
                bp_dt = self._pdf_safe(self._format_ist_dt(bp.get("published_at")))
                cell_flow = [
                    Paragraph(self._pdf_safe(str(bp.get("sector", "MARKET")).upper()), styles["KickerRed"]),
                    Paragraph(self._pdf_safe(str(bp.get("title", ""))), styles["SubLeadHeadline"]),
                    Paragraph(f"From: <b>{bp_src}</b> | {bp_dt} | {bp.get('sentiment', 'Neutral')} ({bp.get('importance', 7)}/10)", styles["MetaTiny"]),
                    Paragraph(self._pdf_safe(str(bp.get("explanation", ""))), styles["ArticleBody"]),
                ]
                if bp_url:
                    cell_flow.append(Paragraph(f'<a href="{escape(bp_url)}" color="#1E3A8A"><u>Read Full Details >></u></a>', styles["ReadLink"]))
                bp_cells.append(cell_flow)
            bp_tbl = Table([bp_cells], colWidths=[usable_w / len(bp_cells)] * len(bp_cells))
            bp_tbl.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEAFTER", (0, 0), (-2, -1), 0.5, RULE_LIGHT),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            flowables.append(bp_tbl)

        # === 5. SECTION-WISE 2-COLUMN ADAPTIVE INNER PAGES ===
        flowables.append(NextPageTemplate("InnerPage"))
        flowables.append(FrameBreak())

        bucketed = self._bucket_by_section(stories)
        for sec_title, sec_subtitle in self.SECTIONS:
            items = bucketed.get(sec_title, [])
            if not items:
                continue

            flowables.append(HRFlowable(width="100%", thickness=1.5, color=INK, spaceBefore=4, spaceAfter=2))
            flowables.append(Paragraph(sec_title, styles["SectionHeader"]))
            flowables.append(Paragraph(sec_subtitle, styles["SectionSub"]))
            flowables.append(HRFlowable(width="100%", thickness=0.5, color=RULE_LIGHT, spaceBefore=1, spaceAfter=4))

            for item in items:
                flowables.extend(self._render_article_block(item, styles, image_cache, col2_w - 6))

        # === 6. DEDICATED FINAL PAGE: IPO WATCH & ANALYSIS ===
        if ipo_data and (ipo_data.get("issues") or ipo_data.get("news") or ipo_data.get("listed_news") or ipo_data.get("drhp_news")):
            flowables.append(NextPageTemplate("IpoPage"))
            flowables.append(FrameBreak())
            flowables.append(HRFlowable(width="100%", thickness=2.0, color=ACCENT_RED, spaceBefore=2, spaceAfter=3))
            flowables.append(Paragraph("IPO WATCH & ANALYSIS - UPCOMING & ACTIVE ISSUES", styles["SectionHeader"]))
            flowables.append(Paragraph("Primary Market Tracker | Price Bands, Dates, GMP & Key Takeaways", styles["SectionSub"]))
            flowables.append(HRFlowable(width="100%", thickness=0.6, color=INK, spaceBefore=2, spaceAfter=6))

            issues = ipo_data.get("issues", [])
            if issues:
                table_rows = [[
                    Paragraph("<b>COMPANY</b>", styles["ArticleKicker"]),
                    Paragraph("<b>SERIES</b>", styles["ArticleKicker"]),
                    Paragraph("<b>PRICE BAND</b>", styles["ArticleKicker"]),
                    Paragraph("<b>OPEN - CLOSE DATES</b>", styles["ArticleKicker"]),
                    Paragraph("<b>STATUS</b>", styles["ArticleKicker"]),
                ]]
                for iss in issues:
                    table_rows.append([
                        Paragraph(self._pdf_safe(iss.get("company", "")), styles["ArticleBody"]),
                        Paragraph(self._pdf_safe(iss.get("series", "EQ")), styles["MetaTiny"]),
                        Paragraph(self._pdf_safe(iss.get("price_band", "TBA")), styles["ArticleBody"]),
                        Paragraph(self._pdf_safe(iss.get("dates", "TBA")), styles["MetaTiny"]),
                        Paragraph(f"<b>{self._pdf_safe(iss.get('status', 'Upcoming'))}</b>", styles["MetaTiny"]),
                    ])
                ipo_tbl = Table(
                    table_rows,
                    colWidths=[usable_w * 0.34, usable_w * 0.10, usable_w * 0.18, usable_w * 0.24, usable_w * 0.14],
                )
                ipo_tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
                    ("GRID", (0, 0), (-1, -1), 0.5, RULE_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.8, INK),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]))
                flowables.append(ipo_tbl)
                flowables.append(Spacer(1, 8))

            ipo_news = ipo_data.get("news", [])
            if ipo_news:
                flowables.append(Paragraph("UPCOMING IPOs: PRICE BANDS, GMP & ANALYST BUZZ", styles["KickerRed"]))
                flowables.append(Spacer(1, 3))
                for n in ipo_news[:5]:
                    n_title = self._pdf_safe(n.get("title", ""))
                    n_src = self._pdf_safe(n.get("source", "Market Wire"))
                    n_dt = self._pdf_safe(self._format_ist_dt(n.get("published")))
                    n_url = str(n.get("url", ""))
                    flowables.append(Paragraph(f"<b>{n_title}</b>", styles["ArticleHeadline"]))
                    flowables.append(Paragraph(f"From: <b>{n_src}</b> | {n_dt}", styles["MetaTiny"]))
                    if n_url:
                        flowables.append(Paragraph(f'<a href="{escape(n_url)}" color="#1E3A8A"><u>Read IPO Analysis &amp; Details >></u></a>', styles["ReadLink"]))
                    flowables.append(HRFlowable(width="100%", thickness=0.4, color=RULE_LIGHT, spaceBefore=2, spaceAfter=4))

            listed_news = ipo_data.get("listed_news", [])
            if listed_news:
                flowables.append(Spacer(1, 5))
                flowables.append(Paragraph("LAST WEEK LISTED IPOs & MARKET PERFORMANCE", styles["KickerRed"]))
                flowables.append(Spacer(1, 3))
                for ln in listed_news[:5]:
                    ln_title = self._pdf_safe(ln.get("title", ""))
                    ln_src = self._pdf_safe(ln.get("source", "Market Wire"))
                    ln_dt = self._pdf_safe(self._format_ist_dt(ln.get("published")))
                    ln_url = str(ln.get("url", ""))
                    flowables.append(Paragraph(f"<b>{ln_title}</b>", styles["ArticleHeadline"]))
                    flowables.append(Paragraph(f"From: <b>{ln_src}</b> | {ln_dt}", styles["MetaTiny"]))
                    if ln_url:
                        flowables.append(Paragraph(f'<a href="{escape(ln_url)}" color="#1E3A8A"><u>Check Listing &amp; Share Details >></u></a>', styles["ReadLink"]))
                    flowables.append(HRFlowable(width="100%", thickness=0.4, color=RULE_LIGHT, spaceBefore=2, spaceAfter=4))

            drhp_news = ipo_data.get("drhp_news", [])
            if drhp_news:
                flowables.append(Spacer(1, 5))
                flowables.append(Paragraph("NEUTRAL DRHP / RHP FUNDAMENTAL & RISK ANALYSIS", styles["KickerRed"]))
                flowables.append(
                    Paragraph(
                        "<i>Balanced, neutral review of SEBI DRHP/RHP filings: financials, OFS vs Fresh Issue, and key risks (no subscribe/avoid calls).</i>",
                        styles["MetaTiny"],
                    )
                )
                flowables.append(Spacer(1, 3))
                for dn in drhp_news[:4]:
                    dn_title = self._pdf_safe(dn.get("title", ""))
                    dn_src = self._pdf_safe(dn.get("source", "SEBI / Market Wire"))
                    dn_dt = self._pdf_safe(self._format_ist_dt(dn.get("published")))
                    dn_url = str(dn.get("url", ""))
                    flowables.append(Paragraph(f"<b>{dn_title}</b>  <font color='#92400E'>[Neutral Review]</font>", styles["ArticleHeadline"]))
                    flowables.append(
                        Paragraph(
                            f"From: <b>{dn_src}</b> | {dn_dt} | Focus: Revenue/PAT trend, Debt, OFS ratio &amp; Peer Valuation",
                            styles["MetaTiny"],
                        )
                    )
                    if dn_url:
                        flowables.append(Paragraph(f'<a href="{escape(dn_url)}" color="#1E3A8A"><u>Read DRHP / Filing Details >></u></a>', styles["ReadLink"]))
                    flowables.append(HRFlowable(width="100%", thickness=0.4, color=RULE_LIGHT, spaceBefore=2, spaceAfter=4))

            flowables.append(Spacer(1, 6))
            flowables.append(
                Table(
                    [[Paragraph(
                        "<b>IPO INVESTOR CHECKLIST:</b>  1) Compare P/E vs listed peers  |  "
                        "2) Check Offer-for-Sale (OFS) vs Fresh Issue ratio  |  "
                        "3) Track QIB/Anchor subscription on Day 3  |  "
                        "4) Never rely on Grey Market Premium (GMP) alone.",
                        styles["IndexBox"],
                    )]],
                    colWidths=[usable_w],
                    style=TableStyle([
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF2F2")),
                        ("BOX", (0, 0), (-1, -1), 0.7, ACCENT_RED),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]),
                )
            )

        doc.build(flowables)
        return output_path

    @staticmethod
    def _pdf_safe(text: str) -> str:
        """Replace Unicode glyphs unsupported by ReportLab Type1 fonts (preventing ■ boxes)."""
        cleaned = (
            text.replace("₹", "Rs. ")
            .replace("•", "|")
            .replace("→", ">>")
            .replace("–", "-")
            .replace("—", "-")
            .replace("‘", "'")
            .replace("’", "'")
            .replace("“", '"')
            .replace("”", '"')
            .replace("…", "...")
        )
        return escape(cleaned)

    @staticmethod
    def _short_text(text: str, limit: int) -> str:
        t = " ".join(text.split())
        return t if len(t) <= limit else t[: limit - 3].rstrip(" ,;:-") + "..."

    @staticmethod
    def _format_ist_dt(raw_dt: str | None) -> str:
        if not raw_dt:
            return "Recent"
        try:
            dt = date_parser.parse(str(raw_dt))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ist = timezone(timedelta(hours=5, minutes=30))
            return dt.astimezone(ist).strftime("%d %b, %I:%M %p IST").lstrip("0")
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
                buckets["GEOPOLITICS & GLOBAL SHOCKWAVES"].append(s)
            elif "bank" in sec or "macro" in sec or "policy" in cat or "regulatory" in cat:
                buckets["RBI, SEBI & POLICY WATCH"].append(s)
            elif "earnings" in cat or "m&a" in cat or "order" in cat or "corporate" in cat or "dividend" in cat:
                buckets["CORPORATE DEALS & EARNINGS"].append(s)
            else:
                buckets["DALAL STREET & MARKET MOVERS"].append(s)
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
        company = self._pdf_safe(str(item.get("company", "Indian Market")).upper())
        sector = self._pdf_safe(str(item.get("sector", "Broad Market")))
        source = self._pdf_safe(str(item.get("source", "Market Wire")))
        pub_dt = self._pdf_safe(self._format_ist_dt(item.get("published_at")))
        sentiment = str(item.get("sentiment", "Neutral"))
        imp = item.get("importance", 7)
        title = self._pdf_safe(str(item.get("title", "")))
        expl = self._pdf_safe(str(item.get("explanation", "")))
        url = str(item.get("canonical_url", ""))
        s_color = self._sentiment_hex(sentiment)

        block: list = [
            Paragraph(
                f'<b>{company}</b> <font color="#666666">| {sector}</font> '
                f'<font color="{s_color}"><b>[{escape(sentiment)} {imp}/10]</b></font>',
                styles["ArticleKicker"],
            ),
            Paragraph(f"From: <b>{source}</b> | {pub_dt}", styles["MetaTiny"]),
        ]

        img_bytes = image_cache.get(url)
        if img_bytes:
            rl_img = self._make_rl_image(img_bytes, max_w=max_img_w, max_h=28 * mm)
            if rl_img:
                block.append(Spacer(1, 2))
                block.append(rl_img)
                block.append(Spacer(1, 3))

        block.extend([
            Paragraph(title, styles["ArticleHeadline"]),
            Paragraph(expl, styles["ArticleBody"]),
        ])
        if url:
            block.append(
                Paragraph(f'<a href="{escape(url)}" color="#1E3A8A"><u>Read Full Details >></u></a>', styles["ReadLink"])
            )
        block.append(Spacer(1, 2))
        block.append(HRFlowable(width="100%", thickness=0.4, color=RULE_LIGHT, spaceBefore=3, spaceAfter=6))
        return block

    @staticmethod
    def _build_styles() -> dict:
        base = getSampleStyleSheet()
        return {
            "Masthead": ParagraphStyle(
                "Masthead", parent=base["Title"], fontName="Times-Bold", fontSize=24, leading=26,
                alignment=TA_CENTER, textColor=INK, spaceAfter=0,
            ),
            "MastLeft": ParagraphStyle(
                "MastLeft", parent=base["Normal"], fontName="Helvetica", fontSize=6.5, leading=8.5,
                alignment=TA_LEFT, textColor=MUTED,
            ),
            "MastRight": ParagraphStyle(
                "MastRight", parent=base["Normal"], fontName="Helvetica", fontSize=6.5, leading=8.5,
                alignment=TA_RIGHT, textColor=MUTED,
            ),
            "TeaserText": ParagraphStyle(
                "TeaserText", parent=base["Normal"], fontName="Times-Roman", fontSize=7, leading=8.5,
                textColor=INK,
            ),
            "RedBoxHeader": ParagraphStyle(
                "RedBoxHeader", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=9.5,
                textColor=WHITE,
            ),
            "SideHeadline": ParagraphStyle(
                "SideHeadline", parent=base["Normal"], fontName="Times-Bold", fontSize=9.2, leading=11,
                textColor=INK, spaceAfter=1.5,
            ),
            "SideBody": ParagraphStyle(
                "SideBody", parent=base["Normal"], fontName="Times-Roman", fontSize=8.4, leading=10.5,
                alignment=TA_JUSTIFY, textColor=INK, spaceAfter=1.5,
            ),
            "KickerRed": ParagraphStyle(
                "KickerRed", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10,
                textColor=ACCENT_RED, spaceAfter=1.5,
            ),
            "LeadHeadline": ParagraphStyle(
                "LeadHeadline", parent=base["Heading1"], fontName="Times-Bold", fontSize=18, leading=21,
                textColor=INK, spaceAfter=2,
            ),
            "SubLeadHeadline": ParagraphStyle(
                "SubLeadHeadline", parent=base["Normal"], fontName="Times-Bold", fontSize=11.5, leading=13.5,
                textColor=INK, spaceAfter=2,
            ),
            "RightHeadline": ParagraphStyle(
                "RightHeadline", parent=base["Normal"], fontName="Times-Bold", fontSize=11.5, leading=13.5,
                textColor=INK, spaceAfter=2,
            ),
            "Byline": ParagraphStyle(
                "Byline", parent=base["Normal"], fontName="Helvetica", fontSize=7.8, leading=10,
                textColor=MUTED, spaceAfter=3,
            ),
            "MetaTiny": ParagraphStyle(
                "MetaTiny", parent=base["Normal"], fontName="Helvetica", fontSize=7.4, leading=9.5,
                textColor=MUTED, spaceAfter=2,
            ),
            "FolioBar": ParagraphStyle(
                "FolioBar", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.2, leading=9.5,
                alignment=TA_CENTER, textColor=MUTED, spaceAfter=1,
            ),
            "IndexBox": ParagraphStyle(
                "IndexBox", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, leading=10,
                textColor=INK,
            ),
            "PhotoCaption": ParagraphStyle(
                "PhotoCaption", parent=base["Normal"], fontName="Times-Italic", fontSize=7.2, leading=9,
                textColor=MUTED, spaceBefore=1, spaceAfter=3,
            ),
            "LeadBody": ParagraphStyle(
                "LeadBody", parent=base["Normal"], fontName="Times-Roman", fontSize=10.2, leading=13,
                alignment=TA_JUSTIFY, textColor=INK, spaceAfter=2,
            ),
            "SectionHeader": ParagraphStyle(
                "SectionHeader", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=13,
                textColor=ACCENT_BLUE, spaceAfter=1,
            ),
            "SectionSub": ParagraphStyle(
                "SectionSub", parent=base["Normal"], fontName="Times-Italic", fontSize=8.5, leading=10.5,
                textColor=MUTED, spaceAfter=2,
            ),
            "ArticleKicker": ParagraphStyle(
                "ArticleKicker", parent=base["Normal"], fontName="Helvetica", fontSize=7.8, leading=9.8,
                textColor=INK, spaceAfter=1,
            ),
            "ArticleHeadline": ParagraphStyle(
                "ArticleHeadline", parent=base["Normal"], fontName="Times-Bold", fontSize=10.5, leading=12.5,
                textColor=INK, spaceAfter=2,
            ),
            "ArticleBody": ParagraphStyle(
                "ArticleBody", parent=base["Normal"], fontName="Times-Roman", fontSize=9.2, leading=11.5,
                alignment=TA_JUSTIFY, textColor=INK, spaceAfter=2,
            ),
            "ReadLink": ParagraphStyle(
                "ReadLink", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10,
                textColor=ACCENT_BLUE, spaceAfter=1,
            ),
        }
