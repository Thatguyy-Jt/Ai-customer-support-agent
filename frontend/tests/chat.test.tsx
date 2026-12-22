import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { AnchorHTMLAttributes, MouseEvent } from "react";
import { useSyncExternalStore } from "react";
import { beforeEach, expect, test, vi } from "vitest";
import { ChatApp } from "@/components/chat-app";

const FIRST = "11111111-1111-4111-8111-111111111111";
const SECOND = "22222222-2222-4222-8222-222222222222";

// A small stand-in for the Next.js router.
const nav = vi.hoisted(() => {
  const listeners = new Set<() => void>();
  return {
    path: "/chat",
    go(path: string) {
      this.path = path;
      listeners.forEach((listener) => listener());
    },
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
});
const clerk = vi.hoisted(() => ({
  user: { isLoaded: true, userId: "user_a" as string | null, getToken: vi.fn() },
  signOut: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () =>
    useSyncExternalStore(
      (listener) => nav.subscribe(listener),
      () => nav.path,
    ),
  useRouter: () => ({ replace: (path: string) => nav.go(path) }),
}));
vi.mock("next/link", () => ({
  default: ({
    href,
    onClick,
    prefetch,
    ...rest
  }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; prefetch?: boolean }) => (
    <a
      {...rest}
      data-prefetch={prefetch}
      href={href}
      onClick={(event: MouseEvent<HTMLAnchorElement>) => {
        event.preventDefault();
        onClick?.(event);
        nav.go(href);
      }}
    />
  ),
}));
vi.mock("@clerk/nextjs", () => ({
  useAuth: () => clerk.user,
  useClerk: () => ({ signOut: clerk.signOut }),
}));

type Answer = { status?: number; body: unknown } | Error | Promise<{ body: unknown }>;
let answers: Record<string, Answer[]>;
let requests: { route: string; body: unknown; token: string | null }[];

/** Queue an answer. The last one for a route is repeated. */
function api(route: string, body: unknown, status = 200) {
  (answers[route] ??= []).push({ status, body });
}
function problem(code: string, message: string) {
  return { error: { code, message }, trace_id: "trace-1" };
}
const calls = (route: string) => requests.filter((request) => request.route === route);

const action = {
  id: "aaaaaaaa-1111-4111-8111-111111111111",
  kind: "return_request",
  summary: "Return request\nItem: Rain Jacket x 1 (order ORD-2031)",
  expires_at: "2026-12-21T12:30:00Z",
};
const reply = (text: string, extra = {}) => ({
  conversation_id: FIRST,
  reply: text,
  outcome: "answered",
  pending_action: null,
  trace_id: "t",
  ...extra,
});
const saved = (...contents: string[]) => ({
  conversation_id: FIRST,
  messages: contents.map((content, index) => ({
    role: index % 2 ? "assistant" : "user",
    content,
    created_at: "2026-12-21T12:00:00Z",
  })),
  pending_action: null,
  trace_id: "t",
});

beforeEach(() => {
  nav.path = "/chat";
  answers = {};
  requests = [];
  clerk.user = {
    isLoaded: true,
    userId: "user_a",
    getToken: vi.fn().mockResolvedValue("token-a"),
  };
  clerk.signOut.mockReset();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const route = `${init.method} ${new URL(url).pathname}`;
      requests.push({
        route,
        body: init.body ? JSON.parse(init.body as string) : undefined,
        token: new Headers(init.headers).get("Authorization"),
      });
      const queue = answers[route];
      if (!queue?.length) throw new Error(`Unexpected request: ${route}`);
      const answer = await (queue.length > 1 ? queue.shift()! : queue[0]!);
      if (answer instanceof Error) throw answer;
      const status = "status" in answer ? answer.status : 200;
      return new Response(JSON.stringify(answer.body), { status });
    }),
  );
});

function signedIn(conversations: unknown[] = []) {
  api("GET /me", { name: "Amara Cole", role: "customer", trace_id: "t" });
  api("GET /conversations", { conversations, trace_id: "t" });
}
async function open(path = "/chat") {
  nav.path = path;
  render(<ChatApp />);
  await screen.findByText("Amara Cole");
  return userEvent.setup();
}
const box = () => screen.getByLabelText("Your message");
async function ask(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(box(), `${text}{Enter}`);
}

