"""Minimal Markdown -> PDF converter (reportlab) used to build SRS.pdf and final_report.pdf.

Supports: #/##/### headings, paragraphs, **bold**, *italic*, `code`, bullet and numbered
lists, pipe tables, --- rules, fenced code blocks and images ![caption](path).

Usage: python tools/md2pdf.py input.md output.pdf
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (HRFlowable, Image, KeepTogether, ListFlowable, ListItem,
                                Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

ACCENT = colors.HexColor("#0F766E")
INK = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#6B7280")
GRID = colors.HexColor("#D1D5DB")
HEAD_BG = colors.HexColor("#E6F2F1")

base = getSampleStyleSheet()
STYLES = {
    "h1": ParagraphStyle("h1", parent=base["Heading1"], fontSize=20, leading=24,
                         textColor=ACCENT, spaceAfter=8, spaceBefore=4),
    "h2": ParagraphStyle("h2", parent=base["Heading2"], fontSize=14, leading=18,
                         textColor=ACCENT, spaceBefore=10, spaceAfter=5),
    "h3": ParagraphStyle("h3", parent=base["Heading3"], fontSize=11.5, leading=15,
                         textColor=INK, spaceBefore=8, spaceAfter=4),
    "body": ParagraphStyle("body", parent=base["BodyText"], fontSize=9.6, leading=13.4,
                           textColor=INK, spaceAfter=5),
    "cell": ParagraphStyle("cell", parent=base["BodyText"], fontSize=8.4, leading=10.8,
                           textColor=INK),
    "cellh": ParagraphStyle("cellh", parent=base["BodyText"], fontSize=8.4, leading=10.8,
                            textColor=INK, fontName="Helvetica-Bold"),
    "caption": ParagraphStyle("caption", parent=base["BodyText"], fontSize=8.4, leading=11,
                              textColor=MUTED, alignment=TA_CENTER, spaceAfter=8),
    "code": ParagraphStyle("code", parent=base["Code"], fontSize=7.6, leading=9.6,
                           backColor=colors.HexColor("#F3F4F6"), borderPadding=4),
}


def inline(text: str) -> str:
    """Convert inline markdown to reportlab mini-HTML."""
    text = text.replace("&nbsp;", " ").replace("₹", "INR ")
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r'<font face="Courier" color="#7C2D12">\1</font>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<link href="\2" color="#0F766E">\1</link>', text)
    return text


def build_table(rows: list[list[str]], width: float) -> Table:
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    # column widths proportional to content length (bounded)
    def weight(c):
        longest_cell = max(min(len(r[c]), 50) for r in rows)
        longest_word = max((len(w) for r in rows for w in r[c].replace("**", "").split()), default=1)
        return max(longest_cell * 0.7, longest_word + 3) + 2
    lens = [weight(c) for c in range(ncol)]
    total = sum(lens)
    widths = [width * l / total for l in lens]
    data = [[Paragraph(inline(c), STYLES["cellh" if i == 0 else "cell"]) for c in r]
            for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFAFA")]),
    ]))
    return t


def convert(md_path: Path, pdf_path: Path, footer: str = "") -> None:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4, leftMargin=18 * mm,
                            rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=md_path.stem)
    width = A4[0] - 36 * mm
    story: list = []
    i = 0
    para: list[str] = []

    def flush_para():
        if para:
            story.append(Paragraph(inline(" ".join(para)), STYLES["body"]))
            para.clear()

    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if s.startswith("```"):
            flush_para()
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            story.append(Preformatted("\n".join(block), STYLES["code"]))
            story.append(Spacer(1, 4))
        elif s.startswith("<!--"):
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
        elif s.startswith("# "):
            flush_para(); story.append(Paragraph(inline(s[2:]), STYLES["h1"]))
        elif s.startswith("## "):
            flush_para(); story.append(Paragraph(inline(s[3:]), STYLES["h2"]))
        elif s.startswith("### "):
            flush_para(); story.append(Paragraph(inline(s[4:]), STYLES["h3"]))
        elif s == "---":
            flush_para()
            story.append(HRFlowable(width="100%", thickness=0.6, color=GRID,
                                    spaceBefore=4, spaceAfter=6))
        elif s == "\\pagebreak":
            from reportlab.platypus import PageBreak
            flush_para(); story.append(PageBreak())
        elif s.startswith("!["):
            flush_para()
            m = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", s)
            if m:
                img_path = (md_path.parent / m.group(2)).resolve()
                if img_path.exists():
                    from reportlab.lib.utils import ImageReader
                    iw, ih = ImageReader(str(img_path)).getSize()
                    w = min(width, iw)
                    h = w * ih / iw
                    if h > 120 * mm:
                        h = 120 * mm
                        w = h * iw / ih
                    story.append(KeepTogether([Image(str(img_path), width=w, height=h),
                                               Paragraph(inline(m.group(1)), STYLES["caption"])]))
                else:
                    story.append(Paragraph(f"[missing image: {m.group(2)}]", STYLES["caption"]))
        elif s.startswith("|"):
            flush_para()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            story.append(build_table(rows, width))
            story.append(Spacer(1, 6))
            continue
        elif re.match(r"^(\s*)([-*]|\d+\.)\s+", line):
            flush_para()
            items = []
            numbered = bool(re.match(r"^\s*\d+\.", line))
            while i < len(lines) and re.match(r"^(\s*)([-*]|\d+\.)\s+", lines[i]):
                txt = re.sub(r"^(\s*)([-*]|\d+\.)\s+", "", lines[i])
                items.append(ListItem(Paragraph(inline(txt), STYLES["body"]), leftIndent=12))
                i += 1
            story.append(ListFlowable(items, bulletType="1" if numbered else "bullet",
                                      start="1" if numbered else None, leftIndent=14,
                                      bulletFontSize=8 if not numbered else 9))
            continue
        elif not s:
            flush_para()
        else:
            para.append(s)
        i += 1
    flush_para()

    def on_page(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 9 * mm, footer)
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("usage: python tools/md2pdf.py input.md output.pdf [footer]")
    convert(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "")
    print(f"wrote {sys.argv[2]}")
