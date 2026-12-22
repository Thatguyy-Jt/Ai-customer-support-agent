# AI Customer Support Agent

A portfolio project: a customer support agent for a fictional online store.

## Status

Phases 1 to 4, 6, and 7 (foundation, seed data, read-only tools, the agent loop, the write workflow, and the chat page with sign-in). Phase 5, policy search by meaning, comes next. The repository contains a Next.js chat page and a FastAPI backend with:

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
- `POST /chat`, `GET /conversations`, and `GET /conversations/{id}`, with saved messages, tool calls, usage, and estimated cost
- Sign-in with [Clerk](https://clerk.com/). The backend verifies every session token itself and works out the customer from it.

The page shows the chat, past conversations, and a card to confirm or cancel what the agent prepared.

**The agent has not been tested with the real Claude API yet.** Its automated tests use a scripted stand-in for Claude, and the evals in `backend/tests/evals` have not been run. Sign-in is tested with tokens signed by a test key; it has not been tried with a real Clerk application yet.

A submitted return is only a request that waits for review. There is no way to review, approve, or refund one yet. Policy answers name their source in the text, but the page does not list sources separately yet. The planned scope is in [AGENTS.md](AGENTS.md).

## Run it

You need Docker with Compose.

1. Copy `.env.example` to `.env`. Replace the password in all three places, using only letters and digits.
2. Run `docker compose up --build`.
3. Open <http://localhost:8000/docs>. This runs the backend only.
4. To load the demo data, run `docker compose run --build --rm seed` in another terminal.

Order dates are relative to the day you load the data. Loading it again moves them to the current day, restores the demo rows, and leaves other rows alone. It refuses to run when `APP_ENV` is `production`.

`docker compose down` stops everything and keeps the data.

## Set up sign-in

You need a Clerk account, Node.js 24, and [pnpm](https://pnpm.io/) 9.

1. In the Clerk dashboard, create an application with email sign-in and email codes, and restrict sign-ups.
2. Create two users: `amara.cole+clerk_test@example.com` and `daniel.reyes+clerk_test@example.com`.
3. In `.env`, set `CLERK_ISSUER` to the Frontend API URL from the dashboard.
4. Copy `frontend/.env.example` to `frontend/.env.local` and fill in the two keys.
5. With the database running and the demo data loaded, link each user to a demo customer. The IDs are in the dashboard. From `backend/`:

   ```bash
   uv run python -m scripts.link_user --email amara.cole@example.com --clerk-id user_...
   uv run python -m scripts.link_user --email daniel.reyes@example.com --clerk-id user_...
   ```

A signed-in user without a link sees no data. Loading the demo data again keeps the links.

**Use the `+clerk_test` addresses only on your own computer.** They always accept the code `424242`, so anyone who can reach the site could sign in with them.

## Chat

Start one of these:

- **With Claude.** This costs money and needs your own API key. Messages and order details are sent to Anthropic, so do not enter real personal information. Set `ANTHROPIC_API_KEY` in `.env`, then run `docker compose up --build -d`.
- **With a free test script.** From `backend/`, run `docker compose stop api`, then `uv run python -m scripts.serve_scripted`. It answers a few phrases by keyword, using the real data, rules, and confirmation. Every reply is labelled as a test script. It shows that the page works, not how well the agent does.

Then, from `frontend/`:

```bash
pnpm install
pnpm dev
```

Open <http://localhost:3000>. If the agent prepares a return or a ticket, a card appears. Nothing is submitted until you press Confirm, within 30 minutes. Answering "yes" in the chat does not submit anything.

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

From `frontend/`:

```bash
pnpm typecheck
pnpm lint
pnpm test
pnpm build                           # needs a Clerk publishable key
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
