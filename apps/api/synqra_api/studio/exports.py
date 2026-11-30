"""Document exports from Markdown-ish text: DOCX, PPTX, XLSX, PDF, MD. Templates use SYNQRA brand colours."""

import io
import re

BRAND = (0x7B, 0x3F, 0xF2)  # Electric Purple
INK = (0x0B, 0x0F, 0x1A)
MIME = {
    "md": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def _blocks(md: str) -> list[tuple[str, str]]:
    """Parse into (kind, text): h1/h2/h3/bullet/para."""
    out: list[tuple[str, str]] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append(("para", " ".join(para).strip()))
            para.clear()

    for raw in md.splitlines():
        line = raw.rstrip()
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            flush()
            out.append((f"h{len(m.group(1))}", m.group(2).strip()))
        elif re.match(r"^\s*([-*•]|\d+[.)])\s+", line):
            flush()
            out.append(("bullet", re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", line)))
        elif not line.strip():
            flush()
        else:
            para.append(line.strip())
    flush()
    return out


def _plain(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)


def to_docx(title: str, md: str) -> bytes:
    import docx
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    h = d.add_heading(title, 0)
    for run in h.runs:
        run.font.color.rgb = RGBColor(*BRAND)
    for kind, text in _blocks(md):
        if kind.startswith("h"):
            d.add_heading(_plain(text), int(kind[1]))
        elif kind == "bullet":
            d.add_paragraph(_plain(text), style="List Bullet")
        else:
            d.add_paragraph(_plain(text))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def to_pptx(title: str, md: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9
    cover = prs.slides.add_slide(prs.slide_layouts[0])
    cover.shapes.title.text = title
    cover.shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(*BRAND)  # type: ignore[no-untyped-call]
    cover.placeholders[1].text = "Prepared with SYNQRA"
    slides: list[tuple[str, list[str]]] = []
    for kind, text in _blocks(md):
        if kind in ("h1", "h2") or not slides:
            slides.append((_plain(text) if kind in ("h1", "h2") else title, [] if kind in ("h1", "h2") else [text]))
        else:
            slides[-1][1].append(_plain(text))
    for heading, lines in slides[:30]:
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = heading[:90]
        tf = sl.placeholders[1].text_frame
        tf.clear()
        for i, line in enumerate(lines[:8]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = line[:220]
            p.font.size = Pt(18)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def to_xlsx(title: str, md: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14, color="7B3FF2")
    for kind, text in _blocks(md):
        if "|" in text and kind == "para":
            ws.append([c.strip() for c in text.strip("|").split("|")])
        else:
            ws.append([("• " if kind == "bullet" else "") + _plain(text)])
            if kind.startswith("h"):
                ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.column_dimensions["A"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(title: str, md: str) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.Color(*(c / 255 for c in BRAND))
    story = [Paragraph(escape(title), styles["Title"]), Spacer(1, 8)]
    bullets: list[ListItem] = []
    for kind, text in _blocks(md):
        if kind != "bullet" and bullets:
            story.append(ListFlowable(bullets, bulletType="bullet"))
            bullets = []
        t = escape(_plain(text))
        if kind == "bullet":
            bullets.append(ListItem(Paragraph(t, styles["BodyText"])))
        elif kind.startswith("h"):
            story.append(Paragraph(t, styles["Heading" + str(min(int(kind[1]) + 1, 4))]))
        else:
            story.append(Paragraph(t, styles["BodyText"]))
    if bullets:
        story.append(ListFlowable(bullets, bulletType="bullet"))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=title, author="SYNQRA").build(story)
    return buf.getvalue()


def export(fmt: str, title: str, md: str) -> bytes:
    if fmt == "md":
        return f"# {title}\n\n{md}\n".encode()
    fn = {"docx": to_docx, "pptx": to_pptx, "xlsx": to_xlsx, "pdf": to_pdf}.get(fmt)
    if fn is None:
        raise ValueError(f"unsupported format {fmt}")
    return fn(title, md)
