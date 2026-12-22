"use client";

import { useAuth, useClerk } from "@clerk/nextjs";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { type ApiError, createApi, toApiError } from "@/lib/api";
import type { ConversationSummary, Me } from "@/lib/types";
import { ConversationList } from "./conversation-list";
import { ConversationPane } from "./conversation-pane";
import { RequestProblem, SignInAgain } from "./notice";

function Placeholder() {
  return (
    <p role="status" className="p-6 text-muted">
      Loading…
    </p>
  );
}

export function ChatApp() {
  const { isLoaded, userId } = useAuth();
  if (!isLoaded) return <Placeholder />;
  if (!userId) {
    return (
      <main className="mx-auto max-w-lg p-6">
        <SignInAgain />
      </main>
    );
  }
  // The key clears everything on the screen when another user signs in.
  return <SignedInChat key={userId} />;
}

function SignedInChat() {
  const { getToken } = useAuth();
  const { signOut } = useClerk();
  const router = useRouter();
  const pathname = usePathname();
  const currentId = pathname.match(/^\/chat\/([^/]+)/)?.[1] ?? null;

  const api = useMemo(() => createApi(() => getToken()), [getToken]);
  const [me, setMe] = useState<Me | null>(null);
  const [meError, setMeError] = useState<ApiError | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null);
  const [listError, setListError] = useState<ApiError | null>(null);
  const [listOpen, setListOpen] = useState(false);
  const [newChats, setNewChats] = useState(0);
  // A conversation started here keeps its key, so it stays on the screen once it has an ID.
  const [started, setStarted] = useState<{ id: string; key: string } | null>(null);
  const paneKey =
    currentId === null
      ? `new-${newChats}`
      : started?.id === currentId
        ? started.key
        : currentId;

  const loadMe = useCallback(
    () =>
      api.me().then(
        (result) => {
          setMe(result);
          setMeError(null);
        },
        (error: unknown) => setMeError(toApiError(error)),
      ),
    [api],
  );

  const loadList = useCallback(
    () =>
      api.conversations().then(
        (result) => {
          setConversations(result.conversations);
          setListError(null);
        },
        (error: unknown) => setListError(toApiError(error)),
      ),
    [api],
  );

  useEffect(() => {
    void loadMe();
    void loadList();
  }, [loadMe, loadList]);

  const signOutButton = (
    <button
      type="button"
      className="button"
      onClick={() => void signOut({ redirectUrl: "/sign-in" })}
    >
      Sign out
    </button>
  );

  if (meError?.code === "not_linked") {
    return (
      <main className="mx-auto max-w-lg p-6">
        <h1 className="text-xl font-semibold">{meError.message}</h1>
        <p className="mt-2 mb-4 text-muted">
          You are signed in, but there is no customer record for this account.
        </p>
        {signOutButton}
      </main>
    );
  }
  if (meError) {
    return (
      <main className="mx-auto max-w-lg p-6">
        <RequestProblem error={meError} retry={() => void loadMe()} />
      </main>
    );
  }
  if (!me) return <Placeholder />;

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-2 border-b border-line bg-panel px-3 py-2">
        <button
          type="button"
          className="button md:hidden"
          aria-expanded={listOpen}
          onClick={() => setListOpen(!listOpen)}
        >
          Chats
        </button>
        <span className="hidden font-semibold sm:block">Example Store support</span>
        <span className="min-w-0 flex-1 truncate text-right text-sm text-muted">{me.name}</span>
        {signOutButton}
      </header>
      <div className="flex min-h-0 flex-1">
        {/* On phones, the list and the chat take turns. */}
        <div
          className={`${listOpen ? "block" : "hidden"} w-full border-line bg-panel md:block md:w-72 md:border-r`}
        >
          <ConversationList
            conversations={conversations}
            error={listError}
            currentId={currentId}
            onRetry={() => void loadList()}
            onNewChat={() => {
              setNewChats(newChats + 1);
              setListOpen(false);
            }}
            onChoose={() => setListOpen(false)}
          />
        </div>
        <main className={`${listOpen ? "hidden" : "block"} min-w-0 flex-1 md:block`}>
          <ConversationPane
            key={paneKey}
            api={api}
            conversationId={currentId}
            onCreated={(id) => {
              setStarted({ id, key: paneKey });
              router.replace(`/chat/${id}`);
            }}
            onActivity={() => void loadList()}
          />
        </main>
      </div>
    </div>
  );
}
