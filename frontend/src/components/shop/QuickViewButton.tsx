"use client";

import Link from "next/link";
import { useEffect, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { getProductDetail } from "@/lib/api/catalog";
import type { ProductDetail } from "@/lib/api/catalog";
import { useLang, useT } from "@/lib/i18n/LangProvider";
import { Gallery } from "./Gallery";
import { PurchasePanel } from "./PurchasePanel";

/** The design's quick-view hover icon, built on real data rather than a
 * placeholder preview: fetching the same `GET /products/{slug}` the PDP
 * itself uses, then rendering that product's actual `Gallery` and
 * `PurchasePanel` (variant picker, price, add-to-cart, wishlist heart —
 * all already real) inside a dialog. Nothing here is a stand-in; it's
 * the PDP's own machinery reused instead of navigating away. */
export function QuickViewButton({ slug }: { slug: string }) {
  const t = useT();
  const lang = useLang();
  const [open, setOpen] = useState(false);
  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open]);

  async function handleOpen(event: MouseEvent) {
    event.preventDefault();
    event.stopPropagation();
    setOpen(true);
    if (product || isLoading) return;
    setIsLoading(true);
    setError(null);
    try {
      setProduct(await getProductDetail(slug, lang));
    } catch {
      setError(t("pdp.quick_view_error"));
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        aria-label={t("pdp.quick_view")}
        className="absolute right-2 top-11 z-10 rounded-full bg-surface/90 p-1.5 text-sm leading-none text-ink-soft shadow-sm transition-colors hover:bg-surface"
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7Z" />
          <circle cx="12" cy="12" r="3" />
        </svg>
      </button>

      {open &&
        createPortal(
          // Rendered into `document.body` rather than in place — in
          // place, this dialog sits inside ProductCard's own outer
          // `<Link>` (the whole card is a link to the PDP), and its
          // "View full details" link would end up an `<a>` nested inside
          // that `<a>`: invalid HTML, and a real hydration error caught
          // live during F15 verification, not a hypothetical one.
          <div
            role="dialog"
            aria-modal="true"
            aria-label={product ? product.name : t("pdp.quick_view")}
            className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
            onClick={(event) => {
              event.preventDefault();
              setOpen(false);
            }}
          >
            <div
              className="relative flex max-h-[90vh] w-full max-w-3xl flex-col gap-5 overflow-y-auto rounded-xl bg-surface p-5 sm:flex-row"
              onClick={(event) => event.stopPropagation()}
            >
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label={t("pdp.close_quick_view")}
                className="absolute right-4 top-4 z-10 rounded-full border border-line bg-surface p-1.5 text-ink-soft hover:border-accent"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                  <line x1="18" y1="6" x2="6" y2="18" />
                  <line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>

              {isLoading && <p className="w-full py-16 text-center text-sm text-ink-soft">{t("common.loading")}</p>}
              {error && <p className="w-full py-16 text-center text-sm text-danger">{error}</p>}

              {product && (
                <>
                  <div className="sm:w-1/2">
                    <Gallery images={product.images} alt={product.name} />
                  </div>
                  <div className="flex flex-1 flex-col gap-4 pt-6 sm:pt-1">
                    <h2 className="font-serif text-xl font-semibold text-ink">{product.name}</h2>
                    <PurchasePanel basePrice={product.base_price} variants={product.variants} />
                    <Link href={`/products/${product.slug}`} className="text-sm font-medium text-accent underline underline-offset-2">
                      {t("pdp.view_details")}
                    </Link>
                  </div>
                </>
              )}
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
