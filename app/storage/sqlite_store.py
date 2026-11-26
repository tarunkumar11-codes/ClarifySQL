"""SQLite glossary and user-feedback storage isolated from shop.db."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

DEFAULT_META_DB_PATH = Path("data/clarifysql_meta.db")

_META_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS glossary (
    term TEXT PRIMARY KEY,
    meaning TEXT NOT NULL,
    sql_hint TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    rewritten_question TEXT NOT NULL DEFAULT '',
    chosen_option TEXT NOT NULL DEFAULT '',
    sql_executed TEXT NOT NULL DEFAULT '',
    rating INTEGER NOT NULL CHECK (rating IN (-1, 1)),
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""

DEFAULT_GLOSSARY_TERMS: tuple[tuple[str, str, str], ...] = (
    (
        "gmv",
        "Gross Merchandise Value (total order value before discounts)",
        "SUM(orders.gross_amount)",
    ),
    (
        "net revenue",
        "Net sales after discount for fulfilled (completed/delivered) orders",
        "SUM(orders.net_amount) WHERE orders.status IN ('completed', 'delivered')",
    ),
    (
        "aov",
        "Average Order Value based on net order amount",
        "AVG(orders.net_amount)",
    ),
    (
        "fy",
        "Indian Fiscal Year running from April 1 to March 31",
        "orders.order_date BETWEEN 'YYYY-04-01' AND 'YYYY+1-03-31'",
    ),
    (
        "rto",
        "Returned orders / Return to Origin",
        "orders.status = 'returned' (or returns table)",
    ),
    (
        "munafa",
        "Gross profit (item line total minus product cost price * quantity)",
        "SUM(order_items.line_total - products.cost_price * order_items.quantity)",
    ),
    (
        "bikri",
        "Total sales revenue from orders",
        "SUM(orders.net_amount) or SUM(orders.gross_amount)",
    ),
)


class GlossaryEntry(BaseModel):
    """One business-term mapping stored in the glossary table."""

    term: str
    meaning: str
    sql_hint: str = ""
    updated_at: str = ""


class FeedbackEntry(BaseModel):
    """One stored user feedback record."""

    feedback_id: int
    question: str
    rewritten_question: str = ""
    chosen_option: str = ""
    sql_executed: str = ""
    rating: int
    comment: str = ""
    created_at: str = ""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MetadataStore:
    """SQLite persistence for business glossary terms and user feedback."""

    def __init__(
        self,
        db_path: str | Path = DEFAULT_META_DB_PATH,
        *,
        seed_defaults: bool = True,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_META_SCHEMA_SQL)
        if seed_defaults:
            self.seed_default_glossary()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def seed_default_glossary(self) -> None:
        """Populate default Indian e-commerce glossary terms if table is empty."""
        now = _utc_now_iso()
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM glossary").fetchone()[0]
            if count == 0:
                conn.executemany(
                    "INSERT INTO glossary (term, meaning, sql_hint, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    [(t.lower(), m, h, now) for t, m, h in DEFAULT_GLOSSARY_TERMS],
                )
                conn.commit()

    def upsert_term(self, term: str, meaning: str, sql_hint: str = "") -> None:
        """Insert or update a glossary entry."""
        clean_term = term.strip().lower()
        if not clean_term:
            raise ValueError("Glossary term cannot be empty.")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO glossary (term, meaning, sql_hint, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(term) DO UPDATE SET
                    meaning = excluded.meaning,
                    sql_hint = excluded.sql_hint,
                    updated_at = excluded.updated_at
                """,
                (clean_term, meaning.strip(), sql_hint.strip(), _utc_now_iso()),
            )
            conn.commit()

    def list_terms(self) -> list[GlossaryEntry]:
        """Return all glossary entries sorted alphabetically."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT term, meaning, sql_hint, updated_at FROM glossary ORDER BY term"
            ).fetchall()
        return [GlossaryEntry(**dict(r)) for r in rows]

    def lookup_terms(self, text: str) -> list[GlossaryEntry]:
        """Return glossary entries whose term appears in ``text``."""
        lowered = text.lower()
        matches: list[GlossaryEntry] = []
        for entry in self.list_terms():
            pattern = rf"\b{re.escape(entry.term)}\b"
            if re.search(pattern, lowered):
                matches.append(entry)
        return matches

    def save_feedback(
        self,
        *,
        question: str,
        rating: int,
        rewritten_question: str = "",
        chosen_option: str = "",
        sql_executed: str = "",
        comment: str = "",
    ) -> int:
        """Persist a helpful (+1) or unhelpful (-1) user rating."""
        if rating not in (-1, 1):
            raise ValueError("rating must be 1 or -1.")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO feedback (
                    question, rewritten_question, chosen_option,
                    sql_executed, rating, comment, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    question.strip(),
                    rewritten_question.strip(),
                    chosen_option.strip(),
                    sql_executed.strip(),
                    rating,
                    comment.strip(),
                    _utc_now_iso(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def list_feedback(self, limit: int = 20) -> list[FeedbackEntry]:
        """Return the most recent feedback records."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM feedback ORDER BY feedback_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [FeedbackEntry(**dict(r)) for r in rows]

    def feedback_stats(self) -> dict[str, int]:
        """Return total, positive, and negative feedback counts."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN rating = 1 THEN 1 ELSE 0 END), 0) AS positive,
                    COALESCE(SUM(CASE WHEN rating = -1 THEN 1 ELSE 0 END), 0) AS negative
                FROM feedback
                """
            ).fetchone()
        return {
            "total": int(row["total"]),
            "positive": int(row["positive"]),
            "negative": int(row["negative"]),
        }
