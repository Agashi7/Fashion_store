import type { NextConfig } from "next";
import { assertProductionApiBaseUrl } from "./src/lib/api-base-url";

const isProd = process.env.NODE_ENV === "production";
const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

if (isProd) assertProductionApiBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL, process.env.NEXT_E2E_ALLOW_LOCAL_API === "1");

// The full resource policy. Enforced in production builds; `CSP_REPORT_ONLY=1`
// (read when the server starts) is the kill switch that downgrades it to
// Report-Only without a code change, should a third-party widget ever need a
// host this list is missing.
//
// Honest limits: `script-src` keeps 'unsafe-inline' because Next inlines its
// hydration payload on statically rendered pages, and a nonce would force
// every page to render dynamically. The policy still blocks third-party
// script hosts, framing, plugins, <base> and form hijacking, and it limits
// where the page may send data (`connect-src`) — the e2e suite fails on any
// violation. Razorpay and Google are allowed by host and are only exercised
// against stand-ins in CI, so confirm both once on staging with real keys.
// Development additionally needs 'unsafe-eval' (React refresh) and ws:.
const RAZORPAY = "https://*.razorpay.com";
const GOOGLE_SIGN_IN = "https://accounts.google.com";
const FULL_CSP = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isProd ? "" : " 'unsafe-eval'"} ${RAZORPAY} ${GOOGLE_SIGN_IN}`,
  `style-src 'self' 'unsafe-inline' ${GOOGLE_SIGN_IN}`,
  `img-src 'self' data: blob: https://res.cloudinary.com https://*.googleusercontent.com ${RAZORPAY}`,
  "font-src 'self' data:",
  `connect-src 'self' ${RAZORPAY} ${GOOGLE_SIGN_IN}${isProd ? "" : " ws: wss:"}`,
  `frame-src ${RAZORPAY} ${GOOGLE_SIGN_IN} https://www.google.com`,
  "form-action 'self'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "object-src 'none'",
].join("; ");

// Always enforced, in every environment: cannot break a working page.
const BASELINE_CSP = ["frame-ancestors 'none'", "base-uri 'self'", "object-src 'none'"].join("; ");
const enforceFullCsp = isProd && process.env.CSP_REPORT_ONLY !== "1";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Content-Security-Policy", value: enforceFullCsp ? FULL_CSP : BASELINE_CSP },
  ...(enforceFullCsp ? [] : [{ key: "Content-Security-Policy-Report-Only", value: FULL_CSP }]),
  // HSTS over plain-HTTP localhost would pin the browser to HTTPS for it.
  ...(isProd ? [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }] : []),
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  images: {
    loader: "custom",
    loaderFile: "./src/lib/media/cloudinary-loader.ts",
  },
  // F78: the browser only ever talks to its own origin; `/api/v1/*` is proxied
  // to the backend so the httpOnly session cookies are first-party and no
  // CORS or third-party-cookie rules apply. Production should route `/api/`
  // to the backend in nginx (deploy/nginx.conf) so requests never touch this
  // Node process; this rewrite is what development and e2e use.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${apiBaseUrl}/api/v1/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
