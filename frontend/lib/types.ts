// What the API returns. A backend test checks that these fields match it.

export interface Me {
  name: string;
  role: string;
  trace_id: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  last_message_at: string;
}

export interface ConversationList {
  conversations: ConversationSummary[];
  trace_id: string;
}

export interface Message {
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface PendingAction {
  id: string;
  kind: "return_request" | "support_ticket";
  summary: string;
  expires_at: string;
}

export interface Conversation {
  conversation_id: string;
  messages: Message[];
  pending_action: PendingAction | null;
  trace_id: string;
}

export interface ChatReply {
  conversation_id: string;
  reply: string;
  // Anything other than "answered" means the reply is a fixed, safe message.
  outcome: "answered" | "limit_reached" | "refused" | "unavailable" | "failed";
  pending_action: PendingAction | null;
  trace_id: string;
}

export interface ConfirmResult {
  status: "confirmed";
  kind: PendingAction["kind"];
  reference: string;
  record_status: string;
  message: string;
  trace_id: string;
}

export interface CancelResult {
  status: "cancelled";
  kind: PendingAction["kind"];
  message: string;
  trace_id: string;
}

export interface ErrorBody {
  error: { code: string; message: string };
  trace_id: string;
}
