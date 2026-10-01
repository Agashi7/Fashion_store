import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getPublicPage } from "@/lib/api/cms";
import { NOINDEX } from "@/lib/site";

interface CmsPageSearchParams {
  lang?: string;
}

function resolveLang(value: string | undefined): "en" | "ta" {
  return value === "ta" ? "ta" : "en";
}

export async function generateMetadata({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<CmsPageSearchParams>;
}): Promise<Metadata> {
  const { slug } = await params;
  const lang = resolveLang((await searchParams).lang);
  let page = null;
  try {
    page = await getPublicPage(slug, lang);
  } catch {
    // A backend blip must not take the page down just for its <title>.
  }
  if (!page) return { title: "Page not found", robots: NOINDEX };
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
export default async function CmsPageView({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<CmsPageSearchParams>;
}) {
  const { slug } = await params;
  // A pentest pass found this view never read `lang` at all — the
  // backend has supported `?lang=ta` since F19, but this component
  // called getPublicPage() with no second argument, so it defaulted to
  // "en" unconditionally and Tamil content saved in the admin editor
  // could never actually be shown here (same `lang` plumbing the PDP
  // already has — see products/[slug]/page.tsx's own resolveLang).
  const lang = resolveLang((await searchParams).lang);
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
        Last updated {new Date(page.updated_at).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}
      </p>
    </div>
  );
}
