import type { Metadata } from "next";
import { AppProviders } from "@/components/providers/AppProviders";
import { SITE_DESCRIPTION, SITE_NAME, getSiteUrl } from "@/lib/site";
import { LangProvider } from "@/lib/i18n/LangProvider";
import { getLang } from "@/lib/i18n/server";
import { NO_FLASH_THEME_SCRIPT } from "@/lib/theme/theme";
// Versioned, self-hosted assets: production builds need no Google Fonts fetch.
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/cormorant-garamond";
// The home page's display face (F86): a sans, so headlines read as modern craft
// rather than the serif the rest of the storefront uses for the brand name.
import "@fontsource-variable/bricolage-grotesque";
// Tamil glyphs: the Latin faces above have none, and relying on whatever the
// device falls back to gives uneven results.
import "@fontsource-variable/noto-sans-tamil";
import "@fontsource-variable/noto-serif-tamil";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: getSiteUrl(),
  title: { default: SITE_NAME, template: `%s | ${SITE_NAME}` },
  description: SITE_DESCRIPTION,
  openGraph: { type: "website", siteName: SITE_NAME, locale: "en_IN", title: SITE_NAME, description: SITE_DESCRIPTION },
  twitter: { card: "summary_large_image" },
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  const lang = await getLang();
  return (
    <html
      lang={lang}
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col">
        {/* Runs before hydration so a stored theme choice (F20's admin
            toggle) applies before first paint, not after — see
            lib/theme/theme.ts's own note. */}
        <script dangerouslySetInnerHTML={{ __html: NO_FLASH_THEME_SCRIPT }} />
        <LangProvider lang={lang}>
          <AppProviders>{children}</AppProviders>
        </LangProvider>
      </body>
    </html>
  );
}
