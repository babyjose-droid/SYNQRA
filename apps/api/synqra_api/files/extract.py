"""Text extraction per format. Returns (location, text) sections so citations can point to pages/sheets."""

import csv
import io

Section = tuple[str, str]


def extract(ext: str, data: bytes) -> list[Section]:
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return [(f"p. {i + 1}", (page.extract_text() or "").strip()) for i, page in enumerate(reader.pages)]
    if ext == ".docx":
        import docx

        doc = docx.Document(io.BytesIO(data))
        sections: list[Section] = []
        current, buf = "section 1", list[str]()
        n = 1
        for para in doc.paragraphs:
            if para.style is not None and para.style.name.lower().startswith("heading") and buf:
                sections.append((current, "\n".join(buf)))
                n += 1
                current, buf = f"section {n}: {para.text[:40]}", []
            if para.text.strip():
                buf.append(para.text)
        for t_i, table in enumerate(doc.tables, start=1):
            rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
            sections.append((f"table {t_i}", "\n".join(rows)))
        if buf:
            sections.append((current, "\n".join(buf)))
        return sections
    if ext == ".pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        out: list[Section] = []
        for i, slide in enumerate(prs.slides, start=1):
            texts = [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
            out.append((f"slide {i}", "\n".join(texts)))
        return out
    if ext == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    rows.append(", ".join("" if v is None else str(v) for v in row))
                if len(rows) >= 5000:
                    break
            out.append((f"sheet {ws.title}", "\n".join(rows)))
        return out
    text = data.decode("utf-8", errors="replace")
    if ext == ".csv":
        csv_rows: list[list[str]] = [list(r) for r in csv.reader(io.StringIO(text))]
        lines = [", ".join(r) for r in csv_rows[:5000]]
        return [("rows 1-" + str(len(lines)), "\n".join(lines))]
    return [("text", text)]


def chunk(sections: list[Section], max_chars: int = 3000, overlap: int = 300) -> list[Section]:
    """Split sections into ~750-token chunks with overlap, keeping each chunk's location."""
    out: list[Section] = []
    for loc, text in sections:
        text = text.strip()
        if not text:
            continue
        start = 0
        while start < len(text):
            end = min(len(text), start + max_chars)
            if end < len(text):
                cut = text.rfind("\n", start + max_chars // 2, end)
                if cut == -1:
                    cut = text.rfind(" ", start + max_chars // 2, end)
                if cut > start:
                    end = cut
            out.append((loc, text[start:end].strip()))
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)
    return out
