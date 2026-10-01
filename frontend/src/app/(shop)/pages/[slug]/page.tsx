import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getPublicPage } from "@/lib/api/cms";
import { LOCALE } from "@/lib/i18n/lang";
import { getT } from "@/lib/i18n/server";
import { NOINDEX } from "@/lib/site";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  const { lang, t } = await getT();
  let page = null;
  try {
    page = await getPublicPage(slug, lang);
  } catch {
    // A backend blip must not take the page down just for its <title>.
  }
  if (!page) return { title: t("cms.not_found_title"), robots: NOINDEX };
  return {
    title: page.title,
    description: page.content.replace(/\s+/g, " ").trim().slice(0, 160) || undefined,
    alternates: { canonical: `/pages/${page.slug}` },
  };
}

// Public viewer for the CMS policy pages F9's admin already writes
// (About Us, Shipping, Returns, Privacy, Terms). Until F13 the backend's
// `GET /pages/{slug}` had no frontend at all, so every policy link in the
// footer would have been a dead end — this is what makes them real.
export default async function CmsPageView({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const { lang, t } = await getT();
  const page = await getPublicPage(slug, lang);
  if (!page) notFound();

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10">
      <h1 className="font-serif text-3xl font-semibold text-ink">{page.title}</h1>
      {/* Content is plain text authored in the admin's textarea, not HTML —
          `whitespace-pre-line` keeps the author's paragraph breaks without
          ever interpreting markup a staff member typed. */}
      <div className="mt-6 whitespace-pre-line text-sm leading-relaxed text-ink-soft">{page.content}</div>
      <p className="mt-10 text-xs text-ink-soft">
        {t("cms.last_updated", { date: new Date(page.updated_at).toLocaleDateString(LOCALE[lang], { day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata" }) })}
      </p>
    </div>
  );
}
