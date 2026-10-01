import type { Metadata } from "next";
import type { ReactNode } from "react";
import { NOINDEX } from "@/lib/site";

export const metadata: Metadata = { title: "Log in", robots: NOINDEX };

export default function LoginLayout({ children }: { children: ReactNode }) {
  return children;
}
