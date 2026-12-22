import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-lg p-6">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <Link href="/chat" className="button mt-4">
        Start a new chat
      </Link>
    </main>
  );
}
