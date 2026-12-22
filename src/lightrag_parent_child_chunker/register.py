"""Import-cheap registration for the parent_child LightRAG chunker."""

from lightrag.chunker.registry import ChunkerSpec, register_chunker


def register() -> None:
    """Register the parent_child chunker without importing its implementation."""
    register_chunker(
        ChunkerSpec(
            name="parent_child",
            impl="lightrag_parent_child_chunker.chunker:chunk_parent_child",
            version="0.1.0",
            description="4000-token parent-aware recursive 512-token child chunker",
            executor_safe=True,
            accepts_context=True,
        )
    )
