# AI Customer Support Agent

A portfolio project: a customer support agent for a fictional online store.

## Status

Phase 1 (foundation) only. The repository currently contains a FastAPI backend with:

- `GET /health/live`: the process is running
- `GET /health/ready`: the database is reachable
- JSON logs, with a trace ID on every response
- A PostgreSQL database with pgvector, and Alembic migrations

There is no agent, customer data, sign-in, or user interface yet. The planned scope is in [AGENTS.md](AGENTS.md).

## Run it

You need Docker with Compose.

1. Copy `.env.example` to `.env`. Replace the password in all three places, using only letters and digits.
2. Run `docker compose up --build`.
3. Open <http://localhost:8000/docs>.

`docker compose down` stops everything and keeps the data.

## Develop

You need [uv](https://docs.astral.sh/uv/), which installs the right Python version. From `backend/`:

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest -m "not integration"   # no database needed
uv run pytest                        # needs: docker compose up -d db
```

To run the API outside Docker, start the database with `docker compose up -d db`, then:

```bash
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```
