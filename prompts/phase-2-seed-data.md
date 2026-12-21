# Phase 2: Seed Data

Status: approved 2026-12-21

## Goal

Create the first business tables and a repeatable script that fills them with fictional customers, orders, shipments, policies, and tickets. The data must cover the situations later phases need to demonstrate: ownership, delivery status, return eligibility, and policy versions.

Done when (AGENTS.md, Section 22): a repeatable seed script creates the demo data.

### Not in this phase

- API endpoints, services, repositories, and tools (Phase 3)
- `conversations`, `messages`, `tool_calls` (Phase 4)
- Embeddings and vector search (Phase 5)
- Eligibility logic, `return_requests`, `audit_events` (Phase 6)
- Linking demo users to Clerk test accounts (Phase 7)

## Skills Read

None. No project skills exist, and this phase makes no Claude API calls.

## Existing Code Inspected

| File | Relevance |
| --- | --- |
| `backend/app/models/base.py` | Declarative base with constraint naming. No models exist yet. |
| `backend/app/db.py` | Async engine and session factory, reused by the seed script. |
| `backend/app/config.py` | Settings, including `APP_ENV`. No new settings are needed. |
| `backend/migrations/env.py` | Imports only `Base`, so it must also import the models. |
| `backend/migrations/versions/0001_enable_pgvector.py` | The only migration. |
| `backend/tests/integration/test_database.py` | Owns the `support_test` fixture, which the new tests also need. |
| `backend/Dockerfile`, `backend/.dockerignore`, `compose.yaml` | The image does not contain `scripts/`. |

## Decisions / Assumptions

Decisions 1 to 4 go beyond, or fill gaps in, AGENTS.md. Please check these first.

1. **Policy text goes in `document_chunks` now, without the `embedding` column.** The `documents` fields in AGENTS.md have no body text, and Phase 3 needs text for keyword search. Each policy section becomes one row. Phase 5 adds the column once the embedding model and its dimensions are chosen, and may split long sections further.
2. **Tickets get a readable `reference`, such as `TCK-1001`.** AGENTS.md lists only `id`, but customers will need to read and type it. Phase 6 will generate references for new tickets.
3. **Shipments get a `delivered_at` time**, because the seeded return policy counts from delivery.
4. **Order dates are relative to the day the script runs.** With fixed dates, every order would eventually fall outside the return window. `--as-of YYYY-MM-DD` sets the day explicitly, and the same day always produces the same data.
5. **The script upserts and does not clear tables.** Seeded rows have fixed UUIDs. Running it again restores those rows and leaves all other rows alone. The only deletion is of sections that no longer exist in a seeded policy.
6. **`users.clerk_user_id` is nullable and unique.** It is seeded as null, and the script never overwrites it, so running the seed again after Phase 7 keeps the links.
7. **Statuses and categories are text columns with `CHECK` constraints**, which are simpler to change than PostgreSQL enums.
8. **Policy text lives in Markdown files**, with metadata in Python, so no YAML dependency is added. No new dependencies are expected.

## Files Likely to Change

```text
README.md                                   status and seed command
compose.yaml                                one-shot seed service, off by default
backend/
  .dockerignore                             include scripts/
  Dockerfile                                copy scripts/
  migrations/env.py                         import the models
  migrations/versions/0002_core_tables.py
  app/models/__init__.py                    export all models
  app/models/user.py
  app/models/order.py                       orders, order_items, shipments
  app/models/document.py                    documents, document_chunks
  app/models/ticket.py
  scripts/__init__.py
  scripts/seed.py                           command, validation, upserts
  scripts/seed_data/__init__.py
  scripts/seed_data/records.py              users, orders, tickets, policy metadata
  scripts/seed_data/policies/*.md           policy text
  tests/unit/test_seed_data.py
  tests/integration/conftest.py             test database fixture, moved here
  tests/integration/test_database.py        use the shared fixture
  tests/integration/test_schema.py
  tests/integration/test_seed.py
```

