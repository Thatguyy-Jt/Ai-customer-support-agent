import type { NextConfig } from "next";

const config: NextConfig = {
  poweredByHeader: false,
  env: {
    // Without keys, Clerk would create a temporary application online. Show an error instead.
    NEXT_PUBLIC_CLERK_KEYLESS_DISABLED: "1",
  },
};

export default config;
