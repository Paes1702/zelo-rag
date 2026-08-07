import io

from docx import Document as DocxDocument
from pypdf import PdfReader

PDF_CONTENT_TYPE = "application/pdf"
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT_CONTENT_TYPES = {"text/plain", "text/markdown"}


def extract_text(content: bytes, content_type: str) -> str:
    if content_type == PDF_CONTENT_TYPE:
        reader = PdfReader(io.BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if content_type == DOCX_CONTENT_TYPE:
        doc = DocxDocument(io.BytesIO(content))
        return "\n".join(p.text for p in doc.paragraphs)
    if content_type in TEXT_CONTENT_TYPES:
        return content.decode("utf-8")
    raise ValueError(f"Unsupported content type: {content_type}")
