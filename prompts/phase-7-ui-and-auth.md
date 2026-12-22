# Phase 7: Chat Screen and Sign-In

Status: done. The manual test passed with real Clerk users on 2026-12-22.

## Goal

Give customers a web page where they sign in, chat with the agent, see their past conversations, and confirm or cancel what the agent prepared. Real sign-in through Clerk replaces the password-free demo header.

Done when (AGENTS.md, Section 22): two demo users cannot access each other's data.

### Not in this phase

- A structured list of policy sources next to each answer (Phase 5). Until then, the agent names the policy in its text.
- Screens for operators to review returns and tickets
- Streaming replies
- Creating customer records for new sign-ups
- Running the frontend in Docker, deployment, browser security headers, and end-to-end browser tests (Phase 8)

## Skills Read

None apply. There is no project skill for Next.js or Clerk, and this phase does not change any Claude API call.

Checked on 2026-12-21 against the npm registry and Clerk's documentation:

- Current versions: Next.js 16.5, React 19.3, Tailwind CSS 4.3, `@clerk/nextjs` 7.15, which supports Next.js 16. TypeScript 6 and ESLint 9 are used because the lint rules do not support newer versions. Node 24 and pnpm 9.15 are installed here.
- In Next.js 16, Clerk's request handler goes in `proxy.ts`, not `middleware.ts`. `createRouteMatcher()` is deprecated, so pages check sign-in themselves.
- Session tokens hold the Clerk user ID (`sub`), the issuer (`iss`), and the site that requested them (`azp`). They do not hold an email address by default.
- Signing keys differ in size between Clerk projects and can change, so the backend reads them from Clerk's published key address instead of storing a copy.
- Test addresses containing `+clerk_test` receive no email and always accept the code `424242`.

Before any frontend code is written, the relevant guides in `frontend/node_modules/next/dist/docs/` are read, as AGENTS.md requires.

## Existing Code Inspected

| File | Relevance |
| --- | --- |
| `backend/app/api/dependencies.py` | `get_caller`, the single place where sign-in is checked |
| `backend/app/security/demo_auth.py` | The temporary sign-in to remove |
| `backend/app/models/user.py` | `clerk_user_id`, unique and empty so far. Seeding never overwrites it. |
| `backend/app/api/chat.py`, `actions.py`, `app/schemas/` | The API the page will use |
| `backend/app/repositories/conversations.py` | Owner-limited queries. There is no list of conversations yet. |
| `backend/app/main.py`, `app/observability/middleware.py` | Where browser access rules must be added |
| `backend/tests/integration/test_chat.py`, `test_actions.py` | Sign in with the demo header, so they need test tokens |

There is no `frontend/` folder yet.

## Decisions / Assumptions

Please check decisions 1 to 5 first.

1. **The demo header is removed completely**, not just turned off. Every API request then needs a real Clerk token, so trying the API with `curl` becomes harder. The local tool command still works.
2. **Demo users are linked by a command.** It takes a seeded email and a Clerk user ID. Linking by matching email addresses would need the backend to hold Clerk's secret key. A signed-in person without a link gets a clear "not set up" page and no data.
3. **A scripted test mode lets you use the page without a Claude key.** A local command starts the API with a simple keyword script in place of Claude. It uses the real database, tools, rules, and confirmation. Every reply starts with "[Test script, not Claude]", and it refuses to run in production. It shows that the screen works, not that the agent does.
4. **The browser calls the backend directly** with a Bearer token, as in the AGENTS.md diagram. The backend accepts only the configured site address.
5. **The frontend runs with `pnpm dev` in this phase.** Its Docker setup comes with the other deployment work in Phase 8.
6. **Clerk's setup command and plugin are not used.** They can create a Clerk application and install tools for coding agents. The few files needed are written by hand, and you create the application.
7. **Replies are shown as plain text**, so nothing in a reply can become a link, image, or script.

## What You Need to Set Up

Before the manual test. Everything else can be built and tested without it.

