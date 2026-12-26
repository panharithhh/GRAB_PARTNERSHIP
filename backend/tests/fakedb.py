"""Strict in-memory stand-in for the Supabase client, loaded from db/migrations/*.sql."""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import re
from typing import Any

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations"
ENUM_COLUMNS = {"state", "status", "kind", "sender", "delivery"}

_CREATE_TABLE_RE = re.compile(
    r"create\s+table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?([a-z_][a-z0-9_]*)\s*\(",
    re.IGNORECASE,
)
_ALTER_ADD_COL_RE = re.compile(
    r"alter\s+table\s+(?:public\.)?([a-z_][a-z0-9_]*)\s+add\s+column\s+(?:if\s+not\s+exists\s+)?([^;]+);",
    re.IGNORECASE | re.DOTALL,
)
_ENUM_IN_RE = re.compile(
    r"\b(state|status|kind|sender|delivery)\s+in\s*\(([^)]+)\)",
    re.IGNORECASE | re.DOTALL,
)
_QUOTED_VALUE_RE = re.compile(r"'([^']*)'")
_TABLE_CONSTRAINT_STARTS = ("check", "unique", "primary", "foreign", "constraint")
_SQL_KEYWORDS = {"not", "null", "default", "primary", "key", "unique", "references", "check", "generated"}


@dataclass
class TableSchema:
    name: str
    columns: set[str] = field(default_factory=set)
    not_null_no_default: set[str] = field(default_factory=set)
    enum_checks: dict[str, set[str]] = field(default_factory=dict)


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_quote = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'":
            buf.append(ch)
            if in_quote and i + 1 < len(text) and text[i + 1] == "'":
                buf.append(text[i + 1])
                i += 2
                continue
            in_quote = not in_quote
        elif not in_quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                part = "".join(buf).strip()
                if part:
                    parts.append(part)
                buf = []
                i += 1
                continue
            buf.append(ch)
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _find_matching_paren(sql: str, open_idx: int) -> int:
    depth = 0
    in_quote = False
    i = open_idx
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            if in_quote and i + 1 < len(sql) and sql[i + 1] == "'":
                i += 2
                continue
            in_quote = not in_quote
        elif not in_quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    raise ValueError("Unclosed parenthesis in SQL migration")


def _register_column_def(schema: TableSchema, item: str) -> None:
    stripped = item.strip()
    if not stripped:
        return
    first_word = stripped.split(maxsplit=1)[0].lower()
    if first_word in _TABLE_CONSTRAINT_STARTS:
        for m in _ENUM_IN_RE.finditer(stripped):
            col = m.group(1).lower()
            values = set(_QUOTED_VALUE_RE.findall(m.group(2)))
            if values:
                schema.enum_checks[col] = values
        return

    col_name = first_word
    if col_name in _SQL_KEYWORDS or not re.match(r"^[a-z_][a-z0-9_]*$", col_name):
        return

    schema.columns.add(col_name)
    lower = stripped.lower()
    has_not_null = bool(re.search(r"\bnot\s+null\b|\bprimary\s+key\b", lower))
    has_default = bool(re.search(r"\bdefault\b", lower))
    has_generated = bool(re.search(r"\bgenerated\b", lower))
    if has_not_null and not has_default and not has_generated:
        schema.not_null_no_default.add(col_name)

    for m in _ENUM_IN_RE.finditer(stripped):
        checked_col = m.group(1).lower()
        values = set(_QUOTED_VALUE_RE.findall(m.group(2)))
        if values:
            schema.enum_checks[checked_col] = values


@lru_cache
def load_schema() -> dict[str, TableSchema]:
    """Parse tables, columns, NOT NULL defaults, and enum checks from db/migrations/*.sql."""
    schemas: dict[str, TableSchema] = {}
    for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
        sql = _strip_comments(sql_file.read_text(encoding="utf-8"))

        for match in _CREATE_TABLE_RE.finditer(sql):
            table_name = match.group(1).lower()
            open_idx = match.end() - 1
            close_idx = _find_matching_paren(sql, open_idx)
            body = sql[open_idx + 1 : close_idx]
            schema = schemas.setdefault(table_name, TableSchema(name=table_name))
            for item in _split_top_level_commas(body):
                _register_column_def(schema, item)

        for match in _ALTER_ADD_COL_RE.finditer(sql):
            table_name = match.group(1).lower()
            col_def = match.group(2).strip()
            schema = schemas.get(table_name)
            if schema is not None:
                _register_column_def(schema, col_def)

    return schemas


def get_table_schema(table: str) -> TableSchema:
    schemas = load_schema()
    if table not in schemas:
        raise ValueError(f"Unknown table: {table}")
    return schemas[table]


def parse_select_columns(table: str, columns: str) -> list[str] | None:
    """Return list of selected columns, or None for '*'."""
    schema = get_table_schema(table)
    raw = (columns or "*").strip()
    if raw == "*":
        return None
    selected = [c.strip() for c in raw.split(",") if c.strip()]
    for col in selected:
        base = col.split("->>", 1)[0].split("->", 1)[0]
        if base not in schema.columns:
            raise ValueError(f"Unknown column '{col}' in select on table '{table}'")
    return selected


def validate_column(table: str, column: str) -> str:
    """Validate a filter/order column name (supporting JSON path col->>key). Returns base name."""
    schema = get_table_schema(table)
    base = column.split("->>", 1)[0].split("->", 1)[0]
    if base not in schema.columns:
        raise ValueError(f"Unknown column '{column}' on table '{table}'")
    return base


