import type { Metadata } from "next";
import { Cormorant_Garamond, Geist, Geist_Mono } from "next/font/google";
import { AppProviders } from "@/components/providers/AppProviders";
import { NO_FLASH_THEME_SCRIPT } from "@/lib/theme/theme";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

// Display face for storefront headings (F13) — Geist stays the UI/body
// voice everywhere, this only carries the marketing headlines and the
// wordmark, where a silk brand reads better in a serif than in the same
// grotesque as the buttons. Exposed as Tailwind's `font-serif` via
// globals.css's @theme block rather than used through a bare class name.
const cormorant = Cormorant_Garamond({
  variable: "--font-cormorant",
  subsets: ["latin"],
  weight: ["500", "600"],
});

export const metadata: Metadata = {
  title: "Kovilpatti Silks",
  description: "Sarees, kurtas, and everyday wear from Kovilpatti, Tamil Nadu.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} ${cormorant.variable} h-full antialiased`}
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
