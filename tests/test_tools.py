import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from src.agents import worker
from src.agents.state import Plan, SubQuestion
from src.config import settings
from src.tools import sql_tool
from src.tools.sql_tool import UnsafeQuery, check, sql_query

ATTACKS = [
	"DROP TABLE facts",
	"DELETE FROM facts",
	"SELECT 1",
	"SELECT * FROM users",
	"not sql at all",
	"",
	# These passed the old check, which only looked for the word "facts".
	"SELECT * FROM users WHERE 'facts' = 'facts'",
	"SELECT * FROM users -- facts",
	"SELECT * FROM facts_backup",
	"SELECT * FROM facts; DROP TABLE facts",
	"SELECT entity FROM facts UNION SELECT name FROM users",
	"SELECT (SELECT name FROM users) FROM facts",
	"SELECT * FROM private.facts",
	# PostgreSQL can write, lock, read files and run text as SQL inside a SELECT.
	"WITH facts AS (DELETE FROM facts RETURNING *) SELECT * FROM facts",
	"SELECT * INTO copy FROM facts",
	"SELECT * FROM facts FOR UPDATE",
	"SELECT pg_read_file('/etc/passwd') FROM facts",
	"SELECT query_to_xml('select * from users', true, true, '') FROM facts",
	"SELECT pg_sleep(60) FROM facts",
	"SELECT * FROM facts, generate_series(1, 1000000000)",
]


@pytest.mark.parametrize("sql", ATTACKS)
def test_unsafe_sql_is_refused(sql):
	with pytest.raises(UnsafeQuery):
		check(sql)


@pytest.mark.parametrize(
	"sql",
	[
		"SELECT * FROM facts",
		"select value from public.facts where entity ilike '%swinir%' and attribute = 'year_published';",
		"SELECT COUNT(DISTINCT entity) FROM facts WHERE CAST(value AS INT) >= 2018 OR value = '1'",
		"SELECT entity FROM facts WHERE value = (SELECT MAX(value) FROM facts) ORDER BY 1 LIMIT 3",
	],
)
def test_ordinary_questions_are_allowed(sql):
	assert check(sql)


@pytest.fixture
def database(monkeypatch):
	engine = create_engine(
		"sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
	)
	with engine.begin() as conn:
		conn.execute(text("CREATE TABLE facts (entity TEXT, value TEXT)"))
		conn.execute(text("CREATE TABLE users (name TEXT)"))
		conn.execute(text("INSERT INTO users VALUES ('secret')"))
		for i in range(60):
			conn.execute(text("INSERT INTO facts VALUES (:e, :v)"), {"e": f"P{i}", "v": "a :b"})
	monkeypatch.setattr(sql_tool, "_engine", lambda: engine)


def test_queries_run_and_rows_are_capped(database):
	assert sql_query.invoke({"sql": "SELECT entity FROM facts WHERE entity = 'P7'"}) == [{"entity": "P7"}]
	assert len(sql_query.invoke({"sql": "SELECT * FROM facts"})) == sql_tool.MAX_ROWS
	# The colon is part of the value, not a bind parameter.
	assert len(sql_query.invoke({"sql": "SELECT * FROM facts WHERE value = 'a :b' LIMIT 1"})) == 1


def test_other_tables_cannot_be_read(database):
	result = sql_query.invoke({"sql": "SELECT * FROM users WHERE 'facts' = 'facts'"})
	assert "error" in result[0] and "secret" not in str(result)


def test_a_failed_query_is_an_error_not_a_crash(database):
	assert "error" in sql_query.invoke({"sql": "SELECT no_such_column FROM facts"})[0]


def test_tool_errors_never_become_evidence(monkeypatch):
	class Reply:
		content = "draft"

	class FakeLLM:
		def invoke(self, messages):
			return Reply()

	class Broken:
		def invoke(self, args):
			return [{"error": "only the facts table can be read"}]

	monkeypatch.setattr(worker, "_worker_llm", FakeLLM)
	monkeypatch.setattr(worker, "_sql_llm", FakeLLM)
	monkeypatch.setitem(worker._TOOL_MAP, "sql_query", Broken())
	plan = Plan(sub_questions=[SubQuestion(question="q", tool="sql_query", rationale="r")])
	assert worker.worker_node({"question": "q", "plan": plan})["evidence"] == []


@pytest.mark.skipif(
	not settings.database_url.startswith("postgresql"), reason="needs a PostgreSQL database"
)
def test_postgres_seed_and_read_only_transaction(monkeypatch):
	from src.db.seed import seed

	seed()
	seed()  # a second run must not duplicate the rows
	assert sql_query.invoke({"sql": "SELECT COUNT(*) AS n FROM facts"}) == [{"n": 15}]
	rows = sql_query.invoke({"sql": "SELECT source FROM facts WHERE entity ILIKE '%swinir%'"})
	assert {r["source"] for r in rows} == {"arxiv:2108.10257"}
	# Skip the parser on purpose: the database itself must refuse the write.
	monkeypatch.setattr(sql_tool, "check", lambda sql, dialect: sql)
	assert "error" in sql_query.invoke({"sql": "DELETE FROM facts"})[0]
	monkeypatch.undo()
	assert sql_query.invoke({"sql": "SELECT COUNT(*) AS n FROM facts"}) == [{"n": 15}]
