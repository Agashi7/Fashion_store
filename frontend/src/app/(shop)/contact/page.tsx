import Link from "next/link";
import { ContactForm } from "@/components/shop/ContactForm";
import { getPublicPage } from "@/lib/api/cms";

// The E-Shop reference design for this page also has an embedded Google
// Map and a marketing upsell banner — both dropped rather than faked:
// there's no Maps API integration or geocoded store address anywhere in
// this app, and the upsell banner was generic e-shop stock copy with
// nothing real behind it.
export default async function ContactPage() {
  const page = await getPublicPage("contact-us");

  return (
    <div className="flex flex-col gap-8">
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
            CMS page (address, phone, hours — free text an admin wrote,
            the same content /pages/contact-us has always shown) — never
            invented contact details. */}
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
    </div>
  );
}
