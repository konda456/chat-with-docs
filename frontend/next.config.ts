import type { NextConfig } from "next";

// The browser only talks to Next.js. /api/* is proxied to Django, so auth cookies are
// first-party (httpOnly, SameSite=Lax) and no CORS is needed.
const API_ORIGIN = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  turbopack: { root: __dirname },
  agentRules: false,
  experimental: {
    // Proxied uploads: default cap is 10 MB; the backend enforces MAX_UPLOAD_MB (25 by default).
    proxyClientMaxBodySize: "30mb",
    // Grounded answers can take a while on large contexts.
    proxyTimeout: 120_000,
    // Don't let `next dev` write AGENTS.md into the repo.
    agentUpgrade: false,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` }];
  },
};

export default nextConfig;
