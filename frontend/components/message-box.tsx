import type { KeyboardEvent, RefObject } from "react";

const MAX_LENGTH = 2000;
const SHOW_COUNT_FROM = 1800;

export function MessageBox({
  value,
  onChange,
  onSend,
  disabled,
  inputRef,
}: {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  disabled: boolean;
  inputRef: RefObject<HTMLTextAreaElement | null>;
}) {
  function onKeyDown(event: KeyboardEvent) {
    // Enter also accepts a suggestion while composing, for example in Japanese.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onSend();
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSend();
      }}
    >
      <div className="flex items-end gap-2">
        <label htmlFor="message" className="sr-only">
          Your message
        </label>
        <textarea
          id="message"
          ref={inputRef}
          rows={2}
          maxLength={MAX_LENGTH}
          value={value}
          disabled={disabled}
          placeholder="Ask about an order, a delivery, or a return"
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={onKeyDown}
          className="max-h-48 min-h-11 min-w-0 flex-1 resize-none rounded-md border border-line bg-panel px-3 py-2 text-base placeholder:text-muted disabled:opacity-60"
        />
        <button type="submit" className="button button-main" disabled={disabled || !value.trim()}>
          Send
        </button>
      </div>
      {value.length >= SHOW_COUNT_FROM && (
        <p className="mt-1 text-sm text-muted">
          {value.length} of {MAX_LENGTH} characters
        </p>
      )}
    </form>
  );
}
