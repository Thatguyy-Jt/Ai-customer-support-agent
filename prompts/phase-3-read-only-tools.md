# Phase 3: Read-Only Tools

Status: approved 2026-12-21

## Goal

Build the three read-only tools the agent will use: order lookup, ticket lookup, and policy search. Each call is validated, limited to the signed-in customer's own data, and returns a typed result.

Done when (AGENTS.md, Section 22): tools enforce ownership and return typed results.

### Not in this phase

- Claude API calls, the agent loop, system prompts, and conversations (Phase 4)
- `tool_calls` records (Phase 4)
- Embeddings and vector search (Phase 5)
- Return eligibility and all write tools (Phase 6)
- Clerk sign-in and customer-facing endpoints (Phases 4 and 7)
- Rate limiting and OpenTelemetry spans (Phase 8)

## Skills Read

`claude-api`, for tool definitions. What it changes here:

- Descriptions say when to call a tool, not only what it does.
- Strict tool schemas must set `additionalProperties: false`, and do not support `minLength` or `maxLength`. Those limits are therefore checked in application code and left out of the schema sent to Claude.

## Existing Code Inspected

| File | Relevance |
| --- | --- |
| `backend/app/models/` | Tables for orders, items, shipments, documents, sections, and tickets |
| `backend/app/db.py` | `Database.sessions`, the session factory the tools will use |
| `backend/app/config.py`, `.env.example`, `compose.yaml` | Where the new timeout setting goes |
| `backend/app/observability/logging.py` | JSON logs with structured fields |
| `backend/scripts/seed_data/` | Demo data, including a delayed order and an old policy version |
| `backend/tests/integration/conftest.py` | Test database fixtures |

### Keyword search trial

Before writing this prompt, two PostgreSQL full-text approaches were tried on the seeded policies:

| Question | Match every word | Match any word, ranked |
| --- | --- | --- |
| can I return a gift card | Correct section | Correct section first |
| my parcel never arrived | Nothing | Lost or missing parcels first |
| item arrived broken | Nothing | Damaged or incorrect items first |
| refund an opened skincare set | Nothing | Refund sections, but not the personal care rule |
| do you price match other stores | Nothing | An unrelated section about payment |
| is there a student discount | Nothing | Nothing |

Matching any word finds far more, but it misses synonyms and can return passages that do not answer the question. This is why decision 4 treats results as candidates.

## Decisions / Assumptions

Decisions 1 to 3 differ from, or interpret, AGENTS.md. Please check these first.

1. **No HTTP endpoint in this phase.** AGENTS.md asks for an early slice with an authenticated endpoint, but there is no authentication yet, and a tool endpoint would be replaced by the chat endpoint in Phase 4. A local command runs the tools instead. Phase 4 adds the endpoint with a clearly marked test identity.
2. **`get_ticket_status` takes `ticket_reference`, not `ticket_id`.** Customers know `TCK-1001`, not the internal UUID.
3. **Delivery details are returned per shipment.** The example in AGENTS.md has one `estimated_delivery` on the order, but the schema allows several shipments.
4. **Policy search matches any word and ranks the results.** Passages are candidates. The tool description tells the model that they may not answer the question. Phase 5 replaces this with vector search behind the same service.
5. **Unknown and not-owned give exactly the same result.** One query filters by both reference and user ID, so the code cannot tell the two cases apart either.
6. **Operators get no extra access.** Tools return only the caller's own records, whatever their role.
7. **Order results include each item's ID.** Phase 6 needs it for return eligibility.
8. **No new dependencies and no search index.** There are 17 sections, so a full scan is fast.

## Files Likely to Change

```text
README.md                               status and the tool command
.env.example, compose.yaml              TOOL_TIMEOUT_SECONDS
backend/
  app/config.py                         tool timeout setting
  app/security/__init__.py
  app/security/identity.py              the verified caller
  app/repositories/__init__.py
  app/repositories/orders.py
  app/repositories/policies.py
  app/repositories/tickets.py
  app/services/__init__.py
  app/services/orders.py
  app/services/policies.py
  app/services/tickets.py
  app/schemas/tools.py                  tool inputs and results
  app/tools/__init__.py
  app/tools/definitions.py              names, descriptions, handlers
  app/tools/registry.py                 validation, timeout, errors, logging
  scripts/run_tool.py                   local command
  tests/unit/test_tool_registry.py
  tests/unit/test_tool_schemas.py
  tests/unit/test_run_tool.py
  tests/integration/test_tools.py
```

