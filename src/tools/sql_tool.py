from functools import lru_cache

import sqlglot
from langchain_core.tools import tool
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlglot import exp

from src.config import settings

TABLE = "facts"
MAX_ROWS = 50
TIMEOUT_MS = 5000

# Everything not listed is refused. Some PostgreSQL functions read files
# (pg_read_file) or run SQL given as text (query_to_xml), which a check of the
# tables in the query cannot see. And, Or, Case and If are functions to sqlglot.
ALLOWED_FUNCTIONS = (
	exp.And, exp.Or, exp.Case, exp.If, exp.Cast, exp.Coalesce, exp.Nullif,
	exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.GroupConcat,
	exp.Abs, exp.Round, exp.Lower, exp.Upper, exp.Length, exp.Trim,
	exp.Substring, exp.Concat, exp.Extract, exp.Exists,
)


class UnsafeQuery(ValueError):
	"""Raised when a query is not a single SELECT over the facts table."""


@lru_cache(maxsize=1)
def _engine():
	return create_engine(settings.database_url)


def check(sql: str, dialect: str = "postgres") -> str:
	"""Return the query as rewritten by the parser, or raise UnsafeQuery."""
	try:
		statements = sqlglot.parse(sql, read="postgres")
	except sqlglot.errors.SqlglotError as error:
		raise UnsafeQuery("not valid SQL") from error
	if len(statements) != 1 or not isinstance(statements[0], exp.Select):
		raise UnsafeQuery("only a single SELECT is allowed")
	query = statements[0]
	# PostgreSQL allows writes inside a SELECT: WITH x AS (DELETE ... RETURNING *).
	if query.find(exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Into, exp.Lock):
		raise UnsafeQuery("the query must only read")
	tables = list(query.find_all(exp.Table))
	if not tables or any(
		t.name.lower() != TABLE or t.db.lower() not in ("", "public") or t.catalog
		for t in tables
	):
		raise UnsafeQuery(f"only the {TABLE} table can be read")
	for function in query.find_all(exp.Func):
		if not isinstance(function, ALLOWED_FUNCTIONS):
			name = function.name if isinstance(function, exp.Anonymous) else function.sql_name()
			raise UnsafeQuery(f"function not allowed: {name.lower()}")
	return query.sql(dialect=dialect)


@tool
def sql_query(sql: str) -> list:
	"""Run a read-only SQL query against the `facts` table.
	Schema: facts(id INT, entity TEXT, attribute TEXT, value TEXT, source TEXT,
	updated_at TIMESTAMP). Only SELECT statements over the `facts` table are allowed."""
	engine = _engine()
	is_postgres = engine.dialect.name == "postgresql"
	try:
		safe = check(sql, "postgres" if is_postgres else engine.dialect.name)
		with engine.connect() as conn:
			if is_postgres:
				# A second layer behind the parser: the database refuses writes too.
				conn.execute(text("SET TRANSACTION READ ONLY"))
				conn.execute(text(f"SET LOCAL statement_timeout = {TIMEOUT_MS}"))
			# A colon inside a value must not be read as a bind parameter.
			result = conn.execute(text(safe.replace(":", "\\:")))
			return [dict(r) for r in result.mappings().fetchmany(MAX_ROWS)]
	except UnsafeQuery as error:
		return [{"error": str(error)}]
	except SQLAlchemyError as error:
		return [{"error": f"query failed: {type(error).__name__}"}]
