import pytest

from app.services.extraction import extract_text


def test_extract_text_plain():
    assert extract_text(b"ola mundo", "text/plain") == "ola mundo"


def test_extract_text_markdown():
    assert extract_text(b"# titulo", "text/markdown") == "# titulo"


def test_extract_text_rejects_unsupported_type():
    with pytest.raises(ValueError):
        extract_text(b"...", "application/zip")
