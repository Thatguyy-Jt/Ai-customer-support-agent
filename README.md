# AI Customer Support Agent

A portfolio project: a customer support agent for a fictional online store.

## Status

Phases 1 to 4 and 6 (foundation, seed data, read-only tools, the agent loop, and the write workflow). Phase 5, policy search by meaning, comes next. The repository currently contains a FastAPI backend with:

- `GET /health/live`: the process is running
- `GET /health/ready`: the database is reachable
- JSON logs, with a trace ID on every response
- A PostgreSQL database with pgvector, and Alembic migrations
- Tables for users, orders, shipments, policy documents, and support tickets
- A repeatable command that loads fictional demo data
- Three read-only tools: order lookup, ticket lookup, and keyword policy search. Order and ticket lookups return only the signed-in customer's own records.
- A support agent that answers with Claude and these tools, within fixed limits on steps, tokens, and time
- Return eligibility decided by fixed rules in code, not by the model
- Return requests and support tickets that the agent can only prepare. A record is created when the customer confirms it with `POST /actions/{id}/confirm`, which does not involve the model.
- An audit trail of eligibility checks, prepared actions, confirmations, and refusals
- `POST /chat` and `GET /conversations/{id}`, with saved messages, tool calls, usage, and estimated cost

**The agent has not been tested with the real Claude API yet.** Its automated tests use a scripted stand-in for Claude, and the evals in `backend/tests/evals` have not been run.

A submitted return is only a request that waits for review. There is no way to review, approve, or refund one yet. There is no user interface, and the only sign-in is a password-free header for local demos. The planned scope is in [AGENTS.md](AGENTS.md).

## Run it

You need Docker with Compose.

1. Copy `.env.example` to `.env`. Replace the password in all three places, using only letters and digits.
2. Run `docker compose up --build`.
3. Open <http://localhost:8000/docs>.
4. To load the demo data, run `docker compose run --build --rm seed` in another terminal.

Order dates are relative to the day you load the data. Loading it again moves them to the current day, restores the demo rows, and leaves other rows alone. It refuses to run when `APP_ENV` is `production`.

`docker compose down` stops everything and keeps the data.

## Chat with the agent

Chat calls the Claude API, which costs money, and needs your own API key. Messages and order details are sent to Anthropic, so do not enter real personal information.

1. In `.env`, set `ANTHROPIC_API_KEY` and `DEMO_AUTH_ENABLED=true`.
2. Run `docker compose up --build -d` and load the demo data as above.
3. Send a message, in Bash:

   ```bash
   curl -s localhost:8000/chat -H 'Content-Type: application/json' \
     -H 'X-Demo-User: amara.cole@example.com' \
     -d '{"message": "Where is my order ORD-2048?"}'
   ```

To continue a conversation, add the returned `conversation_id` to the body. The other demo customer is `daniel.reyes@example.com`.

If the agent prepares a return or a ticket, the response has a `pending_action`. Nothing is submitted until you confirm it, within 30 minutes:

```bash
curl -s -X POST localhost:8000/actions/ACTION_ID/confirm -H 'X-Demo-User: amara.cole@example.com'
```

Use `cancel` in place of `confirm` to drop it. Answering "yes" in the chat does not submit anything.

Demo sign-in lets anyone who can reach the API act as any user. It is off by default, and the app refuses to start with it on when `APP_ENV` is `production`.

## Develop

You need [uv](https://docs.astral.sh/uv/), which installs the right Python version. From `backend/`:

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy app scripts
uv run pytest -m "not integration"   # no database needed
uv run pytest                        # needs: docker compose up -d db
uv run pytest tests/evals -m evals   # calls Claude and costs money; also needs the database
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
