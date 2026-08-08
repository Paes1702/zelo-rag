import pytest

from app.services.extraction import extract_text
from tests.fixtures import DOCX_CONTENT_TYPE, PDF_CONTENT_TYPE, make_docx, make_pdf


def test_extract_text_plain():
    assert extract_text(b"ola mundo", "text/plain") == "ola mundo"


def test_extract_text_markdown():
    assert extract_text(b"# titulo", "text/markdown") == "# titulo"


def test_extract_text_rejects_unsupported_type():
    with pytest.raises(ValueError):
        extract_text(b"...", "application/zip")


def test_extract_text_from_pdf():
    content = make_pdf("Como resetar sua senha")

    assert "Como resetar sua senha" in extract_text(content, PDF_CONTENT_TYPE)


def test_extract_text_from_docx():
    content = make_docx("Como resetar sua senha", "Horario de atendimento: 9h as 18h")

    extracted = extract_text(content, DOCX_CONTENT_TYPE)

    assert "Como resetar sua senha" in extracted
    assert "Horario de atendimento: 9h as 18h" in extracted


def test_corrupt_pdf_raises_a_non_value_error():
    """Documents the exception type the router must handle.

    pypdf raises its own `PdfReadError`, which is NOT a `ValueError` — the reason
    a corrupt PDF used to escape the router's `except ValueError` as an uncaught
    500 and strand the document row at status="processing".
    """
    with pytest.raises(Exception) as exc_info:
        extract_text(b"definitely not a pdf", PDF_CONTENT_TYPE)

    assert not isinstance(exc_info.value, ValueError)


def test_corrupt_docx_raises_a_non_value_error():
    with pytest.raises(Exception) as exc_info:
        extract_text(b"definitely not a docx", DOCX_CONTENT_TYPE)

    assert not isinstance(exc_info.value, ValueError)
