"""Text extraction that preserves page and section provenance.

Provenance is the point of this module. A PDF genuinely carries page numbers, so
those are recorded. DOCX, Markdown and plain text do not, so ``page_number`` stays
``None`` and the UI renders "Page unavailable". A page number is never invented.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from app.logging_config import get_logger

log = get_logger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}

# File signatures, checked against the actual bytes rather than trusting the
# client-supplied filename or content type.
_MAGIC_BYTES: dict[str, bytes] = {
    ".pdf": b"%PDF-",
    ".docx": b"PK\x03\x04",
}


class ExtractionError(RuntimeError):
    pass


@dataclass
class TextBlock:
    """One contiguous piece of source text with where it came from."""

    text: str
    page_number: int | None = None
    section: str | None = None


@dataclass
class ExtractedDocument:
    blocks: list[TextBlock] = field(default_factory=list)
    page_count: int | None = None
    document_type: str = "txt"
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)


def normalise_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return ".md" if ext == ".markdown" else ext


def verify_magic_bytes(data: bytes, extension: str) -> bool:
    """Confirm the file really is what its extension claims."""
    expected = _MAGIC_BYTES.get(extension)
    if expected is None:
        # Text formats have no signature; reject only if it looks binary.
        return b"\x00" not in data[:2048]
    return data.startswith(expected)


# --------------------------------------------------------------------- markdown
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
# A numbered heading such as "4.1 Inclusion Criteria" - common in protocol documents.
_NUMBERED_HEADING = re.compile(r"^\s*(\d+(?:\.\d+)*)[.)]?\s+([A-Z][^\n]{2,90})$")


def _looks_like_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped:
        return None
    md = _MD_HEADING.match(stripped)
    if md:
        return md.group(2).strip()
    numbered = _NUMBERED_HEADING.match(stripped)
    if numbered:
        return f"{numbered.group(1)} {numbered.group(2)}".strip()
    # ALL CAPS short line, e.g. "INCLUSION CRITERIA"
    if (
        3 <= len(stripped) <= 80
        and stripped.upper() == stripped
        and any(c.isalpha() for c in stripped)
    ):
        return stripped.title()
    return None


def _blocks_from_lines(lines: list[str], page_number: int | None) -> list[TextBlock]:
    """Group lines into section-tagged blocks."""
    blocks: list[TextBlock] = []
    current_section: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            text = "\n".join(buffer).strip()
            if text:
                blocks.append(
                    TextBlock(text=text, page_number=page_number, section=current_section)
                )
            buffer.clear()

    for line in lines:
        heading = _looks_like_heading(line)
        if heading is not None:
            flush()
            current_section = heading
            # Keep the heading itself in the text so it is retrievable.
            buffer.append(line.strip())
            continue
        buffer.append(line)

    flush()
    return blocks


def extract_text(data: bytes, filename: str) -> ExtractedDocument:
    """Dispatch on extension. Raises ExtractionError on unrecoverable failure."""
    extension = normalise_extension(filename)
    if extension not in SUPPORTED_EXTENSIONS:
        raise ExtractionError(f"Unsupported file type: {extension or '(none)'}")
    if not verify_magic_bytes(data, extension):
        raise ExtractionError(
            f"File content does not match its {extension} extension"
        )

    if extension == ".pdf":
        return _extract_pdf(data)
    if extension == ".docx":
        return _extract_docx(data)
    return _extract_text(data, extension)


def _extract_pdf(data: bytes) -> ExtractedDocument:
    import io

    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Could not open PDF: {exc}") from exc

    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("PDF is encrypted and cannot be read") from exc

    doc = ExtractedDocument(page_count=len(reader.pages), document_type="pdf")
    carried_section: str | None = None

    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:  # noqa: BLE001 - one bad page must not lose the rest
            doc.warnings.append(f"Page {index}: extraction failed ({exc})")
            log.warning("pdf_page_extraction_failed", page=index, error=str(exc))
            continue
        if not text.strip():
            doc.warnings.append(f"Page {index}: no extractable text (possibly a scan)")
            continue

        page_blocks = _blocks_from_lines(text.splitlines(), page_number=index)
        # A section heading often applies to text continuing on the next page.
        for block in page_blocks:
            if block.section is None:
                block.section = carried_section
            else:
                carried_section = block.section
        doc.blocks.extend(page_blocks)

    if not doc.blocks:
        raise ExtractionError("No extractable text found in PDF (it may be a scanned image)")
    return doc


def _extract_docx(data: bytes) -> ExtractedDocument:
    import io

    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Could not open DOCX: {exc}") from exc

    # DOCX has no reliable page concept without rendering, so page_number stays None.
    doc = ExtractedDocument(page_count=None, document_type="docx")
    current_section: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            text = "\n".join(buffer).strip()
            if text:
                doc.blocks.append(
                    TextBlock(text=text, page_number=None, section=current_section)
                )
            buffer.clear()

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name if paragraph.style is not None else "") or ""
        if style.lower().startswith("heading") or style.lower() == "title":
            flush()
            current_section = text
            buffer.append(text)
            continue
        heading = _looks_like_heading(text)
        if heading is not None:
            flush()
            current_section = heading
        buffer.append(text)

    flush()

    for table in document.tables:
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            doc.blocks.append(
                TextBlock(text="\n".join(rows), page_number=None, section=current_section)
            )

    if not doc.blocks:
        raise ExtractionError("No extractable text found in DOCX")
    doc.warnings.append("DOCX carries no page numbers; evidence will show 'Page unavailable'.")
    return doc


def _extract_text(data: bytes, extension: str) -> ExtractedDocument:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError(f"Could not decode text file: {exc}") from exc

    doc_type = "markdown" if extension == ".md" else "txt"
    doc = ExtractedDocument(page_count=None, document_type=doc_type)
    doc.blocks = _blocks_from_lines(text.splitlines(), page_number=None)
    if not doc.blocks:
        raise ExtractionError("File contains no text")
    doc.warnings.append(
        f"{doc_type} carries no page numbers; evidence will show 'Page unavailable'."
    )
    return doc
