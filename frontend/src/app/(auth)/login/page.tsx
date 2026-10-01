import { ImageWithFallback } from "@/components/ImageWithFallback";
import Link from "next/link";
import { Suspense } from "react";
import { listActiveBanners } from "@/lib/api/banners";
import { listProducts } from "@/lib/api/catalog";
import { getT } from "@/lib/i18n/server";
import { LoginForm } from "./LoginForm";

// Live banner/product data, not something to bake in at build time — same
// reasoning as the home page (page.tsx's own note): a stale photo panel
// would be a small, silent lie about what's actually in the shop right
// now. `useSearchParams()` inside LoginForm already forces this route out
// of static rendering too, but that's implicit and scoped to the child
// boundary — spelling it out here is what actually documents *why*.
export const dynamic = "force-dynamic";

/** The right-hand panel's photo is real store content — the same active
 * promotional banner the home page hero shows, or (when no banner is
 * running) a genuine new-arrival product photo — never a stock model
 * shot standing in for the brand. `null` means neither exists yet, and
 * the panel falls back to a plain colour field rather than fabricating
 * an image. */
async function getPanelPhoto(): Promise<{ imageUrl: string; headline: string } | null> {
  const banners = await listActiveBanners();
  if (banners.length > 0) {
    return { imageUrl: banners[0].image_url, headline: banners[0].title };
  }
  const newArrivals = await listProducts({ sort: "newest", limit: 1 });
  const product = newArrivals.items[0];
  if (product?.primary_image_url) {
    return { imageUrl: product.primary_image_url, headline: product.name };
  }
  return null;
}

export default async function LoginPage() {
  const { t } = await getT();
  const photo = await getPanelPhoto();

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <div className="relative flex flex-1 flex-col items-center justify-center px-4 py-12 sm:px-10">
        {/* No site header on this page (it's deliberately chrome-free, see
            AGENTS/README) — this is the shopper's one way back to the
            storefront rather than a dead end. */}
        <Link
          href="/"
          className="absolute left-4 top-4 font-serif text-lg font-semibold text-ink sm:left-10 sm:top-8"
        >
          Kovilpatti Silks
        </Link>
        <Suspense fallback={null}>
          <LoginForm />
        </Suspense>
      </div>

      <div className="relative hidden flex-1 bg-panel-dark lg:block">
        {/* Falls back to the panel's own dark fill, which the
            overlaid headline already reads against (F40). */}
        <ImageWithFallback
          src={photo?.imageUrl}
          alt=""
          fill
          sizes="50vw"
          className="object-cover"
          priority
        />
        <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-black/10 to-transparent" />
        <div className="absolute inset-x-0 bottom-0 p-10">
          <p className="font-serif text-3xl font-semibold leading-tight text-white">
            {photo?.headline ?? "Kovilpatti Silks"}
          </p>
          <p className="mt-2 text-sm text-white/80">
            {t("login.panel_blurb")}
          </p>
        </div>
      </div>
    </div>
  );
}
