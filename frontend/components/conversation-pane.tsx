import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { type Api, type ApiError, toApiError } from "@/lib/api";
import type { PendingAction } from "@/lib/types";
import { ConfirmationCard } from "./confirmation-card";
import { MessageBox } from "./message-box";
import { MessageList, type ShownMessage } from "./message-list";
import { Notice, RequestProblem } from "./notice";

const EXAMPLES = [
  "Where is my order?",
  "Can I return something I bought?",
  "How long does delivery take?",
];
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** A failed step. When its outcome is unknown, it is never repeated automatically. */
interface Problem {
  step: "send" | "resolve";
  error: ApiError;
  /** The message that was being sent. */
  text?: string;
}

function explainUnknown(problem: Problem, hasId: boolean): string {
  if (problem.step === "resolve") {
    return "There was no answer, so this may or may not have been processed. Reload the conversation to check.";
  }
  return hasId
    ? "There was no answer, but your message may have been received. Reload the conversation to check."
    : "There was no answer, but your message may have been received. If so, it appears in your list of conversations.";
}

/** One conversation. Give it a new key to switch to another one. */
export function ConversationPane({
  api,
  conversationId,
  onCreated,
  onActivity,
}: {
  api: Api;
  /** The conversation to open, or null to start one. */
  conversationId: string | null;
  onCreated: (id: string) => void;
  /** Something was saved, so the list of conversations may have changed. */
  onActivity: () => void;
}) {
  // Later changes to conversationId only confirm the ID of a conversation started here.
  const [opened] = useState(conversationId);
  const [id, setId] = useState(conversationId);
  const [phase, setPhase] = useState<"loading" | "ready" | "missing">(() => {
    if (conversationId === null) return "ready";
    return UUID.test(conversationId) ? "loading" : "missing";
  });
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [messages, setMessages] = useState<ShownMessage[]>([]);
  const [action, setAction] = useState<PendingAction | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [news, setNews] = useState("");
  const mounted = useRef(true);
  const input = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const wasWorking = useRef(false);
  const working = sending || busy !== null;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const load = useCallback(
    (target: string, unsent?: string) =>
      api.conversation(target).then(
        (saved) => {
          if (!mounted.current) return;
          setMessages(saved.messages);
          setAction(saved.pending_action);
          setLoadError(null);
          setProblem(null);
          setPhase("ready");
          // Give the text back if it never arrived.
          const last = saved.messages.findLast((message) => message.role === "user");
          if (unsent !== undefined && last?.content !== unsent) setDraft(unsent);
        },
        (caught: unknown) => {
          if (!mounted.current) return;
          const error = toApiError(caught);
          if (error.status === 404) setPhase("missing");
          else setLoadError(error);
        },
      ),
    [api],
  );

  useEffect(() => {
    if (opened && UUID.test(opened)) void load(opened);
  }, [opened, load]);

  useEffect(() => {
    const element = scroller.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [messages, action, sending, problem]);

  // The box is disabled while working, which drops the focus.
  useEffect(() => {
    if (wasWorking.current && !working && !action) input.current?.focus();
    wasWorking.current = working;
  }, [working, action]);

  async function send() {
    const text = draft.trim();
    if (!text || working) return;
    const before = messages;
    const withQuestion: ShownMessage[] = [...before, { role: "user", content: text }];
    setMessages(withQuestion);
    setDraft("");
    setProblem(null);
    setNews("");
    setSending(true);
    try {
      const reply = await api.send(text, id);
      onActivity();
      if (!mounted.current) return;
      const answer: ShownMessage = {
        role: "assistant",
        content: reply.reply,
        problem: reply.outcome !== "answered",
      };
      setMessages([...withQuestion, answer]);
      setAction(reply.pending_action);
      setNews(reply.reply);
      if (id === null) {
        setId(reply.conversation_id);
        onCreated(reply.conversation_id);
      }
    } catch (caught) {
      const error = toApiError(caught);
      if (error.outcomeUnknown) onActivity();
      if (!mounted.current) return;
      if (!error.outcomeUnknown) {
        setMessages(before);
        setDraft(text);
      }
      setProblem({ step: "send", error, text });
    } finally {
      if (mounted.current) setSending(false);
    }
  }

  async function resolve(step: "confirm" | "cancel") {
    if (!action || working) return;
    setBusy(step);
    setProblem(null);
    setNews("");
    try {
      const result = await api[step](action.id);
      onActivity();
      if (!mounted.current) return;
      setAction(null);
      setNews(result.message);
      if (result.status === "confirmed") {
        setMessages((current) => [...current, { role: "assistant", content: result.message }]);
      }
    } catch (caught) {
      if (!mounted.current) return;
      const error = toApiError(caught);
      if (error.status === 404 || error.status === 409) setAction(null);
      setProblem({ step: "resolve", error });
    } finally {
      if (mounted.current) setBusy(null);
    }
  }

  if (phase === "missing") {
    return (
      <div className="p-6">
        <h1 className="text-xl font-semibold">Conversation not found</h1>
        <Link href="/chat" className="button mt-4">
          Start a new chat
        </Link>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto p-4">
        <div className="mx-auto flex max-w-3xl flex-col gap-4">
          {phase === "loading" && !loadError && (
            <div role="status" className="flex flex-col gap-4">
              <span className="sr-only">Loading messages</span>
              <div className="h-16 w-2/3 self-end rounded-lg bg-line opacity-60" />
              <div className="h-24 w-2/3 rounded-lg bg-line opacity-60" />
            </div>
          )}
          {phase === "ready" && messages.length === 0 && (
            <Welcome
              onExample={(text) => {
                setDraft(text);
                input.current?.focus();
              }}
            />
          )}
          <MessageList messages={messages} waiting={sending} />
          {action && (
            <ConfirmationCard
              action={action}
              busy={busy}
              disabled={sending}
              onConfirm={() => void resolve("confirm")}
              onCancel={() => void resolve("cancel")}
            />
          )}
          {problem && !problem.error.outcomeUnknown && <RequestProblem error={problem.error} />}
          {problem?.error.outcomeUnknown && (
            <Notice
              message={explainUnknown(problem, id !== null)}
              traceId={problem.error.traceId}
            >
              {id && (
                <button
                  type="button"
                  className="button"
                  onClick={() => void load(id, problem.text)}
                >
                  Reload conversation
                </button>
              )}
            </Notice>
          )}
          {loadError && (
            <RequestProblem
              error={loadError}
              retry={id ? () => void load(id, problem?.text) : undefined}
            />
          )}
        </div>
      </div>
      {/* Read aloud by screen readers. */}
      <p role="status" className="sr-only">
        {news}
      </p>
      <div className="border-t border-line bg-panel p-3">
        <div className="mx-auto max-w-3xl">
          {news && !messages.some((message) => message.content === news) && (
            <p className="mb-2 text-sm text-muted" aria-hidden>
              {news}
            </p>
          )}
          <MessageBox
            value={draft}
            onChange={setDraft}
            onSend={() => void send()}
            disabled={working || phase !== "ready"}
            inputRef={input}
          />
        </div>
      </div>
    </div>
  );
}

function Welcome({ onExample }: { onExample: (text: string) => void }) {
  return (
    <div className="py-6">
      <h1 className="text-xl font-semibold">How can we help?</h1>
      <p className="mt-1 text-muted">
        Ask about your orders, returns, or store policies. Include the order reference if you have
        it, such as ORD-1234.
      </p>
      <ul className="mt-4 flex flex-col items-start gap-2">
        {EXAMPLES.map((example) => (
          <li key={example}>
            <button type="button" className="button text-left" onClick={() => onExample(example)}>
              {example}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
