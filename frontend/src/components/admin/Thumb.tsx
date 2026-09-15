import Image from "next/image";

/** A small square image thumbnail with a plain fallback when there's no
 * real image — first built for the Orders page's per-line-item product
 * thumbnail, pulled out here once the Catalog page needed the identical
 * thing for its product list. */
export function Thumb({ url, alt, size = 40 }: { url: string | null | undefined; alt: string; size?: number }) {
  return (
    <div className="relative shrink-0 overflow-hidden rounded-md bg-line" style={{ width: size, height: size }}>
      {url ? (
        <Image src={url} alt={alt} fill sizes={`${size}px`} className="object-cover" />
      ) : (
        <div className="flex h-full items-center justify-center text-[10px] text-ink-soft">—</div>
      )}
    </div>
  );
}
