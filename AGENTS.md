# AGENTS.md

LightRAG `parent_child` chunker plugin: splits documents into heading-aware parent sections (<=4000 tokens) and recursively splits each parent into child chunks (<=512 tokens) prefixed with a parent-context breadcrumb (`[Parent: Operations > Backups]` or `[Context: first line]` for headless text). Registered to LightRAG through the `lightrag.chunkers` entry point.

## Project facts

- Language: Python (requires >=3.11)
- Layout: `src/` layout; package `lightrag_parent_child_chunker` under `src/`
- Build: setuptools (`pyproject.toml`, no Makefile, no CI config in repo)
- Dependency: `lightrag-hku>=1.5.8` — **not vendored here**. The LSP import errors for `lightrag.chunker.registry` / `lightrag.utils` are expected in this checkout; the host LightRAG environment must be installed to run/import.
- Plugin entry point: `[project.entry-points."lightrag.chunkers"] parent_child = "lightrag_parent_child_chunker.register:register"` (pyproject.toml:14-15)

## Essential commands

```sh
# Install this plugin into an environment that already has lightrag-hku
python -m pip install .

# Run tests (requires lightrag-hku + pytest installed in the environment)
python -m pytest -q

# Exercise directly (example from README)
python -c "
from lightrag.utils import TiktokenTokenizer
from lightrag_parent_child_chunker.chunker import chunk_parent_child
text = "# Operations\n## Backups\nKeep a weekly copy offsite."
chunks = chunk_parent_child(TiktokenTokenizer(), text)
for chunk in chunks:
    print(chunk["chunk_order_index"], chunk["tokens"], chunk["content"])
"
```

No `make`, `tox`, `nox`, or pre-commit config found. No test/lint CI workflows in the repo.

## Architecture & control flow

Entry point `register()` (src/lightrag_parent_child_chunker/register.py:6) is import-cheap: it registers a `ChunkerSpec` whose `impl` is the lazy string `"lightrag_parent_child_chunker.chunker:chunk_parent_child"`. It does **not** import `chunker`, so importing `register` never pulls in LightRAG.

Host calls `chunk_parent_child` (chunker.py:201) with the LightRAG chunker protocol signature:
`(tokenizer, content, split_by_character=None, split_by_character_only=False, chunk_overlap_token_size=64, chunk_token_size=512, *, context=None) -> list[dict[str, Any]]`. Each result dict has `tokens`, `content`, `chunk_order_index` (zero-based, document order).

Pipeline per call:
1. `parent_max_tokens = max(int(os.environ.get("PARENT_CHUNK_SIZE", "4000")), chunk_token_size)` — env override, floored at child size.
2. `_extract_parent_sections` (chunker.py:124): walks lines; Markdown headings (`^(#{1,6})\s+(.+?)\s*$`) push/pop a level stack to build breadcrumbs (`" > ".join(titles)`). Each section becomes `(breadcrumb, body)`; bodies over the parent limit are recursively split. Heading-less content yields a single section with breadcrumb `""`.
3. `_build_parent_prefix` (chunker.py:173): `[Parent: <breadcrumb>]` or `[Context: <first nonempty line>]`, truncated to `max_prefix_tokens = min(128, max(16, chunk_token_size // 4))`; returns `""` when `max_prefix_tokens <= 8`.
4. `_recursive_split` (chunker.py:54): splits body by separators `("\n\n", "\n", ". ", "? ", "! ", " ", "")`, preferring coarse boundaries; falls back to `tokenizer.split_by_token_limit` when separators are exhausted.
5. `_apply_overlap` (chunker.py:100): prepends up to `overlap_tokens` from the previous piece's tail when the merged piece fits; `safe_overlap = min(max(0, chunk_overlap_token_size), body_budget - 1)`.
6. Final guard: if BPE merge drift pushes a chunk over `chunk_token_size`, re-split via `_split_text_by_token_limit`.
7. `split_by_character`, `split_by_character_only`, and `context` are explicitly `del`ed — unused, kept for protocol compatibility.

Key env var: `PARENT_CHUNK_SIZE` (default 4000). Read at call time, not import time.

## Naming conventions & style

- Modules/functions: `snake_output`. Private helpers prefixed with `_` (`_recursive_split`, `_apply_overlap`, etc.); only `chunk_parent_child` and `register` are public.
- Package/__init__: docstring only.
- Type hints: `from __future__ import annotations` everywhere; LightRAG types imported only under `TYPE_CHECKING` (runtime type objects come from the host).
- Dict result keys are string literals: `"tokens"`, `"content"`, `"chunk_order_index"`.
- Module docstrings are one-line summaries (`"""..."""`).
- `re` module-level compiled constants: `_HEADING_RE`, `_DEFAULT_SEPARATORS`.

## Testing approach

- Framework: pytest (`tests/test_chunker.py`).
- Tests import `TiktokenTokenizer` from `lightrag.utils` and both public and private chunker functions directly.
- Style: `test_*` functions, plain `assert` statements, annotated signatures, no fixtures, no parametrize, no classes.
- Tests cover: empty/whitespace content, heading breadcrumbs, long-heading truncation, no-separator fallback, overlap via `chunk_overlap_token_size`, `chunk_order_index` contiguity, and `tokens <= chunk_token_size`.
- To add tests: follow the same module-level `test_` function style; construct `TiktokenTokenizer()` per test.

## Gotchas / non-obvious details

1. **`lightrag-hku` is not installed in this checkout.** Import/LSP errors for `lightrag.*` are expected; do not "fix" them by stubbing LightRAG. Verify behavior by installing into a real LightRAG environment and running pytest.
2. **`register()` is deliberately import-cheap** — never import `chunker` inside `register.py`; the host resolves `impl` lazily.
3. **`PARENT_CHUNK_SIZE` is read per call from `os.environ`** — changing it between calls in the same process takes effect immediately.
4. **Overlap is a request, not a guarantee**: `safe_overlap` is capped at `body_budget - 1`, and `_apply_overlap` skips merging when the merged text would exceed the budget.
5. **Chunk size guard**: a final BPE-drift check can split an already-assembled chunk further; each emitted chunk's `tokens` includes the parent prefix.
6. **Empty input returns `[]`** (not `[""]`); whitespace-only content also returns `[]`.
7. **Heading breadcrumbs use a level stack**: a heading at level N pops all stack entries at level >= N, so `##` under `#` nests, and `##` after `##` replaces (siblings).
8. **`chunk_parent_child` ignores `split_by_character`, `split_by_character_only`, and `context`** — do not add behavior for them without checking LightRAG's chunker protocol first.

## When in doubt

Read `chunker.py` top-to-bottom (~260 lines, small module), then `register.py`, then `tests/test_chunker.py` for expected call shapes. `pyproject.toml` is the single source of truth for packaging and the entry point name.
