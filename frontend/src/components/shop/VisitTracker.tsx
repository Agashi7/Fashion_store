"use client";

import { useEffect } from "react";
import { pingVisit } from "@/lib/analytics/track";

/** Mounted once in (shop)/layout.tsx so every storefront page picks it
 * up — fires at most once per browser session (see track.ts). Renders
 * nothing; this is instrumentation, not UI. */
export function VisitTracker() {
  useEffect(() => {
    pingVisit();
  }, []);
  return null;
}
