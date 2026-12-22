"""Parent-aware recursive child chunker for LightRAG.

Splits documents into <=4000-token parent sections (respecting Markdown headings
and cascaded delimiters), then recursively splits each parent into child chunks
within ``chunk_token_size`` (e.g. 512 tokens) prefixed with their parent
heading/context breadcrumb.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lightrag.chunker.registry import ChunkingContext
    from lightrag.utils import Tokenizer

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_DEFAULT_SEPARATORS = ("\n\n", "\n", ". ", "? ", "! ", " ", "")


def _token_len(tokenizer: Tokenizer, text: str) -> int:
    return len(tokenizer.encode(text))


def _split_text_by_token_limit(
    tokenizer: Tokenizer,
    text: str,
    max_tokens: int,
) -> list[str]:
    """Slice ``text`` into strings using ``tokenizer.split_by_token_limit`` spans."""
    spans = tokenizer.split_by_token_limit(text, max_tokens)
    pieces: list[str] = []
    for span in spans:
        piece = span if isinstance(span, str) else text[span.start : span.end]
        if piece:
            pieces.append(piece)
    return pieces


def _split_by_separator(text: str, sep: str) -> list[str]:
    if sep == "":
        return list(text)
    parts = text.split(sep)
    out: list[str] = []
    for i, part in enumerate(parts):
        piece = part if i == len(parts) - 1 else part + sep
        if piece:
            out.append(piece)
    return out


def _recursive_split(
    tokenizer: Tokenizer,
    text: str,
    max_tokens: int,
    separators: tuple[str, ...] = _DEFAULT_SEPARATORS,
) -> list[str]:
    """Recursively split ``text`` into pieces each <= ``max_tokens``."""
    stripped = text.strip()
    if not stripped:
        return []
    if _token_len(tokenizer, stripped) <= max_tokens:
        return [stripped]

    if not separators:
        return [
            seg.strip()
            for seg in _split_text_by_token_limit(tokenizer, stripped, max_tokens)
            if seg.strip()
        ]

    sep = separators[0]
    rest_seps = separators[1:]
    pieces = _split_by_separator(text, sep)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = (current + piece) if current else piece
        if _token_len(tokenizer, candidate.strip()) <= max_tokens:
            current = candidate
            continue

        if current.strip():
            chunks.append(current.strip())
            current = ""

        if _token_len(tokenizer, piece.strip()) <= max_tokens:
            current = piece
        else:
            chunks.extend(_recursive_split(tokenizer, piece, max_tokens, rest_seps))

    if current.strip():
        chunks.append(current.strip())
    return chunks


def _apply_overlap(
    tokenizer: Tokenizer,
    pieces: list[str],
    max_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    """Prepend up to ``overlap_tokens`` from the previous piece when it fits."""
    if overlap_tokens <= 0 or len(pieces) <= 1:
        return pieces

    out: list[str] = [pieces[0]]
    for idx in range(1, len(pieces)):
        prev_tokens = tokenizer.encode(pieces[idx - 1])
        tail_ids = prev_tokens[-overlap_tokens:] if len(prev_tokens) > overlap_tokens else prev_tokens
        tail_text = tokenizer.decode(tail_ids).strip()
        if tail_text:
            merged = f"{tail_text} {pieces[idx]}"
            if _token_len(tokenizer, merged) <= max_tokens:
                out.append(merged)
                continue
        out.append(pieces[idx])
    return out


def _extract_parent_sections(
    tokenizer: Tokenizer,
    content: str,
    parent_max_tokens: int,
) -> list[tuple[str, str]]:
    """Split content into ``(breadcrumb, body)`` parent blocks <= ``parent_max_tokens``."""
    lines = content.splitlines(keepends=True)
    stack: list[tuple[int, str]] = []
    raw_sections: list[tuple[str, str]] = []
    buf: list[str] = []

    def _breadcrumb() -> str:
        return " > ".join(title for _, title in stack)

    for line in lines:
        m = _HEADING_RE.match(line.rstrip("\r\n"))
        if m:
            if buf:
                text = "".join(buf).strip()
                if text:
                    raw_sections.append((_breadcrumb(), text))
                buf = []
            level = len(m.group(1))
            title = m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            buf.append(line)
        else:
            buf.append(line)

    if buf:
        text = "".join(buf).strip()
        if text:
            raw_sections.append((_breadcrumb(), text))

    if not raw_sections and content.strip():
        raw_sections = [("", content.strip())]

    parents: list[tuple[str, str]] = []
    for breadcrumb, body in raw_sections:
        if _token_len(tokenizer, body) <= parent_max_tokens:
            parents.append((breadcrumb, body))
        else:
            for sub in _recursive_split(tokenizer, body, parent_max_tokens):
                parents.append((breadcrumb, sub))
    return parents


def _build_parent_prefix(
    tokenizer: Tokenizer,
    breadcrumb: str,
    parent_body: str,
    max_prefix_tokens: int,
) -> str:
    """Build a compact parent header bounded to ``max_prefix_tokens``."""
    if max_prefix_tokens <= 8:
        return ""

    if breadcrumb:
        header = f"[Parent: {breadcrumb}]"
    else:
        first_line = next((ln.strip() for ln in parent_body.splitlines() if ln.strip()), "")
        if not first_line:
            return ""
        header = f"[Context: {first_line}]"

    if _token_len(tokenizer, header) <= max_prefix_tokens:
        return header

    trimmed_parts = _split_text_by_token_limit(tokenizer, header, max_prefix_tokens - 1)
    if not trimmed_parts:
        return ""
    trimmed = trimmed_parts[0].rstrip()
    return f"{trimmed}]" if not trimmed.endswith("]") else trimmed


def chunk_parent_child(
    tokenizer: Tokenizer,
    content: str,
    split_by_character: str | None = None,
    split_by_character_only: bool = False,
    chunk_overlap_token_size: int = 64,
    chunk_token_size: int = 512,
    *,
    context: ChunkingContext | None = None,
) -> list[dict[str, Any]]:
    """Chunk ``content`` into <=``chunk_token_size`` children with parent context."""
    del split_by_character, split_by_character_only, context
    if not content or not content.strip():
        return []

    parent_max_tokens = int(os.environ.get("PARENT_CHUNK_SIZE", "4000"))
    parent_max_tokens = max(parent_max_tokens, chunk_token_size)
    max_prefix_tokens = min(128, max(16, chunk_token_size // 4))

    parents = _extract_parent_sections(tokenizer, content, parent_max_tokens)
    results: list[dict[str, Any]] = []
    order = 0

    for breadcrumb, parent_body in parents:
        prefix = _build_parent_prefix(tokenizer, breadcrumb, parent_body, max_prefix_tokens)
        prefix_tokens = _token_len(tokenizer, prefix + "\n") if prefix else 0
        body_budget = max(32, chunk_token_size - prefix_tokens)
        safe_overlap = min(max(0, chunk_overlap_token_size), body_budget - 1)

        raw_children = _recursive_split(tokenizer, parent_body, body_budget)
        children = _apply_overlap(tokenizer, raw_children, body_budget, safe_overlap)

        for child in children:
            full_text = f"{prefix}\n{child}".strip() if prefix else child.strip()
            if not full_text:
                continue
            tok_count = _token_len(tokenizer, full_text)
            if tok_count > chunk_token_size:
                # Guard against BPE merge boundary drift exceeding chunk_token_size.
                for sub in _split_text_by_token_limit(tokenizer, full_text, chunk_token_size):
                    sub_stripped = sub.strip()
                    if sub_stripped:
                        results.append(
                            {
                                "tokens": _token_len(tokenizer, sub_stripped),
                                "content": sub_stripped,
                                "chunk_order_index": order,
                            }
                        )
                        order += 1
            else:
                results.append(
                    {
                        "tokens": tok_count,
                        "content": full_text,
                        "chunk_order_index": order,
                    }
                )
                order += 1

    return results
