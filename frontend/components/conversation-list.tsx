import Link from "next/link";
import type { ApiError } from "@/lib/api";
import type { ConversationSummary } from "@/lib/types";
import { RequestProblem } from "./notice";

export function ConversationList({
  conversations,
  error,
  currentId,
  onRetry,
  onNewChat,
  onChoose,
}: {
  /** Null while loading. */
  conversations: ConversationSummary[] | null;
  error: ApiError | null;
  currentId: string | null;
  onRetry: () => void;
  onNewChat: () => void;
  onChoose: () => void;
}) {
  return (
    <nav aria-label="Conversations" className="flex h-full flex-col gap-3 p-3">
      <Link href="/chat" className="button" onClick={onNewChat}>
        New chat
      </Link>
      {error && <RequestProblem error={error} retry={onRetry} />}
      {conversations === null && !error && (
        <div role="status" className="flex flex-col gap-2">
          <span className="sr-only">Loading conversations</span>
          {[0, 1, 2].map((row) => (
            <div key={row} className="h-12 rounded-md bg-line opacity-60" />
          ))}
        </div>
      )}
      {conversations?.length === 0 && (
        <p className="px-1 text-sm text-muted">Your conversations will appear here.</p>
      )}
      <ul className="min-h-0 flex-1 overflow-y-auto">
        {conversations?.map((conversation) => {
          const current = conversation.id === currentId;
          return (
            <li key={conversation.id}>
              <Link
                href={`/chat/${conversation.id}`}
                prefetch={false}
                aria-current={current ? "page" : undefined}
                onClick={onChoose}
                className={`block rounded-md px-3 py-2 ${current ? "bg-own" : "hover:bg-page"}`}
              >
                <span className="block truncate">{conversation.title}</span>
                <time dateTime={conversation.last_message_at} className="text-xs text-muted">
                  {new Date(conversation.last_message_at).toLocaleString([], {
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}
                </time>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
