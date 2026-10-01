import type { NextConfig } from "next";
import { assertProductionApiBaseUrl } from "./src/lib/api-base-url";

const isProd = process.env.NODE_ENV === "production";
const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

if (isProd) assertProductionApiBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL, process.env.NEXT_E2E_ALLOW_LOCAL_API === "1");

// Enforced now: only directives that cannot break a page that works today —
// no framing (the admin panel must never be embeddable elsewhere), no
// injected <base>, no plugins.
const ENFORCED_CSP = ["frame-ancestors 'none'", "base-uri 'self'", "object-src 'none'"].join("; ");

// The full resource policy ships as Report-Only first. Next.js needs inline
// scripts (the theme no-flash script, hydration data) and Razorpay Checkout,
// Google Sign-In, Cloudinary and the Google Maps embed each load third-party
// content, so enforcing this blind risks breaking checkout. Watch the
// browser console / a report endpoint for violations across the real flows,
// then promote it to `Content-Security-Policy`.
const REPORT_ONLY_CSP = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline' https://checkout.razorpay.com https://accounts.google.com",
  "style-src 'self' 'unsafe-inline' https://accounts.google.com",
  "img-src 'self' data: blob: https://res.cloudinary.com https://*.googleusercontent.com",
  "font-src 'self' data:",
  `connect-src 'self' ${apiBaseUrl} https://lumberjack.razorpay.com https://accounts.google.com`,
  "frame-src https://api.razorpay.com https://checkout.razorpay.com https://accounts.google.com https://www.google.com",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "object-src 'none'",
].join("; ");

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Content-Security-Policy", value: ENFORCED_CSP },
  { key: "Content-Security-Policy-Report-Only", value: REPORT_ONLY_CSP },
  // HSTS over plain-HTTP localhost would pin the browser to HTTPS for it.
  ...(isProd ? [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }] : []),
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  images: {
    loader: "custom",
    loaderFile: "./src/lib/media/cloudinary-loader.ts",
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
