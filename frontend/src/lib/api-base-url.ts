/** Build-time guard for NEXT_PUBLIC_API_BASE_URL (used by next.config.ts).
 * Throws on anything a real release must not ship with. The only exception is
 * the e2e suite, which builds the production bundle against a loopback API and
 * must opt in (`allowLoopbackHttp`); non-loopback http is never accepted. */
export function assertProductionApiBaseUrl(configured: string | undefined, allowLoopbackHttp = false): void {
  if (!configured) throw new Error("NEXT_PUBLIC_API_BASE_URL is required for production builds");
  const url = new URL(configured);
  const loopbackHttp = allowLoopbackHttp && url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname);
  if ((url.protocol !== "https:" && !loopbackHttp) || url.username || url.password || url.pathname !== "/" || url.search || url.hash) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL must be an HTTPS origin without a path or credentials");
  }
  if (configured.endsWith("/")) throw new Error("NEXT_PUBLIC_API_BASE_URL must not have a trailing slash");
}