## Database Changes

One Alembic revision, `0002_core_tables`. Primary keys are UUIDs, times are `timestamptz`, and foreign keys use `ON DELETE RESTRICT` except where noted.

| Table | Columns | Constraints and indexes |
| --- | --- | --- |
| `users` | id, clerk_user_id (nullable), email, name, role, created_at | Unique `clerk_user_id`; unique `email`; role is `customer` or `operator` |
| `orders` | id, user_id, reference, status, placed_at, total, currency | Unique `reference`; index on `user_id`; total is `numeric(10,2)` and not negative |
| `order_items` | id, order_id, sku, name, category, quantity, unit_price, item_status | Index on `order_id`; quantity above 0; price not negative |
| `shipments` | id, order_id, carrier, tracking_ref, status, estimated_delivery (date), delivered_at (nullable) | Index on `order_id`; `delivered_at` is set exactly when status is `delivered` |
| `documents` | id, title, version (integer), category, effective_from (date), active | Unique `(title, version)`; at most one active version per title, by partial unique index |
| `document_chunks` | id, document_id, position, section, chunk_text | Unique `(document_id, position)`; cascades when its document is deleted |
| `support_tickets` | id, user_id, reference, topic, description, priority, status, created_at | Unique `reference`; index on `user_id` |

Allowed values:

| Column | Values |
| --- | --- |
| `orders.status` | `processing`, `in_transit`, `delivered`, `cancelled` |
| `order_items.category` | `electronics`, `apparel`, `home`, `personal_care`, `gift_card` |
| `order_items.item_status` | `pending`, `shipped`, `delivered`, `returned`, `cancelled` |
| `shipments.status` | `in_transit`, `delayed`, `delivered` |
| `documents.category` | `returns`, `shipping`, `faq` |
| `support_tickets.priority` | `low`, `normal`, `high`, `urgent` |
| `support_tickets.status` | `open`, `in_progress`, `resolved` |

The downgrade drops these seven tables and keeps the `vector` extension.

## Implementation Requirements

### Demo data

All names are fictional, all emails use `example.com`, and carriers and tracking references are invented.

Users:

| Name | Role |
| --- | --- |
| Amara Cole | customer |
| Daniel Reyes | customer |
| Sam Okoro | operator |

Orders, with days counted from the seed date:

| Reference | Customer | Situation | Needed for |
| --- | --- | --- | --- |
| `ORD-2048` | Amara | In transit, due in 3 days | Order lookup |
| `ORD-2052` | Amara | Processing, no shipment yet | Lookup without tracking |
| `ORD-2031` | Amara | Delivered 10 days ago: headphones and a jacket | Return allowed |
| `ORD-1987` | Amara | Delivered 45 days ago: lamp | Outside the return window |
| `ORD-2049` | Daniel | In transit, delayed, due in 5 days | Delay; wrong-customer test |
| `ORD-2040` | Daniel | Delivered 20 days ago: speaker and a sweater | Electronics too late, apparel allowed |
| `ORD-2035` | Daniel | Delivered 12 days ago: gift card, skincare set, and a returned mug | Excluded categories; already returned |
| `ORD-2010` | Daniel | Cancelled before shipping | Cancelled order |

Tickets:

| Reference | Customer | Situation |
| --- | --- | --- |
| `TCK-1001` | Amara | Open, normal priority: question about changing a delivery address |
| `TCK-1002` | Daniel | In progress, high priority: item arrived damaged |

Policies:

| Title | Version | Active | Main content |
| --- | --- | --- | --- |
| Returns Policy | 1 | No | 60 days for all items. Kept to prove that old versions are not used. |
| Returns Policy | 2 | Yes | 30 days from delivery, or 14 for electronics. Gift cards and personal care items cannot be returned. Damaged items and exceptions go to a human. |
| Shipping Policy | 1 | Yes | Processing times, delivery estimates, delays, and lost parcels |
| Store FAQ | 1 | Yes | Order changes, cancellations, payment methods, and contacting support |

