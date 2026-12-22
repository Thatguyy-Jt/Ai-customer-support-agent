import { auth } from "@clerk/nextjs/server";

export default async function NewChatPage() {
  await auth.protect();
  return null;
}
