import type { Metadata } from "next";
import Link from "next/link";
import { getT } from "@/lib/i18n/server";
import { NOINDEX } from "@/lib/site";
import ShopLayout from "./(shop)/layout";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { title: t("err.root_nf_page_title"), robots: NOINDEX };
}

// An address no route matches lands here, outside the shop layout — so it
// wraps itself in it (F83). It used to be a bare page with one button, a
// dead end with no header, search or footer.
export default async function RootNotFound() {
  const { t } = await getT();
  return (
    <ShopLayout>
      <div className="mx-auto flex min-h-[50vh] w-full max-w-xl flex-col items-center justify-center gap-4 text-center">
        <p className="text-sm font-semibold uppercase tracking-wide text-accent">404</p>
        <h1 className="font-serif text-3xl font-semibold text-ink">{t("err.root_nf_title")}</h1>
        <p className="text-sm text-ink-soft">{t("err.root_nf_body")}</p>
        <Link href="/" className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">
          {t("err.root_nf_back")}
        </Link>
      </div>
    </ShopLayout>
  );
}