test("shows placeholders, then the welcome screen, whose examples only fill the box", async () => {
  signedIn();
  render(<ChatApp />);
  expect(screen.getByText("Loading…")).toBeVisible();
  expect(await screen.findByText("How can we help?")).toBeVisible();
  expect(await screen.findByText("Your conversations will appear here.")).toBeVisible();

  await userEvent.click(screen.getByRole("button", { name: "Where is my order?" }));
  expect(box()).toHaveValue("Where is my order?");
  expect(box()).toHaveFocus();
  expect(calls("POST /chat")).toHaveLength(0);
});

test("sends a message, shows progress, and keeps the conversation when it gets an ID", async () => {
  signedIn();
  let finish!: (value: { body: unknown }) => void;
  answers["POST /chat"] = [new Promise((resolve) => (finish = resolve))];
  api("POST /chat", reply("A scarf."));
  const user = await open();

  await user.type(box(), "Line one{Shift>}{Enter}{/Shift}line two{Enter}");
  expect(await screen.findByText("Looking into it…")).toBeVisible();
  expect(screen.getByText(/Line one\s+line two/)).toBeVisible();
  expect(box()).toBeDisabled();

  finish({ body: reply("On its way.") });
  expect((await screen.findAllByText("On its way."))[0]).toBeVisible();
  expect(nav.path).toBe(`/chat/${FIRST}`);
  await waitFor(() => expect(box()).toHaveFocus());
  expect(calls("GET /conversations")).toHaveLength(2);
  expect(calls(`GET /conversations/${FIRST}`)).toHaveLength(0);

  await ask(user, "What is in it?");
  await screen.findAllByText("A scarf.");
  expect(calls("POST /chat").map((request) => request.body)).toEqual([
    { message: "Line one\nline two", conversation_id: null },
    { message: "What is in it?", conversation_id: FIRST },
  ]);
  expect(requests.every((request) => request.token === "Bearer token-a")).toBe(true);
});

test("opens a past conversation with a waiting confirmation, and starts a new chat", async () => {
  signedIn([{ id: FIRST, title: "My jacket", last_message_at: "2026-12-21T12:00:00Z" }]);
  let finish!: (value: { body: unknown }) => void;
  answers[`GET /conversations/${FIRST}`] = [new Promise((resolve) => (finish = resolve))];
  const user = await open();

  await user.click(await screen.findByRole("link", { name: /My jacket/ }));
  expect(screen.getByText("Loading messages")).toBeInTheDocument();
  expect(box()).toBeDisabled();
  finish({ body: { ...saved("My jacket", "Sure."), pending_action: action } });
  expect(await screen.findByText("Sure.")).toBeVisible();
  expect(screen.getByRole("link", { name: /My jacket/ })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("region", { name: "Confirm your return request" })).toHaveFocus();

  await user.click(screen.getByRole("link", { name: "New chat" }));
  expect(await screen.findByText("How can we help?")).toBeVisible();
  expect(screen.queryByText("Sure.")).not.toBeInTheDocument();
});

test("a reply that arrives after leaving the conversation does not appear in the other one", async () => {
  signedIn([{ id: SECOND, title: "Older", last_message_at: "2026-12-20T12:00:00Z" }]);
  api(`GET /conversations/${SECOND}`, saved("Older", "Old answer"));
  let finish!: (value: { body: unknown }) => void;
  answers["POST /chat"] = [new Promise((resolve) => (finish = resolve))];
  const user = await open();
  await ask(user, "Slow question");
  await user.click(screen.getByRole("link", { name: /Older/ }));
  await screen.findByText("Old answer");

  await act(async () => finish({ body: reply("Late answer") }));
  await waitFor(() => expect(calls("GET /conversations")).toHaveLength(2));
  expect(nav.path).toBe(`/chat/${SECOND}`);
  expect(screen.queryByText("Late answer")).not.toBeInTheDocument();
});

async function openWithAction() {
  signedIn();
  api("POST /chat", reply("Please confirm.", { pending_action: action }));
  const user = await open();
  await ask(user, "Return my jacket");
  const card = await screen.findByRole("region", { name: "Confirm your return request" });
  return { user, card };
}

