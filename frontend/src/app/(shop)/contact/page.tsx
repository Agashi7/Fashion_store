import { ImageWithFallback } from "@/components/ImageWithFallback";
import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";
import { ContactForm } from "@/components/shop/ContactForm";
import { StoreMapEmbed } from "@/components/shop/StoreMapEmbed";
import { listActiveBanners } from "@/lib/api/banners";
import { getPublicPage } from "@/lib/api/cms";
import { getPublicStoreContact } from "@/lib/api/settings";

export const metadata: Metadata = {
  title: "Contact us",
  description: "Visit, call or write to Kovilpatti Silks.",
  alternates: { canonical: "/contact" },
};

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
  const [page, contact, banners] = await Promise.all([
    getPublicPage("contact-us"),
    getPublicStoreContact(),
    listActiveBanners(),
  ]);
  const promoBanner = banners[0] ?? null;

  return (
    <div className="flex flex-col gap-8">
      <StoreMapEmbed address={contact.store_address} title={contact.business_name || "Our store"} />

      <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink-soft">
        <Link href="/" className="hover:text-accent">
          Home
        </Link>
        <span aria-hidden="true">/</span>
        <span className="text-ink">Contact</span>
      </nav>

      <div>
        <h1 className="font-serif text-3xl font-semibold text-ink">Contact Us</h1>
        <p className="mt-1.5 text-sm text-ink-soft">Have a question for us? Don&apos;t hesitate to reach out.</p>
      </div>

      <div className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
        <ContactForm />

        {/* Whatever the store has actually published on the "contact-us"
            CMS page (phone, email, hours — free text an admin wrote, the
            same content /pages/contact-us has always shown) — never
            invented contact details. The address above (if set) drives
            the map; it isn't repeated here to avoid saying it twice. */}
        <aside className="h-fit rounded-lg bg-bg p-6">
          <p className="font-serif text-lg font-semibold text-ink">Let&apos;s Keep in Touch</p>
          <p className="mt-1.5 text-sm text-ink-soft">
            We&apos;d love to hear from you — send us a message and we&apos;ll reply as soon as we can.
          </p>
          {page && (
            <div className="mt-5 whitespace-pre-line border-t border-line pt-5 text-sm leading-relaxed text-ink-soft">
              {page.content}
            </div>
          )}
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
            <span className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">Shop Now</span>
          </div>
        </Link>
      )}
    </div>
  );
}
