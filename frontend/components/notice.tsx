import Link from "next/link";
import type { ReactNode } from "react";
import type { ApiError } from "@/lib/api";

/** An error with an optional next step. */
export function Notice({
  message,
  traceId,
  children,
}: {
  message: string;
  traceId?: string | null;
  children?: ReactNode;
}) {
  return (
    <div role="alert" className="rounded-md bg-problem-bg p-3 text-problem">
      <p>{message}</p>
      {children && <div className="mt-2 flex flex-wrap gap-2">{children}</div>}
      {traceId && <p className="mt-2 text-xs break-all">Trace ID: {traceId}</p>}
    </div>
  );
}

export function SignInAgain({ traceId }: { traceId?: string | null }) {
  return (
    <Notice message="Your session has ended." traceId={traceId}>
      <Link href="/sign-in" className="button">
        Sign in again
      </Link>
    </Notice>
  );
}

/** Shows a failed request, with a link to sign in when the session has ended. */
export function RequestProblem({ error, retry }: { error: ApiError; retry?: () => void }) {
  if (error.status === 401) return <SignInAgain traceId={error.traceId} />;
  return (
    <Notice message={error.message} traceId={error.traceId}>
      {retry && (
        <button type="button" className="button" onClick={retry}>
          Try again
        </button>
      )}
    </Notice>
  );
}