## Database Changes

None. No migration is needed.

## Implementation Requirements

### Layers

- **Repositories** run the queries. Every order or ticket query requires a user ID; there is no method that reads one without it.
- **Services** normalise input, choose what to return, and build typed results.
- **Tools** connect a name, description, and input schema to a service. They contain no business rules.
- **The registry** is the only way to run a tool. It takes a tool name, raw arguments, and the caller.

### Caller identity

A small immutable object holds the internal user ID and role. It is passed to the registry separately from the tool arguments. In this phase only tests and the local command create it.

### Tools

`get_order_status`

| | |
| --- | --- |
| Input | `order_reference`: `ORD-` followed by 4 to 10 digits. Spaces around it are removed and lower case is accepted. |
| Returns | Reference, status, placed date, total, currency; items with ID, name, category, quantity, and status; shipments with carrier, tracking reference, status, estimated delivery, and delivered time |
| Source | `order_service` |
| Description | Look up one of the signed-in customer's orders. Call this whenever they ask about the status, contents, delivery, or tracking of an order. If they have not given an order reference, ask for it. Never guess one. |

`get_ticket_status`

| | |
| --- | --- |
| Input | `ticket_reference`: `TCK-` followed by 4 to 10 digits, normalised in the same way |
| Returns | Reference, topic, status, and created time. The description and priority are left out. |
| Source | `ticket_service` |
| Description | Look up one of the signed-in customer's support tickets. Call this when they ask about an existing ticket and have given its reference. If they have not, ask for it. |

`search_support_policy`

| | |
| --- | --- |
| Input | `query`: 1 to 300 characters. `category`: optional, one of `returns`, `shipping`, `faq`. |
| Returns | Up to 3 passages, best match first, each with document title, version, section, and text |
| Source | `policy_documents` |
| Description | Search the store's current policies. Call this before answering any question about returns, shipping, payments, or changing or cancelling an order. Cite the document, section, and version you use. Results are the closest matches and may not answer the question. If they do not, say you are not sure instead of guessing. Leave out `category` unless the topic is clear. |

Policy search uses only documents that are active and already in effect. Matches in a section heading rank above matches in its text, and ties have a fixed order. A search with no matches succeeds with an empty list.

### Results

Success:

```json
{
  "ok": true,
  "order": {"reference": "ORD-2048", "status": "in_transit", "...": "..."},
  "source": "order_service",
  "as_of": "2026-12-21T10:30:00Z"
}
```

The other tools use `ticket` and `passages` in place of `order`.

Failure:

```json
{
  "ok": false,
  "error": {"code": "not_found", "message": "No matching order was found for this customer."}
}
```

| Code | When |
| --- | --- |
| `unknown_tool` | The name is not registered |
| `invalid_arguments` | Arguments fail validation. The message names the fields and the expected format, but does not repeat known fields' values or the names of unexpected fields. |
| `not_found` | No such record for this customer |
| `timeout` | The tool did not finish within `TOOL_TIMEOUT_SECONDS` |
| `unavailable` | The database could not be reached or reported an error |
| `internal_error` | Any other failure |

- The registry always returns a result. It never raises because of bad arguments or a failed tool.
- Extra arguments, including `user_id`, are rejected as `invalid_arguments`.
- Money is returned as a string, such as `"80.50"`. Times are UTC.

### Tool definitions

The registry can list every tool as `name`, `description`, and `input_schema`, in a fixed order. Schemas are generated from the input models, set `additionalProperties: false`, and leave out length limits. Patterns stay if strict mode supports them; Phase 4 confirms this against the real API.

### Limits and logging

- `TOOL_TIMEOUT_SECONDS` defaults to 5 and must be above 0 and at most 30. There are no retries in this phase.
- Each call opens its own database session and closes it afterwards, including after a timeout.
- Each call writes one log line with tool name, outcome code, and duration. Arguments, results, names, and emails are never logged. For unexpected errors, the exception type is logged too.