- Each `##` heading in a policy file becomes one section. Text before the first heading, an empty section, or a file without headings is an error.
- Policies must not promise anything the product cannot do, such as instant refunds.
- The return windows above are the source for the Phase 6 eligibility rules. The two must match.

### Seed command

From `backend/`: `uv run python -m scripts.seed [--as-of YYYY-MM-DD]`

With Docker, from the root: `docker compose run --build --rm seed`

- The default date is today in UTC.
- Everything is written in one transaction. Any failure leaves the database unchanged.
- It refuses to run when `APP_ENV=production`, before connecting to the database.
- Inactive policy versions are written before active ones, so changing the active version does not break the one-active rule.
- If the tables are missing, it says to run the migrations. If another row already uses a seeded email or reference, it stops and says so.
- It logs the seed date and the number of rows per table as JSON, without names or emails. It exits with 0 on success and non-zero on failure.
- The Compose service uses a profile, so `docker compose up` never seeds data by itself.

### Data consistency

Each order's total equals the sum of its items, and item, order, and shipment statuses agree. Unit tests check this from the seed records, without a database.

## Agent Behaviour

Not applicable. This phase has no model calls, tools, prompts, or evals.

## Security Requirements

- The data is entirely fictional. No real person, address, company, or payment detail is included.
- No passwords, tokens, or Clerk IDs are seeded.
- No API route is added, so none of this data is reachable over HTTP.
- Every customer-owned row leads back to exactly one user through required foreign keys. Phase 3 relies on this for ownership checks.
- All database writes use SQLAlchemy with bound parameters.

## Acceptance Criteria

1. `alembic upgrade head` creates the seven tables. The migration can be reversed and applied again.
2. The models and migrations match: `alembic check` reports no differences.
3. The seed command creates 3 users, 8 orders, 4 policy documents, and 2 tickets, plus their items, shipments, and sections.
4. Running it twice with the same `--as-of` date leaves identical data and no duplicates.
5. Running it again restores a changed seeded row, and keeps both unrelated rows and existing `clerk_user_id` values.
6. A failure partway through leaves the database unchanged.
7. It refuses to run in production mode.
8. The database rejects a second active version of a policy, a duplicate order reference, and an unknown status.
9. All checks below pass, and the README describes only what exists.

## Checks

From `backend/`:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app scripts
uv run pytest -m "not integration"
uv run pytest -m integration        # needs the Compose database
uv run alembic upgrade head
uv run alembic check
```

From the root:

```bash
docker compose config --quiet
docker compose up --build -d
docker compose run --build --rm seed
```

Integration tests use only the `support_test` database.

## Manual Test Procedure

No sign-in exists yet, so no demo user is needed. In PowerShell, from the root:

1. Run `docker compose up --build -d`, then `docker compose ps -a`. Expect `migrate` to have exited with code 0.
2. Run `docker compose run --build --rm seed`. Expect a JSON log line with the row counts.
3. Open a database prompt with `docker compose exec db psql -U support -d support`. Change the names if your `.env` uses different ones.
4. Run the query below. Expect the eight orders in the table above, four per customer.

   ```sql
   SELECT u.name, o.reference, o.status, s.status AS shipment, s.estimated_delivery, s.delivered_at
   FROM orders o
   JOIN users u ON u.id = o.user_id
   LEFT JOIN shipments s ON s.order_id = o.id
   ORDER BY u.name, o.reference;
   ```

5. Run `SELECT title, version, active FROM documents ORDER BY title, version;`. Expect Returns Policy version 1 to be inactive and the other three documents to be active.
6. Run `UPDATE orders SET status = 'cancelled' WHERE reference = 'ORD-2048';`, then leave the prompt with `\q`.
7. Repeat step 2, then the query in step 4. Expect `ORD-2048` to be `in_transit` again, with still eight orders.
8. Open `http://localhost:8000/docs` and confirm that only the health endpoints are listed.
