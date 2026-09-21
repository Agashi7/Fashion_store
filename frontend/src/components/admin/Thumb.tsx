import { ImageWithFallback } from "@/components/ImageWithFallback";

/** A small square image thumbnail with a plain fallback when there's no
 * real image — first built for the Orders page's per-line-item product
 * thumbnail, pulled out here once the Catalog page needed the identical
 * thing for its product list. The same dash also stands in when a URL
 * is set but fails to load (F40), which otherwise rendered a
 * broken-image glyph with the product name spilling out of a 40px box. */
export function Thumb({ url, alt, size = 40 }: { url: string | null | undefined; alt: string; size?: number }) {
  return (
    <div className="relative shrink-0 overflow-hidden rounded-md bg-line" style={{ width: size, height: size }}>
      <ImageWithFallback
        src={url}
        alt={alt}
        fill
        sizes={`${size}px`}
        className="object-cover"
        fallback={<div className="flex h-full items-center justify-center text-[10px] text-ink-soft">—</div>}
      />
    </div>
  );
}
