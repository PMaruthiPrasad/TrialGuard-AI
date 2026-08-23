"""Generate DOCX and PDF sample documents from the Markdown sources.

Run this once so the demo corpus covers all four supported formats and the PDF path
(the only one that carries real page numbers) is genuinely exercised.

    python scripts/make_sample_docs.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "data" / "sample"

BANNER = "SYNTHETIC DEMO DATA - NOT FOR CLINICAL USE"


def _read_markdown(path: Path) -> list[tuple[str, str]]:
    """Return (kind, text) pairs where kind is 'h1', 'h2', 'h3' or 'p'."""
    blocks: list[tuple[str, str]] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            text = " ".join(line.strip() for line in buffer).strip()
            if text:
                blocks.append(("p", text))
            buffer.clear()

    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        heading = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if heading:
            flush()
            blocks.append((f"h{len(heading.group(1))}", heading.group(2).strip()))
            continue
        if not stripped:
            flush()
            continue
        # Tables and bold markers render poorly; strip the syntax, keep the content.
        cleaned = stripped.replace("**", "").replace("|", " ")
        cleaned = re.sub(r"^[-=]{3,}$", "", cleaned)
        if cleaned:
            buffer.append(cleaned)
    flush()
    return blocks


def make_docx(source: Path, target: Path) -> None:
    import docx

    document = docx.Document()
    document.add_heading(BANNER, level=1)
    document.add_paragraph(
        "Fictional document generated for a software demonstration. It contains no "
        "real study, site, investigator or participant information."
    )

    for kind, text in _read_markdown(source):
        if kind == "h1":
            document.add_heading(text, level=1)
        elif kind == "h2":
            document.add_heading(text, level=2)
        elif kind == "h3":
            document.add_heading(text, level=3)
        else:
            document.add_paragraph(text)

    document.save(target)
    print(f"wrote {target.name}")


def make_pdf(source: Path, target: Path) -> None:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    story = [
        Paragraph(BANNER, styles["Title"]),
        Paragraph(
            "Fictional document generated for a software demonstration. It contains "
            "no real study, site, investigator or participant information.",
            styles["Italic"],
        ),
        Spacer(1, 0.25 * inch),
    ]

    style_for = {
        "h1": styles["Heading1"],
        "h2": styles["Heading2"],
        "h3": styles["Heading3"],
        "p": styles["BodyText"],
    }
    for kind, text in _read_markdown(source):
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        story.append(Paragraph(safe, style_for[kind]))
        if kind.startswith("h"):
            story.append(Spacer(1, 0.06 * inch))

    SimpleDocTemplate(
        str(target),
        pagesize=LETTER,
        title=target.stem,
        leftMargin=0.9 * inch,
        rightMargin=0.9 * inch,
        topMargin=0.9 * inch,
        bottomMargin=0.9 * inch,
    ).build(story)
    print(f"wrote {target.name}")


def main() -> int:
    protocol = SAMPLE_DIR / "PROTOCOL-TG-001.md"
    sap = SAMPLE_DIR / "SAP-TG-001.md"
    if not protocol.exists():
        print(f"missing source: {protocol}", file=sys.stderr)
        return 1

    # The protocol becomes the PDF, because PDF is the only format that carries real
    # page numbers and the protocol is what evidence most often cites.
    make_pdf(protocol, SAMPLE_DIR / "PROTOCOL-TG-001.pdf")
    make_docx(sap, SAMPLE_DIR / "SAP-TG-001.docx")
    print("\nSample corpus now covers .md, .txt, .pdf and .docx")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
