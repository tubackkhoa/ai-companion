import type { NextConfig } from "next";

// The browser only ever talks to this origin. /api/* is proxied to FastAPI so auth cookies are
// first-party (httpOnly, SameSite=Lax) and no secrets or backend URLs reach client code.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // gzip would buffer the SSE chat stream
  compress: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(self), geolocation=()" },
        ],
      },
    ];
  },
};

export default config;
