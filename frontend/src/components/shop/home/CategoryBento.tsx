import Link from "next/link";
import type { CategoryTreeNode, ProductListItem } from "@/lib/api/catalog";
import { Countdown } from "@/components/shop/Countdown";
import type { TFunction } from "@/lib/i18n/translate";
import { Fabric, type FabricKind, type FabricTone } from "./Fabric";
import { ImageSlot } from "./ImageSlot";

const FABRICS: [FabricKind, FabricTone][] = [
  ["saree", "teal"],
  ["check", "pale"],
  ["stripe", "sage"],
];

// Column spans per cell, by how many cells there are. The grid has exactly as
// many cells as it has content: no empty tile is ever drawn.
const SPANS: Record<number, string[]> = {
  1: ["sm:col-span-2 lg:col-span-12"],
  2: ["sm:col-span-2 lg:col-span-7", "sm:col-span-2 lg:col-span-5"],
  3: ["sm:col-span-2 lg:col-span-7", "lg:col-span-5", "sm:col-span-2 lg:col-span-12"],
  4: ["sm:col-span-2 lg:col-span-7", "lg:col-span-5", "lg:col-span-5", "sm:col-span-2 lg:col-span-7"],
};

type Cell = { kind: "category"; node: CategoryTreeNode; index: number } | { kind: "deal" };

/** The first three top-level categories plus, when there is one, the month's
 * best discount as a dark cell. Order puts the deal third so the big and
 * small cells alternate down the grid. */
export function CategoryBento({
  categories,
  deal,
  dealEndIso,
  dealEndLabel,
  t,
}: {
  categories: CategoryTreeNode[];
  deal: ProductListItem | null;
  dealEndIso: string;
  dealEndLabel: string;
  t: TFunction;
}) {
  const top = categories.slice(0, 3).map((node, index) => ({ kind: "category" as const, node, index }));
  const cells: Cell[] = deal ? [...top.slice(0, 2), { kind: "deal" }, ...top.slice(2)] : top;
  if (cells.length === 0) return null;
  const spans = SPANS[cells.length];

  return (
    <section className="home-reveal pt-24 sm:pt-32" aria-labelledby="home-categories">
      <h2 id="home-categories" className="mb-10 font-display text-3xl font-semibold tracking-[-0.03em] text-ink text-balance sm:text-4xl">
        {t("nav.shop_by_category")}
      </h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-12 lg:auto-rows-[minmax(20rem,auto)]">
        {cells.map((cell, i) => {
          if (cell.kind === "deal" && deal) {
            return (
              <div
                key="deal"
                className={`weave flex min-h-[20rem] flex-col justify-between rounded-2xl bg-panel-dark p-8 text-white ${spans[i]}`}
              >
                <div>
                  <h3 className="max-w-[12ch] font-display text-3xl font-semibold leading-[1.08] tracking-[-0.03em] [&:lang(ta)]:max-w-none [&:lang(ta)]:text-2xl">{t("home.deal_of_month")}</h3>
                  <p className="mt-3 max-w-[28ch] text-[17px] leading-snug text-white/75">
                    {t("home.deal_body", {
                      name: deal.name,
                      percent: Math.round(deal.max_discount_percent),
                      date: dealEndLabel,
                    })}
                  </p>
                </div>
                <div className="flex flex-col items-start gap-5">
                  <Countdown deadlineIso={dealEndIso} />
                  <Link
                    href={`/products/${deal.slug}`}
                    className="inline-flex min-h-12 items-center whitespace-nowrap rounded-xl bg-surface px-6 text-base font-semibold text-ink transition-[transform,background-color] hover:bg-line active:scale-[0.97]"
                  >
                    {t("home.shop_the_deal")}
                  </Link>
                </div>
              </div>
            );
          }
          if (cell.kind !== "category") return null;
          const [kind, tone] = FABRICS[cell.index % FABRICS.length];
          return (
            <Link
              key={cell.node.id}
              href={`/products?category_id=${cell.node.id}`}
              className={`group flex min-h-[20rem] flex-col overflow-hidden rounded-2xl bg-surface ${spans[i]}`}
            >
              <ImageSlot
                src={cell.node.banner_image_url}
                alt=""
                sizes="(min-width: 1024px) 55vw, 100vw"
                className="min-h-0 flex-1 rounded-none"
                fallback={<Fabric kind={kind} tone={tone} />}
              />
              <span className="block px-5 pb-[1.125rem] pt-4">
                <span className="block font-display text-2xl font-semibold leading-tight tracking-[-0.03em] text-ink">{cell.node.name}</span>
                {cell.node.description && <span className="mt-0.5 line-clamp-1 block text-[15px] text-ink-soft">{cell.node.description}</span>}
              </span>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
