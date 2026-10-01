import type { Metadata } from "next";
import type { ReactNode } from "react";
import { NOINDEX } from "@/lib/site";

export const metadata: Metadata = { title: "Restoring session", robots: NOINDEX };

export default function SessionLayout({ children }: { children: ReactNode }) {
  return children;
}
