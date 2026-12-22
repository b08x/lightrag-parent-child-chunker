"""Unit tests for lightrag_parent_child_chunker."""

from __future__ import annotations

from lightrag.utils import TiktokenTokenizer

from lightrag_parent_child_chunker.chunker import (
    _build_parent_prefix,
    _recursive_split,
    chunk_parent_child,
)


def test_build_parent_prefix_truncates_long_heading_with_tokenspan() -> None:
    tok = TiktokenTokenizer()
    long_breadcrumb = " > ".join(["Architecture Overview"] * 40)
    prefix = _build_parent_prefix(tok, long_breadcrumb, "body text", max_prefix_tokens=32)
    assert prefix.startswith("[Parent: ")
    assert prefix.endswith("]")
    assert len(tok.encode(prefix)) <= 33


def test_chunk_parent_child_empty_and_normal_content() -> None:
    tok = TiktokenTokenizer()
    assert chunk_parent_child(tok, "") == []
    assert chunk_parent_child(tok, "   \n\n  ") == []

    long_heading = " ".join(["Architecture"] * 200)
    doc = f"# {long_heading}\n\n" + " ".join(["word"] * 600)
    chunks = chunk_parent_child(
        tok, doc, chunk_token_size=512, chunk_overlap_token_size=64
    )
    assert len(chunks) >= 2
    assert all(c["tokens"] <= 512 for c in chunks)
    assert [c["chunk_order_index"] for c in chunks] == list(range(len(chunks)))


def test_recursive_split_fallback_without_separators() -> None:
    tok = TiktokenTokenizer()
    no_sep = "x" * 5000
    parts = _recursive_split(tok, no_sep, 64, separators=())
    assert len(parts) > 1
    assert all(len(tok.encode(part)) <= 64 for part in parts)