1. Create an application at [clerk.com](https://clerk.com/) with email sign-in and email codes. A development instance is enough. Check their pricing page for the current free plan.
2. In the Clerk dashboard, set sign-ups to restricted, so that only users you add can sign in.
3. Create two users: `amara.cole+clerk_test@example.com` and `daniel.reyes+clerk_test@example.com`. Copy each user ID, which starts with `user_`.
4. Put these in `frontend/.env.local`, which git ignores:

   ```text
   NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=
   CLERK_SECRET_KEY=
   NEXT_PUBLIC_API_URL=http://localhost:8000
   ```

5. Put this in the root `.env`. It is the Frontend API URL from the Clerk dashboard and is not a secret:

   ```text
   CLERK_ISSUER=https://your-app.clerk.accounts.dev
   ```

Do not paste the secret key into chat.

**The `+clerk_test` users are for local use only.** Their code is public knowledge, so anyone who can reach the site could sign in as them. A public demo needs different users.

## Files Likely to Change

```text
README.md, .env.example, .gitignore, compose.yaml
backend/
  pyproject.toml, uv.lock               PyJWT with its crypto support
  app/config.py                         Clerk settings; demo setting removed
  app/main.py                           token verifier, browser access rules, /me
  app/security/clerk.py                 token checks and signing keys
  app/security/demo_auth.py             deleted
  app/api/dependencies.py
  app/api/me.py
  app/api/chat.py                       list of conversations
  app/repositories/users.py             find by Clerk ID; link
  app/repositories/conversations.py
  app/services/conversations.py
  app/schemas/chat.py, app/schemas/me.py
  scripts/link_user.py
  scripts/serve_scripted.py
  tests/                                test tokens; see Checks
frontend/
  package.json, pnpm-lock.yaml, and the usual config files
  .env.example
  proxy.ts
  app/layout.tsx, app/globals.css
  app/page.tsx                          redirects to chat or sign-in
  app/sign-in/[[...sign-in]]/page.tsx
  app/chat/layout.tsx                   keeps the chat on screen when the address changes
  app/chat/page.tsx, app/chat/[conversationId]/page.tsx
  app/error.tsx, app/not-found.tsx
  components/                           chat screen, message list, message box,
                                        confirmation card, conversation list, notices
  lib/api.ts, lib/types.ts
  tests/
```

## Database Changes

None. `users.clerk_user_id` already exists and is unique. The conversation list uses the existing index on `user_id`.

## Implementation Requirements

### Token checks

For every protected request, the backend verifies:

- The signature, using Clerk's published keys, and only the RS256 algorithm
- The issuer, which must equal `CLERK_ISSUER`
- The expiry and start times, with 5 seconds of tolerance
- `azp`, which must be present and one of the allowed site addresses
- `sts`, which must not be `pending`
- `sub`, which must match a linked user

| Response | When |
| --- | --- |
| 401 `unauthorized` | The token is missing or fails any check. The response does not say which. |
| 403 `not_linked` | The token is valid, but no customer is linked to it |
| 503 `unavailable` | `CLERK_ISSUER` is not set, or Clerk's keys cannot be fetched |

- Keys are kept in memory for an hour. An unknown key ID causes a new fetch at most once a minute, so made-up tokens cannot flood Clerk with requests.
- Logs record the kind of failure, never the token or the Clerk user ID.
- `/health` and the API docs stay open.

Settings: `CLERK_ISSUER` (optional, `https` only) and `ALLOWED_ORIGINS` (default `http://localhost:3000`). The second is used both for `azp` and for browser access.

### Browser access

Only the allowed origins, the `GET` and `POST` methods, and the `Authorization` and `Content-Type` headers are accepted. `X-Trace-Id` is readable by the page. Cookies are not used. Error responses also carry these headers, so the page can read them.

### New endpoints

- `GET /me`: the customer's name and role.
- `GET /conversations`: the caller's 50 most recently active conversations, newest first, each with its ID, a title, and the time of its last message. The title is the first message, cut to 60 characters.

### Commands

- `python -m scripts.link_user --email EMAIL --clerk-id USER_ID` links a seeded user. It refuses an ID that is already linked to someone else, and running it again with the same values changes nothing.
- `python -m scripts.serve_scripted` starts the API in the test mode from decision 3. "Return" with an order reference prepares a return for the first eligible item, "ticket" prepares a ticket, and an order reference alone shows its status. Anything else lists those options.

### Frontend rules

- The page gets a fresh token from Clerk for each request and never stores one.
- `CLERK_SECRET_KEY` is used only by the Next.js server. The page contains only the publishable key and the API address.
- The page never decides eligibility or ownership. It shows what the API returns.
- API types are written by hand in `lib/types.ts`. A backend test checks that the API still returns those fields.

## Screen

### Layout

- **Wide screens:** conversation list on the left, chat on the right, and the customer's name and sign-out button at the top.
- **Phones:** chat fills the screen, and a button opens the list. Everything works at 360 px wide without sideways scrolling.
- Light and dark follow the device setting.

### Behaviour

| Part | Behaviour |
| --- | --- |
| Message box | Enter sends, Shift+Enter adds a line. Limit of 2,000 characters, with a count near the end. Disabled while a reply is on its way. |
| Sending | The message appears at once, followed by "Looking into it…". Replies can take up to a minute, so the page waits 90 seconds. |
| Confirmation card | Shows the server's summary exactly, the time it expires, and the buttons "Confirm" and "Cancel". It says "Nothing has been submitted yet." Both buttons are disabled while one is working. |
| After confirming | Shows the server's message, with the reference and real status. The word "refunded" or "approved" is never added by the page. |
| Conversation list | Opens a past conversation, including a confirmation that is still waiting. "New chat" starts again. |

### States

| State | What is shown |
| --- | --- |
| Loading | Placeholders for the list and messages |
| No conversations | A short welcome with three example questions that fill in the message box |
| Fixed safe reply (`outcome` is not `answered`) | The reply, marked as a problem and not as an answer |
| Chat not configured (503) | "Chat is not available right now" |
| Too many messages (429) | The API's message. The typed text is kept. |
| Session ended (401) | A link to sign in again |
| Not linked (403) | "This account isn't set up for this store yet", with a sign-out button |
| Conversation not found (404) | A "not found" page with a link to a new chat |
| Expired or refused confirmation (409) | The API's message. The card is removed. |
| No connection, or 90 seconds passed | Says that the message may have been received, and offers to reload the conversation. It does not resend by itself. |

Errors show the trace ID in small text when there is one.

### Accessibility

All controls work by keyboard and have labels. New replies and errors are announced to screen readers. Focus moves to the confirmation card when it appears. Text meets WCAG AA contrast in light and dark.

## Agent Behaviour

No change to prompts, tools, limits, or evals.

## Security Requirements

- Identity comes only from a verified token. No request field, header, or tool argument can change it.
- Another customer's conversation or action gives the same 404 as one that does not exist. This is tested again with real tokens signed by a test key.
- A valid token from another Clerk application, another website, or with a different algorithm is rejected.
- Linking needs access to the database. No endpoint can do it.
- Secrets stay out of the browser. The built page is searched for the value of `CLERK_SECRET_KEY`. Its name does appear, inside Clerk's own library.
- `frontend/.env.local` is ignored by git, which is checked before the first commit.

## Acceptance Criteria

1. Token tests cover: valid, missing, malformed, expired, not yet valid, wrong issuer, wrong or missing `azp`, wrong signature, unknown key, `none` and HS256 algorithms, `pending` sessions, and unlinked users.
2. No request can sign in with `X-Demo-User`, and the setting and its code are gone.
3. With two linked users, neither can list, open, write to, confirm, or cancel anything of the other's.
4. If Clerk's keys cannot be fetched, the API returns 503 and recovers by itself later.
5. Seeding again keeps the links.
6. In scripted test mode, a return can be prepared, confirmed, and found again after reloading the page. Every scripted reply is labelled.
7. Without a Claude key and outside test mode, the page says that chat is not available and does not break.
8. Every state in the table above has a component test.
9. A reply containing HTML or a link is shown as plain text.
10. All checks below pass, and the README describes only what exists.
11. The manual test passes with two real Clerk users. If Clerk is not set up yet, everything else is completed, and the phase stays open.

## Checks

From `backend/`:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app scripts
uv run pytest -m "not integration"
uv run pytest -m integration
uv run alembic check
```

From `frontend/`:

```bash
pnpm typecheck
pnpm lint
pnpm test
pnpm build
```

From the root:

```bash
docker compose config --quiet
docker compose up --build -d
```

Backend tests sign their own tokens with a key made during the test and never contact Clerk. Frontend tests use Vitest and Testing Library with a fake API.

## Manual Test Procedure

Do the steps under "What You Need to Set Up" first. Use Git Bash, from the root.

1. Run `docker compose up -d db`, then `docker compose run --build --rm seed`.
2. Link both users, with your own IDs:

   ```bash
   cd backend
   uv run python -m scripts.link_user --email amara.cole@example.com --clerk-id user_AMARA
   uv run python -m scripts.link_user --email daniel.reyes@example.com --clerk-id user_DANIEL
   ```

3. Stop the Docker API if it is running with `docker compose stop api`, then run `uv run python -m scripts.serve_scripted`.
4. In a second terminal, run `cd frontend && pnpm install && pnpm dev`, and open `http://localhost:3000`. Expect the sign-in page.
5. Sign in as `amara.cole+clerk_test@example.com` with the code `424242`. Expect Amara's name and the welcome screen.
6. Send "Where is ORD-2048?". Expect the live status in a reply labelled as a test script.
7. Send "I want to return something from ORD-2031". Expect a confirmation card that says nothing has been submitted.
8. Type "yes". Expect the card to remain, and no return to be created.
9. Press Confirm. Expect a `RET-` reference and "waiting for review".
10. Reload the page. Expect the conversation and that message to be there, and no card.
11. Copy the page address, sign out, and sign in as Daniel with the same code. Expect none of Amara's conversations in the list. Open the copied address. Expect "not found".
12. As Daniel, ask about `ORD-2048`. Expect no order details.
13. Narrow the window to phone width and repeat step 6.
14. Stop the test server and run `docker compose up --build -d`. Send a message. Without a Claude key, expect "Chat is not available right now".
