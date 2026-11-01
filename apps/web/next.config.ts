import type { NextConfig } from "next";

/**
 * The browser only ever talks to this Next.js origin. Requests to /api/v1/* are
 * rewritten server-side to the FastAPI backend, so auth cookies stay first-party
 * (see docs/DECISIONS.md ADR-002). The backend URL is a server-only variable.
 */
function apiInternalUrl(): string {
  const value = process.env.API_INTERNAL_URL;
  if (value) {
    return value.replace(/\/+$/, "");
  }
  if (process.env.NODE_ENV === "production") {
    throw new Error(
      "API_INTERNAL_URL must be set for production builds (e.g. https://<service>.onrender.com).",
    );
  }
  return "http://localhost:8000";
}

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Keep the development-only Next.js button away from the sidebar's user menu.
  devIndicators: { position: "bottom-right" },
  async rewrites() {
    const backend = apiInternalUrl();
    // Returned as an array, these are "afterFiles" rewrites: real routes win, so the
    // handler at src/app/api/v1/internal/[[...slug]]/route.ts keeps job endpoints private.
    return [{ source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
