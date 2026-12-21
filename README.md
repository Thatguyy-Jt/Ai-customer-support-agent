# AI Customer Support Agent

A portfolio project: a customer support agent for a fictional online store.

## Status

Phases 1 to 3 (foundation, seed data, and read-only tools). The repository currently contains a FastAPI backend with:

- `GET /health/live`: the process is running
- `GET /health/ready`: the database is reachable
- JSON logs, with a trace ID on every response
- A PostgreSQL database with pgvector, and Alembic migrations
- Tables for users, orders, shipments, policy documents, and support tickets
- A repeatable command that loads fictional demo data
- Three read-only tools for a future agent: order lookup, ticket lookup, and keyword policy search. Each returns only the given customer's own records.

No API endpoint uses these tools yet, and there is no agent, sign-in, or user interface. The planned scope is in [AGENTS.md](AGENTS.md).

## Run it

You need Docker with Compose.

1. Copy `.env.example` to `.env`. Replace the password in all three places, using only letters and digits.
2. Run `docker compose up --build`.
3. Open <http://localhost:8000/docs>.
4. To load the demo data, run `docker compose run --build --rm seed` in another terminal.

Order dates are relative to the day you load the data. Loading it again moves them to the current day, restores the demo rows, and leaves other rows alone. It refuses to run when `APP_ENV` is `production`.

`docker compose down` stops everything and keeps the data.

## Develop

You need [uv](https://docs.astral.sh/uv/), which installs the right Python version. From `backend/`:

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy app scripts
uv run pytest -m "not integration"   # no database needed
uv run pytest                        # needs: docker compose up -d db
```

To try a tool as a demo user, load the demo data, then run this from `backend/` in Bash:

```bash
uv run python -m scripts.run_tool --as amara.cole@example.com get_order_status '{"order_reference": "ORD-2048"}'
```

This command has no sign-in, so it refuses to run when `APP_ENV` is `production`. Policy search matches words, not meaning, so it can miss synonyms.

To run the API outside Docker, start the database with `docker compose up -d db`, then:

```bash
uv run alembic upgrade head
uv run python -m scripts.seed        # optional; add --as-of YYYY-MM-DD to fix the date
uv run uvicorn app.main:create_app --factory --reload
```
