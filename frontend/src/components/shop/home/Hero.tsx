import Link from "next/link";
import type { CSSProperties } from "react";
import type { Banner } from "@/lib/api/banners";
import type { CategoryTreeNode, ProductListItem } from "@/lib/api/catalog";
import type { TFunction } from "@/lib/i18n/translate";
import { Fabric } from "./Fabric";
import { ImageSlot } from "./ImageSlot";

interface HeroPanel {
  key: string;
  caption: string;
  href: string;
  imageUrl: string | null;
}

/** Banners first (an owner-run campaign is the point of the slot), then real
 * top-level categories with their own banner image. Every panel links
 * somewhere real; nothing stands in for a photo the store hasn't uploaded
 * except the fabric texture, which is decoration. */
function heroPanels(banners: Banner[], categories: CategoryTreeNode[]): HeroPanel[] {
  const fromBanners = banners.slice(0, 2).map((banner) => ({
    key: `banner-${banner.id}`,
    caption: banner.title,
    href: banner.link_url ?? "/products",
    imageUrl: banner.image_url,
  }));
  const fromCategories = categories.map((category) => ({
    key: `category-${category.id}`,
    caption: category.name,
    href: `/products?category_id=${category.id}`,
    imageUrl: category.banner_image_url,
  }));
  return [...fromBanners, ...fromCategories].slice(0, 2);
}

const rise = (index: number) => ({ "--i": index }) as CSSProperties;

export function Hero({
  banners,
  categories,
  products,
  hasStoryPage,
  t,
}: {
  banners: Banner[];
  categories: CategoryTreeNode[];
  products: ProductListItem[];
  hasStoryPage: boolean;
  t: TFunction;
}) {
  const panels = heroPanels(banners, categories);
  const campaign = banners[0] ?? null;
  const main = panels[0] ?? null;
  const detail = panels[1] ?? null;
  const sizes = "(min-width: 1024px) 22vw, 46vw";

  const mainSlot = (
    <ImageSlot
      src={main?.imageUrl}
      alt={main?.caption ?? ""}
      sizes={sizes}
      eager
      className="h-full"
      fallback={<Fabric kind="saree" tone="teal" />}
    />
  );

  return (
    <section className="grid items-center gap-10 py-10 lg:min-h-[40rem] lg:grid-cols-[7fr_5fr] lg:gap-16 lg:py-14">
      <div>
        <h1
          className="home-rise font-display text-4xl font-semibold leading-[1.04] tracking-[-0.03em] text-ink text-balance sm:text-5xl lg:text-[3.5rem] max-w-[14ch] [&:lang(ta)]:max-w-none [&:lang(ta)]:text-3xl [&:lang(ta)]:sm:text-4xl"
          style={rise(0)}
        >
          {t("home.hero_title")}
        </h1>
        <p className="home-rise mt-6 max-w-[36ch] text-lg leading-relaxed text-ink-soft" style={rise(1)}>
          {t("home.hero_sub")}
        </p>
        <div className="home-rise mt-9 flex flex-wrap items-center gap-x-7 gap-y-2" style={rise(2)}>
          <Link
            href={campaign?.link_url ?? "/products"}
            className="inline-flex min-h-12 items-center whitespace-nowrap rounded-xl bg-accent px-7 text-base font-semibold text-accent-ink transition-[transform,background-color] hover:bg-accent/90 active:scale-[0.97]"
          >
            {t("home.shop_collection")}
          </Link>
          {hasStoryPage && (
            <Link href="/pages/about-us" className="inline-flex min-h-12 items-center font-medium underline underline-offset-[5px] hover:text-accent">
              {t("home.our_story")}
            </Link>
          )}
        </div>
      </div>

      <div className="home-rise grid h-[24rem] grid-cols-[1.15fr_1fr] gap-3 sm:h-[32rem] sm:gap-4 lg:h-[35rem]" style={rise(3)}>
        {main ? (
          <Link href={main.href} className="group block h-full">
            {mainSlot}
          </Link>
        ) : (
          <div className="h-full">{mainSlot}</div>
        )}
        <div className="flex min-h-0 flex-col gap-3 sm:gap-4">
          <div className="mt-6 aspect-[1/1.05] sm:mt-11">
            {detail ? (
              <Link href={detail.href} className="group block h-full">
                <ImageSlot src={detail.imageUrl} alt={detail.caption} sizes={sizes} className="h-full" fallback={<Fabric kind="warp" tone="copper" />} />
              </Link>
            ) : (
              <ImageSlot src={null} alt="" sizes={sizes} className="h-full" fallback={<Fabric kind="warp" tone="copper" />} />
            )}
          </div>
          <div className="min-h-0 flex-1">
            {products[0] ? (
              <Link href={`/products/${products[0].slug}`} className="group block h-full">
                <ImageSlot src={products[0].primary_image_url} alt={products[0].name} sizes={sizes} className="h-full" fallback={<Fabric kind="check" tone="pale" />} />
              </Link>
            ) : (
              <ImageSlot src={null} alt="" sizes={sizes} className="h-full" fallback={<Fabric kind="check" tone="pale" />} />
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
