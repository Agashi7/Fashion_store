import type { Metadata } from "next";
import type { ReactNode } from "react";
import { getT } from "@/lib/i18n/server";
import { NOINDEX } from "@/lib/site";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { title: t("meta.restoring_title"), robots: NOINDEX };
}

export default function SessionLayout({ children }: { children: ReactNode }) {
  return children;
}
