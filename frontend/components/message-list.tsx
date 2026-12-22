import type { Message } from "@/lib/types";

export interface ShownMessage {
  role: Message["role"];
  content: string;
  /** The reply is a fixed message that says the agent could not answer. */
  problem?: boolean;
}

/** Content is always plain text, so a reply cannot add links, images, or scripts. */
export function MessageList({ messages, waiting }: { messages: ShownMessage[]; waiting: boolean }) {
  return (
    <ol className="flex flex-col gap-4">
      {messages.map((message, index) => {
        const own = message.role === "user";
        const look = own
          ? "self-end bg-own"
          : message.problem
            ? "self-start border border-problem bg-problem-bg"
            : "self-start border border-line bg-panel";
        return (
          <li key={index} className={`max-w-[min(85%,42rem)] rounded-lg px-4 py-3 ${look}`}>
            <p className="mb-1 text-xs font-medium text-muted">
              {own ? "You" : "Support assistant"}
            </p>
            {message.problem && (
              <p className="font-medium text-problem">Your question was not answered</p>
            )}
            <p className="wrap-anywhere whitespace-pre-wrap">{message.content}</p>
          </li>
        );
      })}
      {waiting && <li className="self-start px-4 text-muted">Looking into it…</li>}
    </ol>
  );
}
