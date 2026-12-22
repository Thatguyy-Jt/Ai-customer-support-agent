import { SignIn } from "@clerk/nextjs";

export default function SignInPage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-4">
      <div className="text-center">
        <h1 className="text-2xl font-semibold">Example Store support</h1>
        <p className="mt-1 text-muted">Sign in to ask about your orders.</p>
      </div>
      <SignIn withSignUp={false} />
      <p className="max-w-sm text-center text-sm text-muted">
        This is a demo. The store, its customers, and its orders are fictional.
      </p>
    </main>
  );
}
