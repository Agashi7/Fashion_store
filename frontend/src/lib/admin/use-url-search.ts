"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";

/** A list page's search box that also answers to `?q=` — what the admin topbar
 * search sets. Typing still works locally; a new `q` from the URL replaces the
 * text. Callers must sit under a <Suspense> (useSearchParams). */
export function useUrlSearch(): [string, (value: string) => void] {
  const fromUrl = useSearchParams().get("q") ?? "";
  const [value, setValue] = useState(fromUrl);
  const [seen, setSeen] = useState(fromUrl);
  // Adjusted during render rather than in an effect, so there is no frame with
  // the old text (same pattern the list pages use for resetting their page).
  if (seen !== fromUrl) {
    setSeen(fromUrl);
    setValue(fromUrl);
  }
  return [value, setValue];
}
