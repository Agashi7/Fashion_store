import type { ReactNode } from "react";
import { ImageWithFallback } from "@/components/ImageWithFallback";

/** One picture position on the home page. Shows the store's own image when
 * it has one; a missing or dead URL falls back to `fallback` (a fabric
 * texture), which is the same node in both cases. Put it inside an element
 * with the `group` class to get the slow hover zoom. */
export function ImageSlot({
  src,
  alt,
  fallback,
  sizes,
  eager = false,
  className = "",
}: {
  src: string | null | undefined;
  /** Empty for a purely decorative slot. */
  alt: string;
  fallback: ReactNode;
  sizes: string;
  /** The LCP image: load it eagerly at high priority. */
  eager?: boolean;
  className?: string;
}) {
  return (
    <span className={`relative block overflow-hidden rounded-2xl bg-line ${className}`}>
      <span className="absolute inset-0 block transition-transform duration-[600ms] ease-[cubic-bezier(0.16,1,0.3,1)] group-hover:scale-[1.035]">
        <ImageWithFallback
          src={src}
          alt={alt}
          fill
          sizes={sizes}
          className="object-cover"
          fallback={fallback}
          {...(eager ? { loading: "eager" as const, fetchPriority: "high" as const } : {})}
        />
      </span>
    </span>
  );
}