### Local command

From `backend/`:

```bash
uv run python -m scripts.run_tool --as amara.cole@example.com get_order_status '{"order_reference": "ORD-2048"}'
```

- It finds the user by email, runs the tool through the registry, and prints the JSON result. Logs go to stderr so that the output stays valid JSON.
- It exits with 0 when `ok` is true, and 1 otherwise.
- It accepts any email without a password, so it refuses to run when `APP_ENV=production`, before connecting to the database.

## Agent Behaviour

No model is called yet. This phase defines the tool names, descriptions, and schemas that Phase 4 will send to Claude. No system prompt or eval case changes.

Policy text is data. The tool returns it as passage text only, and nothing in it is interpreted. Telling the model to treat it as data belongs to the Phase 4 system prompt.

## Security Requirements

- Identity comes only from the caller object. No tool schema has a user, customer, or email field.
- Ownership is part of the database query, not a check made after loading a record.
- Results and logs do not reveal whether another customer's order or ticket exists.
- All values are bound parameters. Search text is turned into a query by PostgreSQL's own parser and never joined into SQL.
- No API route is added. The API still exposes only the health endpoints.

## Acceptance Criteria

1. Amara gets full details for `ORD-2048`, and Daniel gets the delayed shipment for `ORD-2049`.
2. Daniel asking for `ORD-2048` gets exactly the same result as for `ORD-9999`. The same holds for tickets.
3. The operator cannot read a customer's order or ticket through the tools.
4. `ORD-2052` returns an empty shipment list instead of an error.
5. Arguments with `user_id`, a wrong type, a malformed reference, or an over-long query return `invalid_arguments` without reaching the database.
6. Policy search never returns Returns Policy version 1, or a document that is not yet in effect.
7. The first result for "can I return a gift card", "my parcel never arrived", and "item arrived broken" is the section shown in the trial above.
8. Searches with no matches, only common words, or SQL and search symbols succeed safely.
9. A slow tool returns `timeout`, a stopped database returns `unavailable` or `timeout`, and neither reveals internal details.
10. Logs contain no arguments, names, or emails.
11. The local command refuses to run in production.
12. All checks below pass, and the README describes only what exists.

## Checks

From `backend/`:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app scripts
uv run pytest -m "not integration"
uv run pytest -m integration        # needs the Compose database
uv run alembic check
```

From the root:

```bash
docker compose config --quiet
docker compose up --build -d
```

Unit tests cover the registry, schemas, and command without a database. Ownership and search are tested against `support_test`.

## Manual Test Procedure

The local command replaces sign-in. The demo users are `amara.cole@example.com`, `daniel.reyes@example.com`, and `sam.okoro@example.com`.

Use Git Bash, because Windows PowerShell removes the quotes inside JSON arguments. From the root:

1. Run `docker compose up --build -d`, then `docker compose run --build --rm seed`.
2. Run `cd backend`.
3. Run the command below. Expect status `in_transit`, two items, and one shipment due in 3 days.

   ```bash
   uv run python -m scripts.run_tool --as amara.cole@example.com get_order_status '{"order_reference": "ORD-2048"}'
   ```

4. Repeat step 3 with `--as daniel.reyes@example.com`. Expect `not_found`.
5. Repeat step 4 with `ORD-9999`. Expect the same result as step 4.
6. Repeat step 3 with `'{"order_reference": "ORD-2048", "user_id": "1"}'`. Expect `invalid_arguments`.
7. Run the command below. Expect "Items that cannot be returned" from Returns Policy version 2 first.

   ```bash
   uv run python -m scripts.run_tool --as amara.cole@example.com search_support_policy '{"query": "can I return a gift card"}'
   ```

8. Run `get_ticket_status` with `'{"ticket_reference": "TCK-1002"}'` as Daniel, then as Amara. Expect the ticket, then `not_found`.
9. Run `docker compose stop db`, then repeat step 3. Expect an error that says the lookup could not be completed, with no internal details. Run `docker compose start db` afterwards.
10. Open `http://localhost:8000/docs` and confirm that only the health endpoints are listed.
