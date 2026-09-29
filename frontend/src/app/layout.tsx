import type { Metadata } from "next";
import { AppProviders } from "@/components/providers/AppProviders";
import { NO_FLASH_THEME_SCRIPT } from "@/lib/theme/theme";
// Versioned, self-hosted assets: production builds need no Google Fonts fetch.
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/cormorant-garamond";
import "./globals.css";

export const metadata: Metadata = {
  title: "Kovilpatti Silks",
  description: "Sarees, kurtas, and everyday wear from Kovilpatti, Tamil Nadu.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col">
        {/* Runs before hydration so a stored theme choice (F20's admin
            toggle) applies before first paint, not after — see
            lib/theme/theme.ts's own note. */}
        <script dangerouslySetInnerHTML={{ __html: NO_FLASH_THEME_SCRIPT }} />
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
