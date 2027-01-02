// Read at build time: production builds inside the container with the real
// public API address, which the browser calls directly.
const apiOrigin = new URL(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").origin;
const isDev = process.env.NODE_ENV === "development"; // dev tooling needs eval and a websocket

// 'unsafe-inline' scripts stay because Next.js writes inline bootstrap scripts;
// removing it needs a per-request nonce, which would end static prerendering.
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline' https://static.cloudflareinsights.com${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: https://*.tile.openstreetmap.org",
  `connect-src 'self' ${apiOrigin} https://cloudflareinsights.com${isDev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "Strict-Transport-Security", value: "max-age=15552000" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  // No page uses next/image, so the /_next/image optimizer endpoint only
  // adds attack surface (it decodes untrusted image formats via sharp; see
  // the Next.js AVIF RCE advisory, 2026-09). Turning optimization off makes
  // that endpoint inert.
  images: { unoptimized: true },
  // Dev server may be accessed via a LAN IP rather than localhost (e.g. a
  // docker host). Set DEV_ORIGIN_HOST in .env to silence the cross-origin
  // dev warning; harmless if unset.
  allowedDevOrigins: process.env.DEV_ORIGIN_HOST ? [process.env.DEV_ORIGIN_HOST] : [],
};

export default nextConfig;