test("nothing is submitted until Confirm is pressed, and the server's words are shown", async () => {
  const { user, card } = await openWithAction();
  expect(card).toHaveFocus();
  expect(card).toHaveTextContent("Nothing has been submitted yet.");
  expect(card).toHaveTextContent("Item: Rain Jacket x 1 (order ORD-2031)");
  expect(card).toHaveTextContent("Expires at");

  await ask(user, "yes");
  await waitFor(() => expect(calls("POST /chat")).toHaveLength(2));
  expect(await screen.findByRole("button", { name: "Confirm" })).toBeEnabled();
  expect(requests.filter((request) => request.route.includes("/actions/"))).toEqual([]);

  let finish!: (value: { body: unknown }) => void;
  const route = `POST /actions/${action.id}/confirm`;
  answers[route] = [new Promise((resolve) => (finish = resolve))];
  await user.click(screen.getByRole("button", { name: "Confirm" }));
  expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  expect(box()).toBeDisabled();

  const message = "Return request RET-1001 is waiting for review.";
  finish({
    body: {
      status: "confirmed",
      kind: "return_request",
      reference: "RET-1001",
      record_status: "pending_review",
      message,
      trace_id: "t",
    },
  });
  expect((await screen.findAllByText(message))[0]).toBeVisible();
  expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
  expect(document.body).not.toHaveTextContent(/refunded|approved/i);
  expect(calls(route)).toHaveLength(1);
});

test("cancelling removes the card and says that nothing was submitted", async () => {
  const { user } = await openWithAction();
  api(`POST /actions/${action.id}/cancel`, {
    status: "cancelled",
    kind: "return_request",
    message: "Cancelled. Nothing was submitted.",
    trace_id: "t",
  });
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  const [notice] = await screen.findAllByText("Cancelled. Nothing was submitted.");
  expect(notice).toBeVisible();
  expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
});

