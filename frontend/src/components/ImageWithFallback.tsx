"use client";

import Image from "next/image";
import { useState } from "react";
import type { ComponentProps, ReactNode } from "react";

/** `next/image` that degrades to a real fallback instead of the
 * browser's broken-image glyph (F40).
 *
 * Every image in this app already had a graceful "no image" state —
 * but only for a *missing* URL. A URL that is present and fails to load
 * fell through to the raw <img>, so the card rendered a broken-image
 * icon and its alt text instead. That isn't hypothetical: a Cloudinary
 * asset gets deleted, a CSV import carries a typo'd URL, a banner
 * points at an external host that goes away. Treating "failed to load"
 * the same as "not set" makes those look identical to a shopper.
 *
 * Failure is tracked by URL rather than as a boolean so that a changed
 * `src` retries — these render inside lists, where React reuses a
 * component instance as rows paginate or re-sort.
 */
export function ImageWithFallback({
  src,
  alt,
  fallback = null,
  ...rest
}: Omit<ComponentProps<typeof Image>, "src"> & {
  src: string | null | undefined;
  fallback?: ReactNode;
}) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);

  if (!src || failedSrc === src) return <>{fallback}</>;

  // `alt` is passed explicitly rather than through the spread purely so
  // jsx-a11y can see it; the prop type already makes it required.
  return <Image src={src} alt={alt} onError={() => setFailedSrc(src)} {...rest} />;
}
