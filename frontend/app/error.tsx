"use client";

export default function ErrorPage({ retry }: { error: unknown; retry: () => void }) {
  return (
    <main className="mx-auto max-w-lg p-6">
      <h1 className="text-xl font-semibold">Something went wrong</h1>
      <p className="mt-2 text-muted">The page could not be shown.</p>
      <button type="button" className="button mt-4" onClick={retry}>
        Try again
      </button>
    </main>
  );
}
