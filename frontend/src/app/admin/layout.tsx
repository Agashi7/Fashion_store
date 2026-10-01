import type { Metadata } from "next";
import type { ReactNode } from "react";
import { NOINDEX } from "@/lib/site";

export const metadata: Metadata = { title: { default: "Admin", template: "%s | Admin" }, robots: NOINDEX };

export default function AdminRootLayout({ children }: { children: ReactNode }) {
  return children;
}
