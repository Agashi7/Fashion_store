/**
 * Temporary placeholder — the real product listing page (Server Component,
 * per the spec's "Server Components for SEO-critical listing/detail
 * pages") lands in Phase F2. This exists only so `npm run dev`/`build`
 * has a working route while F1's foundation pieces (API client, auth,
 * i18n) are wired up first.
 */
export default function Home() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-2 p-12 text-center">
      <h1 className="text-2xl font-semibold">Kovilpatti Silks</h1>
      <p className="text-[var(--color-ink-soft)]">Storefront under construction — Phase F1 (Foundation).</p>
    </main>
  );
}
