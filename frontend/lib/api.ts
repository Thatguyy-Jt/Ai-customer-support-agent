import type {
  CancelResult,
  ChatReply,
  ConfirmResult,
  Conversation,
  ConversationList,
  ErrorBody,
  Me,
} from "./types";

const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");
// Replies can take up to a minute.
const CHAT_TIMEOUT_MS = 90_000;
const TIMEOUT_MS = 20_000;

/** A failed request. The message is safe to show. */
export class ApiError extends Error {
  constructor(
    /** 0 when there was no usable answer. */
    readonly status: number,
    readonly code: string,
    message: string,
    readonly traceId: string | null = null,
  ) {
    super(message);
  }

  /** The request may or may not have worked. */
  get outcomeUnknown(): boolean {
    return this.status === 0 || this.status === 500;
  }
}

function noAnswer(): ApiError {
  return new ApiError(0, "no_answer", "The support service could not be reached.");
}

export function toApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : noAnswer();
}

async function errorFrom(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as ErrorBody;
    return new ApiError(response.status, body.error.code, body.error.message, body.trace_id);
  } catch {
    return noAnswer(); // Not from our API, for example a proxy's error page.
  }
}

/** Every request gets a fresh token from Clerk. Tokens are never stored. */
export function createApi(getToken: () => Promise<string | null>) {
  async function request<T>(path: string, options: { body?: unknown; timeout?: number } = {}) {
    const { body, timeout = TIMEOUT_MS } = options;
    try {
      const token = await getToken();
      if (!token) throw new ApiError(401, "unauthorized", "Please sign in.");
      const response = await fetch(API_URL + path, {
        method: body === undefined ? "GET" : "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: "no-store",
        signal: AbortSignal.timeout(timeout),
      });
      if (!response.ok) throw await errorFrom(response);
      return (await response.json()) as T;
    } catch (error) {
      throw toApiError(error);
    }
  }

  return {
    me: () => request<Me>("/me"),
    conversations: () => request<ConversationList>("/conversations"),
    conversation: (id: string) => request<Conversation>(`/conversations/${encodeURIComponent(id)}`),
    send: (message: string, conversationId: string | null) =>
      request<ChatReply>("/chat", {
        body: { message, conversation_id: conversationId },
        timeout: CHAT_TIMEOUT_MS,
      }),
    confirm: (actionId: string) =>
      request<ConfirmResult>(`/actions/${encodeURIComponent(actionId)}/confirm`, { body: {} }),
    cancel: (actionId: string) =>
      request<CancelResult>(`/actions/${encodeURIComponent(actionId)}/cancel`, { body: {} }),
  };
}

export type Api = ReturnType<typeof createApi>;
