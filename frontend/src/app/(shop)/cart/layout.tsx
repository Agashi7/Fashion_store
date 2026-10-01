import type { Metadata } from "next";
import type { ReactNode } from "react";
import { NOINDEX } from "@/lib/site";

export const metadata: Metadata = { title: "Your cart", robots: NOINDEX };

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
