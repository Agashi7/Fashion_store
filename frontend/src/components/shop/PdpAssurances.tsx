import { getT } from "@/lib/i18n/server";

/** What a shopper wants to know before pressing "Add to Cart", stated once
 * and plainly. Every line is a real store policy (cash on delivery, the
 * 7-day return window, direct sourcing, WhatsApp support). */
export async function PdpAssurances() {
  const { t } = await getT();
  const items = [
    { key: "pdp.assure_cod" as const, d: "M3 7h18v10H3zM3 11h18M7 15h2" },
    { key: "pdp.assure_returns" as const, d: "M3 12a9 9 0 1 0 3-6.7M3 4v5h5" },
    { key: "pdp.assure_handwoven" as const, d: "M4 6l8-3 8 3v6c0 5-3.5 8.5-8 9-4.5-.5-8-4-8-9V6zM8 12l2.5 2.5L16 9" },
    { key: "pdp.assure_support" as const, d: "M20 15a2 2 0 0 1-2 2H8l-4 4V5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2z" },
  ];
  return (
    <ul className="flex flex-col gap-2.5 rounded-xl border border-line bg-surface p-4 text-sm text-ink-soft">
      {items.map((item) => (
        <li key={item.key} className="flex items-center gap-3">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-accent">
            <path d={item.d} />
          </svg>
          {t(item.key)}
        </li>
      ))}
    </ul>
  );
}
