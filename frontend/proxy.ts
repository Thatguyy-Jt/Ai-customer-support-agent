import { clerkMiddleware } from "@clerk/nextjs/server";

// Only makes the session available. Each page checks sign-in itself.
export default clerkMiddleware({ signInUrl: "/sign-in" });

export const config = {
  matcher: [
    // Everything except Next.js internals and static files.
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/__clerk/(.*)",
  ],
};
