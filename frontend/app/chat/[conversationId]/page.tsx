import { auth } from "@clerk/nextjs/server";

export default async function ConversationPage() {
  await auth.protect();
  return null;
}