test("a refused confirmation shows the reason and removes the card", async () => {
  const { user } = await openWithAction();
  const route = `POST /actions/${action.id}/confirm`;
  api(route, problem("expired", "This request has expired."), 409);
  await user.click(screen.getByRole("button", { name: "Confirm" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This request has expired.");
  expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
});

test("an unanswered confirmation is not repeated and can be checked", async () => {
  const { user } = await openWithAction();
  const route = `POST /actions/${action.id}/confirm`;
  answers[route] = [new TypeError("Failed to fetch")];
  api(`GET /conversations/${FIRST}`, saved("Return my jacket", "Submitted as RET-1001."));
  await user.click(screen.getByRole("button", { name: "Confirm" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("may or may not have been processed");
  expect(calls(route)).toHaveLength(1);

  await user.click(screen.getByRole("button", { name: "Reload conversation" }));
  expect(await screen.findByText("Submitted as RET-1001.")).toBeVisible();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
});

test.each([
  [503, "unavailable", "Chat is not available right now."],
  [429, "too_many_messages", "You have sent too many messages. Please try again later."],
])("a %i keeps the typed text and shows the API's message", async (status, code, message) => {
  signedIn();
  api("POST /chat", problem(code, message), status);
  const user = await open();
  await ask(user, "My long question");
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(message);
  expect(alert).toHaveTextContent("Trace ID: trace-1");
  expect(box()).toHaveValue("My long question");
  expect(box()).toBeEnabled();
});

test("when there is no answer, the message is not sent again", async () => {
  signedIn();
  api("POST /chat", reply("Hello."));
  const user = await open();
  await ask(user, "Hi");
  await screen.findAllByText("Hello.");

  answers["POST /chat"] = [new DOMException("Timed out", "TimeoutError")];
  await ask(user, "Second question");
  expect(await screen.findByRole("alert")).toHaveTextContent("may have been received");
  expect(calls("POST /chat")).toHaveLength(2);

  // The server never got it, so the text comes back.
  api(`GET /conversations/${FIRST}`, saved("Hi", "Hello."));
  await user.click(screen.getByRole("button", { name: "Reload conversation" }));
  await waitFor(() => expect(box()).toHaveValue("Second question"));
  expect(calls("POST /chat")).toHaveLength(2);
});

test("a fixed safe reply is marked as a problem", async () => {
  signedIn();
  api("POST /chat", reply("I'm temporarily unavailable.", { outcome: "unavailable" }));
  const user = await open();
  await ask(user, "Hi");
  expect(await screen.findByText("Your question was not answered")).toBeVisible();
});

test("a session that has ended leads back to sign-in", async () => {
  signedIn();
  api("POST /chat", problem("unauthorized", "Please sign in."), 401);
  const user = await open();
  await ask(user, "Hi");
  const alert = await screen.findByRole("alert");
  expect(within(alert).getByRole("link", { name: "Sign in again" })).toHaveAttribute(
    "href",
    "/sign-in",
  );
});

test("without a token, no request is sent", async () => {
  clerk.user.getToken.mockResolvedValue(null);
  render(<ChatApp />);
  expect(await screen.findByRole("link", { name: "Sign in again" })).toBeVisible();
  expect(requests).toEqual([]);
});

test("an account without a customer sees no chat and can sign out", async () => {
  const message = "This account isn't set up for this store yet.";
  api("GET /me", problem("not_linked", message), 403);
  api("GET /conversations", problem("not_linked", message), 403);
  render(<ChatApp />);
  expect(await screen.findByRole("heading", { name: message })).toBeVisible();
  expect(screen.queryByLabelText("Your message")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(clerk.signOut).toHaveBeenCalledWith({ redirectUrl: "/sign-in" });
});

test("a missing conversation and an address that is not an ID look the same", async () => {
  signedIn();
  api(`GET /conversations/${SECOND}`, problem("not_found", "x"), 404);
  await open(`/chat/${SECOND}`);
  expect(await screen.findByRole("heading", { name: "Conversation not found" })).toBeVisible();
  act(() => nav.go("/chat/not-an-id"));
  expect(screen.getByRole("heading", { name: "Conversation not found" })).toBeVisible();
  expect(requests.filter((request) => request.route.includes("not-an-id"))).toEqual([]);
  await userEvent.click(screen.getByRole("link", { name: "Start a new chat" }));
  expect(await screen.findByText("How can we help?")).toBeVisible();
});

test("failed loading can be tried again", async () => {
  api("GET /me", { name: "Amara Cole", role: "customer", trace_id: "t" });
  answers["GET /conversations"] = [new TypeError("Failed to fetch")];
  answers[`GET /conversations/${FIRST}`] = [new TypeError("Failed to fetch")];
  const user = await open(`/chat/${FIRST}`);
  await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(2));
  expect(box()).toBeDisabled();

  answers["GET /conversations"] = [];
  api("GET /conversations", { conversations: [], trace_id: "t" });
  answers[`GET /conversations/${FIRST}`] = [];
  api(`GET /conversations/${FIRST}`, saved("Hi", "Hello."));
  for (const button of screen.getAllByRole("button", { name: "Try again" })) {
    await user.click(button);
  }
  expect(await screen.findByText("Hello.")).toBeVisible();
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
});

test("replies are plain text", async () => {
  signedIn();
  const text = '<img src=x onerror="alert(1)"> [refund](https://evil.example) <a href="//x">y</a>';
  api("POST /chat", reply(text));
  const user = await open();
  await ask(user, "Hi");
  const [shown] = await screen.findAllByText(text);
  expect(shown!.children).toHaveLength(0);
  expect(document.querySelector("img")).toBeNull();
  expect(document.querySelector('a[href*="evil"]')).toBeNull();
});

test("long messages are limited and counted", async () => {
  signedIn();
  const user = await open();
  await user.click(box());
  await user.paste("x".repeat(2100));
  expect(box()).toHaveValue("x".repeat(2000));
  expect(screen.getByText("2000 of 2000 characters")).toBeVisible();
});

test("another user signing in clears the screen", async () => {
  signedIn();
  api("POST /chat", reply("Private answer"));
  const view = render(<ChatApp />);
  await screen.findByText("Amara Cole");
  await ask(userEvent.setup(), "Hi");
  await screen.findAllByText("Private answer");

  api(`GET /conversations/${FIRST}`, problem("not_found", "x"), 404);
  clerk.user = { ...clerk.user, userId: "user_b" };
  view.rerender(<ChatApp />);
  expect(screen.queryByText("Private answer")).not.toBeInTheDocument();
  expect(await screen.findByRole("heading", { name: "Conversation not found" })).toBeVisible();
});
