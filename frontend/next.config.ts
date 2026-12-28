import type { NextConfig } from "next";

const isProd = process.env.NODE_ENV === "production";

function resolveApiOrigin(raw: string | undefined): string | null {
  if (!raw || !raw.trim()) return null;
  try {
    return new URL(raw.trim()).origin;
  } catch {
    return null;
  }
}

const configuredApiOrigin = resolveApiOrigin(process.env.NEXT_PUBLIC_API_URL);
const connectSources = new Set<string>(["'self'"]);
if (configuredApiOrigin) {
  connectSources.add(configuredApiOrigin);
}
if (!isProd) {
  connectSources.add("http://localhost:8000");
  connectSources.add("http://127.0.0.1:8000");
}

const scriptSrc = isProd
  ? "script-src 'self' 'unsafe-inline'"
  : "script-src 'self' 'unsafe-inline' 'unsafe-eval'";

const cspHeader = [
  "default-src 'self'",
  scriptSrc,
  "style-src 'self' 'unsafe-inline'",
  "font-src 'self' data: https://fonts.gstatic.com",
  "img-src 'self' data: https://avatars.githubusercontent.com",
  `connect-src ${Array.from(connectSources).join(" ")}`,
  "object-src 'none'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

const nextConfig: NextConfig = {
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "Content-Security-Policy", value: cspHeader },
          {
            key: "Strict-Transport-Security",
            value: "max-age=63072000; includeSubDomains; preload",
          },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
