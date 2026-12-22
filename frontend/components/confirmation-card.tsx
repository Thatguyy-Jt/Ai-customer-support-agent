import { useEffect, useRef } from "react";
import type { PendingAction } from "@/lib/types";

const TITLES: Record<PendingAction["kind"], string> = {
  return_request: "Confirm your return request",
  support_ticket: "Confirm your support ticket",
};

export function ConfirmationCard({
  action,
  busy,
  disabled,
  onConfirm,
  onCancel,
}: {
  action: PendingAction;
  /** Which button is working, if any. */
  busy: "confirm" | "cancel" | null;
  disabled: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const card = useRef<HTMLElement>(null);
  useEffect(() => card.current?.focus(), [action.id]);
  const expires = new Date(action.expires_at).toLocaleTimeString([], { timeStyle: "short" });
  const blocked = disabled || busy !== null;

  return (
    <section
      ref={card}
      tabIndex={-1}
      aria-labelledby="confirmation-title"
      className="rounded-lg border-2 border-accent bg-panel p-4"
    >
      <h2 id="confirmation-title" className="font-semibold">
        {TITLES[action.kind]}
      </h2>
      <p className="mt-1 font-medium">Nothing has been submitted yet.</p>
      <p className="mt-3 wrap-anywhere whitespace-pre-wrap">{action.summary}</p>
      <p className="mt-3 text-sm text-muted">Expires at {expires}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          className="button button-main"
          disabled={blocked}
          onClick={onConfirm}
        >
          {busy === "confirm" ? "Submitting…" : "Confirm"}
        </button>
        <button type="button" className="button" disabled={blocked} onClick={onCancel}>
          {busy === "cancel" ? "Cancelling…" : "Cancel"}
        </button>
      </div>
    </section>
  );
}
