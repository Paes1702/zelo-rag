import pytest

from app.services.chunking import chunk_text


def test_chunk_text_splits_with_overlap():
    text = "a" * 25
    chunks = chunk_text(text, chunk_size=10, chunk_overlap=2)
    assert chunks == ["a" * 10, "a" * 10, "a" * 9]


def test_chunk_text_empty_returns_no_chunks():
    assert chunk_text("   ", chunk_size=10, chunk_overlap=2) == []


def test_chunk_text_rejects_overlap_gte_size():
    with pytest.raises(ValueError):
        chunk_text("hello", chunk_size=5, chunk_overlap=5)
