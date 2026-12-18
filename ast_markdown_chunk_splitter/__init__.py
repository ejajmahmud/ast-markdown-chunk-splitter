"""AST & Markdown Chunk Splitter with breadcrumbs and overlap deduplication."""
from .core import (
    DocumentChunk,
    SplitConfig,
    SplitterError,
    split_document,
    split_markdown,
    split_python,
)

__version__ = "0.1.0"
__all__ = [
    "DocumentChunk",
    "SplitConfig",
    "SplitterError",
    "split_document",
    "split_markdown",
    "split_python",
]
