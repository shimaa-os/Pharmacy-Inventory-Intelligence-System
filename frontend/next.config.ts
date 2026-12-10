import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The Playwright smoke test and the README use 127.0.0.1; Next dev treats only localhost as its
  // own origin and blocks dev assets (including hydration) from other hostnames without this.
  allowedDevOrigins: ["127.0.0.1"],
  // The Compose `web` image runs the minimal standalone server (plan batch D).
  output: "standalone",
};

export default nextConfig;
