import { ImageWithFallback } from "@/components/ImageWithFallback";
import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";
import { ContactForm } from "@/components/shop/ContactForm";
import { StoreMapEmbed } from "@/components/shop/StoreMapEmbed";
import { listActiveBanners } from "@/lib/api/banners";
import { getPublicPage, listPublishedPageSlugs } from "@/lib/api/cms";
import { getPublicStoreContact } from "@/lib/api/settings";
import { getT } from "@/lib/i18n/server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return {
    title: t("contact.page_title"),
    description: t("contact.page_desc"),
    alternates: { canonical: "/contact" },
  };
}

// The E-Shop reference design for this page also has an embedded Google
// Map and a marketing upsell banner. Both are real here, not faked: the
// map is a genuine Maps Embed API iframe against a real admin-set
// address (StoreMapEmbed renders nothing without one), and the banner
// below reuses this store's own real active promotion — the same
// banner data the home page hero shows — rather than the reference
// design's generic "gadget technology" stock copy.
export default async function ContactPage() {
  // CMS content belongs to request time; building a release must not need
  // a live production API or bake a temporary backend outage into the page.
  await connection();
  const { lang, t } = await getT();
  const [page, contact, banners, pages] = await Promise.all([
    getPublicPage("contact-us", lang),
    getPublicStoreContact(),
    listActiveBanners(),
    listPublishedPageSlugs(),
  ]);
  const promoBanner = banners[0] ?? null;

  return (
    <div className="flex flex-col gap-8">
      <StoreMapEmbed address={contact.store_address} title={contact.business_name || t("contact.our_store")} />

      <nav aria-label={t("common.breadcrumb")} className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink-soft">
        <Link href="/" className="hover:text-accent">
          {t("common.home")}
        </Link>
        <span aria-hidden="true">/</span>
        <span className="text-ink">{t("contact.breadcrumb")}</span>
      </nav>

      <div>
        <h1 className="font-serif text-3xl font-semibold text-ink">{t("contact.title")}</h1>
        <p className="mt-1.5 text-sm text-ink-soft">{t("contact.subtitle")}</p>
      </div>

      <div className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
        <ContactForm />

        {/* Whatever the store has actually published on the "contact-us"
            CMS page (phone, email, hours — free text an admin wrote) and the
            real store address — never invented contact details. Below that,
            links to the answers people most often write in for, so the
            column is useful even before any of that has been filled in. */}
        <aside className="flex h-fit flex-col gap-5 rounded-lg border border-line bg-surface p-6">
          <div>
            <p className="font-serif text-lg font-semibold text-ink">{t("contact.keep_in_touch")}</p>
            <p className="mt-1.5 text-sm text-ink-soft">{t("contact.keep_in_touch_sub")}</p>
          </div>
          {page && (
            <div className="whitespace-pre-line border-t border-line pt-5 text-sm leading-relaxed text-ink-soft">
              {page.content}
            </div>
          )}
          {contact.store_address && (
            <div className="border-t border-line pt-5 text-sm">
              <p className="font-medium text-ink">{t("contact.visit_us")}</p>
              <p className="mt-1 whitespace-pre-line text-ink-soft">{contact.store_address}</p>
            </div>
          )}
          <div className="border-t border-line pt-5 text-sm">
            <p className="font-medium text-ink">{t("contact.quick_help")}</p>
            <ul className="mt-2 flex flex-col gap-1.5">
              {[
                ["/account/orders", t("footer.track_order")],
                ...(pages.has("return-policy") ? [["/pages/return-policy", t("footer.returns")]] : []),
                ...(pages.has("shipping-policy") ? [["/pages/shipping-policy", t("footer.shipping")]] : []),
              ].map(([href, label]) => (
                <li key={href}>
                  <Link href={href} className="text-accent underline-offset-4 hover:underline">
                    {label} →
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>

      {promoBanner && (
        <Link
          href={promoBanner.link_url ?? "/products"}
          className="group relative flex min-h-[220px] items-center overflow-hidden rounded-lg bg-panel-dark"
        >
          {/* Falls back to the panel's own dark fill, which the
              overlaid title and CTA already read against (F40). */}
          <ImageWithFallback
            src={promoBanner.image_url}
            alt=""
            fill
            sizes="100vw"
            className="object-cover opacity-70 transition-opacity group-hover:opacity-60"
          />
          <div className="relative z-10 flex flex-col items-start gap-3 p-10">
            <p className="font-serif text-2xl font-semibold text-white sm:text-3xl">{promoBanner.title}</p>
            <span className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">{t("home.shop_now")}</span>
          </div>
        </Link>
      )}
    </div>
  );
}
