"use client";

import { useEffect } from "react";
import { purgeLegacyTokens } from "@/lib/auth/tokens";

/** Renders nothing; removes pre-F78 localStorage tokens once per page load. */
export function LegacySessionCleanup() {
  useEffect(() => {
    purgeLegacyTokens();
  }, []);
  return null;
}
