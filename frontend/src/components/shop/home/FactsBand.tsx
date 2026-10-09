import type { TFunction } from "@/lib/i18n/translate";
import { cashIcon, chatIcon, returnIcon, truckIcon } from "./icons";

/** Delivery, payment, returns and support in one line: the facts a first-time
 * buyer checks before anything else. Runs edge to edge (escaping the shop
 * layout's container) and brings its own inner container back. */
export function FactsBand({ t }: { t: TFunction }) {
  const facts = [
    { icon: truckIcon(), label: t("home.fact_delivery") },
    { icon: cashIcon(), label: t("home.fact_cod") },
    { icon: returnIcon(), label: t("home.fact_returns") },
    { icon: chatIcon(), label: t("home.fact_support") },
  ];
  return (
    <section className="full-bleed border-y border-line" aria-label={t("home.facts_label")}>
      <ul className="mx-auto grid w-full max-w-6xl grid-cols-1 gap-x-6 gap-y-4 px-4 py-5 sm:grid-cols-2 lg:flex lg:justify-between">
        {facts.map((fact) => (
          <li key={fact.label} className="flex items-center gap-3 text-[15px] font-medium text-ink">
            <span className="shrink-0 text-accent">{fact.icon}</span>
            {fact.label}
          </li>
        ))}
      </ul>
    </section>
  );
}
