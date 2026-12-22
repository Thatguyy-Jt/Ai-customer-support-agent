import type { ReactNode } from "react";
import { ChatApp } from "@/components/chat-app";

// Stays in place while the address changes, so a new conversation keeps its messages.
// The pages below only check sign-in. The API checks it again for all data.
export default function ChatLayout({ children }: { children: ReactNode }) {
  return (
    <>
      {children}
      <ChatApp />
    </>
  );
}
