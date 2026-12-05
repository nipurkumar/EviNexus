import { resolve } from "node:path";
import type { NextConfig } from "next";

const upstream = process.env.EVINEXUS_API_ORIGIN;
const api = upstream ? new URL(upstream) : null;
if (api && (!["http:", "https:"].includes(api.protocol) || api.username || api.password ||
  api.pathname !== "/" || api.search || api.hash)) {
  throw new Error("EVINEXUS_API_ORIGIN must be an HTTP(S) origin.");
}

const config: NextConfig = {
  turbopack: { root: resolve(__dirname, "../..") },
  poweredByHeader: false,
  output: process.env.EVINEXUS_STANDALONE === "1" ? "standalone" : undefined,
  experimental: { proxyClientMaxBodySize: 268435456 },
  async rewrites() {
    return api ? [{ source: "/api/v1/:path*", destination: `${api.origin}/api/v1/:path*` }] : [];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
      {
        source: "/app/:path*",
        headers: [{ key: "Cache-Control", value: "private, no-store" }],
      },
    ];
  },
};

export default config;
