# Agentic Research Assistant

Production-grade multi-agent research system built on **LangGraph**.
A Planner / Worker / Critic loop with RAG, SQL, and web-search tools, optional
Langfuse observability, and a Ragas eval suite.

Run locally with Docker Compose (see Quickstart). Optional Langfuse tracing when `LANGFUSE_*` keys are set.

> **Version 2 of this project is [CiteWright](https://github.com/ssk525/Citewright).** It adds hybrid
> search, checks every claim against the passage it cites, and has measured results. This repo is kept
> as version 1.

## What it does

Given any research question over the indexed corpus, it:

1. **Plans** sub-questions and routes each to the right tool.
2. **Executes** with RAG (ChromaDB + Cohere Rerank), SQL (Postgres), or web (Tavily).
3. **Critiques** the draft against a faithfulness / citation / completeness rubric and loops up to 3x if quality is low.

## Architecture

```mermaid
flowchart TD
	U["User query"] --> P["Planner Agent<br>decomposes into sub-questions"]
	P --> W["Worker Agent<br>executes plan with tools"]
	W --> T1["rag_search<br>(ChromaDB + Cohere Rerank)"]
	W --> T2["sql_query<br>(text-to-SQL over Postgres facts)"]
	W --> T3["web_search<br>(Tavily)"]
	T1 --> W
	T2 --> W
	T3 --> W
	W --> C["Critic Agent<br>scores against rubric"]
	C -->|score < 0.8 and iter < 3| W
	C -->|approved or 3 iters| O["Final briefing<br>with inline citations"]
	O --> LF["Langfuse trace (optional)"]
```

## Quickstart

```bash
cp .env.example .env          # fill in your API keys
docker compose up --build     # starts Postgres + the Streamlit app
make ingest                   # index data/corpus into ChromaDB
make seed                     # load data/facts.csv into Postgres
# open http://localhost:8501
```

Local (without Docker):

```bash
python -m venv .venv && source .venv/bin/activate
make install
make download    # optional: pull the SR papers in the manifest, ids checked against arXiv titles
make ingest
make seed
make run
```

## SQL guardrails

The SQL comes from a model, so it is treated as untrusted:

- It is parsed with `sqlglot`, and must be one `SELECT` that reads only the `facts` table. Writes,
  locks, `SELECT INTO`, other schemas and functions outside a short allowlist are refused.
- It runs in a read-only PostgreSQL transaction with a 5 second limit, and returns at most 50 rows.

CI runs the attack queries and the read-only transaction against PostgreSQL 16.

If you downloaded the corpus before January 2027, five papers were wrong. Run `make download` again,
delete the PDFs it lists as not in the manifest, delete the `.chroma` folder, then run `make ingest`
and `make seed`.

## Eval results

Run `make eval` to generate scores against the 10-question set in
`evals/eval_set.json`, then paste your actual numbers here:

| Metric | Score |
|---|---|
| Faithfulness | _run `make eval`_ |
| Answer Relevancy | _run `make eval`_ |
| Context Precision | _run `make eval`_ |

## Tech stack

LangGraph - LangChain - OpenAI - Cohere Rerank - ChromaDB - Postgres - Tavily - Langfuse - Ragas - Streamlit - Docker

## Tests

```bash
make test
```

## License

MIT
