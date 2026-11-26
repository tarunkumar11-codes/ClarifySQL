"""SQLite persistence for business glossary and user feedback."""

from app.storage.sqlite_store import (
    DEFAULT_META_DB_PATH,
    FeedbackEntry,
    GlossaryEntry,
    MetadataStore,
)

__all__ = [
    "DEFAULT_META_DB_PATH",
    "FeedbackEntry",
    "GlossaryEntry",
    "MetadataStore",
]
