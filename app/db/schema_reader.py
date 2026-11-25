"""SQLAlchemy-based database schema reader with bounded sample values.

Reads table names, column metadata, primary keys, foreign keys, and a few
distinct sample values per column. Sample values are formatted inside explicit
untrusted-data delimiters when serialized for LLM prompts.
"""

from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine


class ColumnInfo(BaseModel):
    """Metadata and sample values for a single database column."""

    name: str
    data_type: str
    nullable: bool = True
    primary_key: bool = False
    sample_values: list[str] = Field(default_factory=list)


class ForeignKeyInfo(BaseModel):
    """Foreign key relationship between two tables."""

    constrained_columns: list[str]
    referred_table: str
    referred_columns: list[str]


class TableSchema(BaseModel):
    """Full schema metadata for one database table."""

    name: str
    columns: list[ColumnInfo]
    foreign_keys: list[ForeignKeyInfo] = Field(default_factory=list)


class DatabaseSchema(BaseModel):
    """Structured representation of all inspected database tables."""

    dialect: str
    tables: list[TableSchema]

    @property
    def table_names(self) -> list[str]:
        """Return all table names in schema order."""
        return [table.name for table in self.tables]

    def to_prompt_text(self) -> str:
        """Render the schema concisely for LLM prompts.

        Sample values come from database rows and are treated as untrusted data,
        so they are isolated inside ``<untrusted_db_samples>`` tags.
        """
        lines: list[str] = [f"Database dialect: {self.dialect}"]
        for table in self.tables:
            lines.append(f"\nTABLE {table.name}:")
            for col in table.columns:
                flags: list[str] = []
                if col.primary_key:
                    flags.append("PK")
                if not col.nullable:
                    flags.append("NOT NULL")
                flag_str = f" [{' '.join(flags)}]" if flags else ""
                sample_str = ""
                if col.sample_values:
                    joined = ", ".join(repr(val) for val in col.sample_values)
                    sample_str = (
                        f" | <untrusted_db_samples>{joined}</untrusted_db_samples>"
                    )
                lines.append(f"  - {col.name}: {col.data_type}{flag_str}{sample_str}")
            for fk in table.foreign_keys:
                src = ", ".join(fk.constrained_columns)
                dst = ", ".join(fk.referred_columns)
                lines.append(f"  - FK ({src}) -> {fk.referred_table}({dst})")
        return "\n".join(lines)


def _sanitize_sample(value: object, max_len: int = 50) -> str:
    """Convert a sample value to a single-line bounded string."""
    text_val = str(value).replace("\r", " ").replace("\n", " ").strip()
    if len(text_val) > max_len:
        return text_val[: max_len - 3] + "..."
    return text_val


def _fetch_sample_values(
    engine: Engine,
    table_name: str,
    column_name: str,
    sample_limit: int,
) -> list[str]:
    """Fetch up to ``sample_limit`` distinct non-null values for one column."""
    if sample_limit <= 0:
        return []
    preparer = engine.dialect.identifier_preparer
    q_table = preparer.quote_identifier(table_name)
    q_col = preparer.quote_identifier(column_name)
    query = text(
        f"SELECT DISTINCT {q_col} FROM {q_table} "
        f"WHERE {q_col} IS NOT NULL LIMIT :limit"
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"limit": sample_limit}).fetchall()
    return [_sanitize_sample(row[0]) for row in rows]


def read_schema(
    db_url: str,
    *,
    sample_limit: int = 3,
    include_tables: list[str] | None = None,
) -> DatabaseSchema:
    """Inspect a database via SQLAlchemy and return structured table schemas.

    Args:
        db_url: SQLAlchemy connection URL (e.g. ``sqlite:///data/shop.db``).
        sample_limit: Maximum distinct non-null samples per column.
        include_tables: Optional allow-list of table names to inspect.

    Returns:
        ``DatabaseSchema`` containing tables, columns, keys, and samples.
    """
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        all_tables = sorted(inspector.get_table_names())
        if include_tables is not None:
            allowed = set(include_tables)
            table_names = [t for t in all_tables if t in allowed]
        else:
            table_names = all_tables

        tables: list[TableSchema] = []
        for table_name in table_names:
            pk_info = inspector.get_pk_constraint(table_name)
            pk_cols = set(pk_info.get("constrained_columns") or [])

            columns: list[ColumnInfo] = []
            for raw_col in inspector.get_columns(table_name):
                col_name = str(raw_col["name"])
                samples = _fetch_sample_values(
                    engine, table_name, col_name, sample_limit
                )
                columns.append(
                    ColumnInfo(
                        name=col_name,
                        data_type=str(raw_col["type"]),
                        nullable=bool(raw_col.get("nullable", True)),
                        primary_key=col_name in pk_cols,
                        sample_values=samples,
                    )
                )

            fks: list[ForeignKeyInfo] = []
            for raw_fk in inspector.get_foreign_keys(table_name):
                fks.append(
                    ForeignKeyInfo(
                        constrained_columns=list(raw_fk.get("constrained_columns") or []),
                        referred_table=str(raw_fk["referred_table"]),
                        referred_columns=list(raw_fk.get("referred_columns") or []),
                    )
                )

            tables.append(
                TableSchema(name=table_name, columns=columns, foreign_keys=fks)
            )

        return DatabaseSchema(dialect=engine.dialect.name, tables=tables)
    finally:
        engine.dispose()