def validate_write_row(table: str, row: dict[str, Any], *, is_insert: bool) -> None:
    """Validate column names, enum checks, and NOT NULL (no default) requirements."""
    schema = get_table_schema(table)
    for col in row:
        if col not in schema.columns:
            raise ValueError(f"Unknown column '{col}' in write on table '{table}'")
    for col, allowed in schema.enum_checks.items():
        if col in row and row[col] is not None and row[col] not in allowed:
            raise ValueError(
                f"Invalid value {row[col]!r} for '{table}.{col}' (allowed: {sorted(allowed)})"
            )
    if is_insert:
        missing = sorted(
            col for col in schema.not_null_no_default if col not in row or row[col] is None
        )
        if missing:
            raise ValueError(f"Missing NOT NULL column(s) on insert into '{table}': {missing}")


def project_row(row: dict[str, Any], selected_cols: list[str] | None) -> dict[str, Any]:
    if selected_cols is None:
        return dict(row)
    return {col: row.get(col) for col in selected_cols}


def _json_path_get(row: dict[str, Any], column: str) -> Any:
    if "->>" in column:
        col, key = column.split("->>", 1)
        obj = row.get(col)
        return obj.get(key) if isinstance(obj, dict) else None
    return row.get(column)


class Query:
    def __init__(self, table_name: str, rows: list[dict[str, Any]]):
        self.table_name = table_name
        get_table_schema(table_name)
        self.all = rows
        self.tests: list = []
        self.op = "select"
        self.value: dict[str, Any] | None = None
        self.selected_cols: list[str] | None = None
        self.sort: list[tuple[str, bool]] = []
        self.count: int | None = None
        self.unique: str | None = None
        self.ignore_duplicates = False

    def select(self, columns: str = "*"):
        self.selected_cols = parse_select_columns(self.table_name, columns)
        return self

    def insert(self, row: dict[str, Any]):
        self.op, self.value = "insert", row
        return self

    def update(self, row: dict[str, Any]):
        self.op, self.value = "update", row
        return self

    def upsert(self, row: dict[str, Any], on_conflict: str, ignore_duplicates: bool = False):
        validate_column(self.table_name, on_conflict)
        self.op, self.value, self.unique, self.ignore_duplicates = "upsert", row, on_conflict, ignore_duplicates
        return self

    def _where(self, column: str, test):
        validate_column(self.table_name, column)
        self.tests.append(test)
        return self

    def eq(self, k: str, v: Any):
        return self._where(k, lambda r: _json_path_get(r, k) == v)

    def in_(self, k: str, v):
        return self._where(k, lambda r: _json_path_get(r, k) in v)

    def lt(self, k: str, v: Any):
        return self._where(k, lambda r: _json_path_get(r, k) is not None and _json_path_get(r, k) < v)

    def lte(self, k: str, v: Any):
        return self._where(k, lambda r: _json_path_get(r, k) is not None and _json_path_get(r, k) <= v)

    def gte(self, k: str, v: Any):
        return self._where(k, lambda r: _json_path_get(r, k) is not None and _json_path_get(r, k) >= v)

    def is_(self, k: str, _null: str):
        return self._where(k, lambda r: _json_path_get(r, k) is None)

    def filter(self, k: str, op: str, v: Any):
        if op == "eq":
            return self.eq(k, v)
        if op == "is" and v == "null":
            return self.is_(k, v)
        raise ValueError(f"Unsupported filter op: {op}")

    def order(self, k: str, desc: bool = False):
        validate_column(self.table_name, k)
        self.sort.append((k, desc))
        return self

    def limit(self, n: int):
        self.count = n
        return self

    def execute(self):
        if self.op == "insert":
            assert self.value is not None
            validate_write_row(self.table_name, self.value, is_insert=True)
            row = {"id": len(self.all) + 1, **self.value} if "id" not in self.value and "id" in get_table_schema(self.table_name).columns else dict(self.value)
            self.all.append(row)
            found = [row]
        elif self.op == "upsert":
            assert self.value is not None and self.unique is not None
            existing = next((r for r in self.all if r.get(self.unique) == self.value.get(self.unique)), None)
            if existing is not None:
                if self.ignore_duplicates:
                    found = []
                else:
                    validate_write_row(self.table_name, self.value, is_insert=False)
                    existing.update(self.value)
                    found = [existing]
            else:
                validate_write_row(self.table_name, self.value, is_insert=True)
                row = {"id": len(self.all) + 1, **self.value} if "id" not in self.value and "id" in get_table_schema(self.table_name).columns else dict(self.value)
                self.all.append(row)
                found = [row]
        else:
            found = [r for r in self.all if all(t(r) for t in self.tests)]
            if self.op == "update":
                assert self.value is not None
                validate_write_row(self.table_name, self.value, is_insert=False)
                for r in found:
                    r.update(self.value)
        for k, desc in reversed(self.sort):
            found = sorted(found, key=lambda r: r.get(k) or "", reverse=desc)
        sliced = found[: self.count] if self.count is not None else found
        data = [project_row(r, self.selected_cols) for r in sliced]
        return type("Result", (), {"data": data})()


class FakeDB:
    def __init__(self, **tables):
        for name in tables:
            get_table_schema(name)
        self.tables = tables

    def table(self, name: str):
        get_table_schema(name)
        return Query(name, self.tables.setdefault(name, []))
