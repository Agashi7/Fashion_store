"use client";

import Image from "next/image";
import { useState } from "react";
import type { ProductDetail } from "@/lib/api/catalog";
import { useT } from "@/lib/i18n/LangProvider";
import { ImagePlaceholder } from "./ImagePlaceholder";

/** PDP image gallery — large frame with prev/next stepping and a
 * thumbnail strip beneath, matching the F14 design. Arrows only appear
 * once there is more than one photo to step through. */
export function Gallery({ images, alt }: { images: ProductDetail["images"]; alt: string }) {
  const t = useT();
  const [activeIndex, setActiveIndex] = useState(0);
  const sorted = [...images].sort((a, b) => Number(b.is_primary) - Number(a.is_primary) || a.sort_order - b.sort_order);
  const active = sorted[activeIndex];

  if (!active) {
    return (
      <div className="aspect-[4/5] w-full overflow-hidden rounded-xl">
        <ImagePlaceholder label={t("pdp.no_photos")} />
      </div>
    );
  }

  const step = (delta: number) => setActiveIndex((current) => (current + delta + sorted.length) % sorted.length);

  return (
    <div className="flex flex-col gap-3">
      <div className="group relative aspect-[4/5] w-full overflow-hidden rounded-xl bg-line">
        <Image
          src={active.url}
          alt={alt}
          fill
          sizes="(min-width: 1024px) 45vw, 90vw"
          className="object-cover"
          priority
        />
        {sorted.length > 1 && (
          <>
            <GalleryArrow direction="prev" onClick={() => step(-1)} />
            <GalleryArrow direction="next" onClick={() => step(1)} />
          </>
        )}
      </div>

      {sorted.length > 1 && (
        <div className="flex gap-3 overflow-x-auto pb-1">
          {sorted.map((image, index) => (
            <button
              key={image.id}
              type="button"
              onClick={() => setActiveIndex(index)}
              aria-label={t("pdp.view_photo", { index: index + 1, total: sorted.length })}
              aria-current={index === activeIndex}
              className={`relative h-20 w-16 shrink-0 overflow-hidden rounded-lg border transition-colors ${
                index === activeIndex ? "border-accent" : "border-line hover:border-accent"
              }`}
            >
              <Image src={image.url} alt="" fill sizes="64px" className="object-cover" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function GalleryArrow({ direction, onClick }: { direction: "prev" | "next"; onClick: () => void }) {
  const t = useT();
  const isPrev = direction === "prev";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={isPrev ? t("pdp.prev_photo") : t("pdp.next_photo")}
      className={`absolute top-1/2 -translate-y-1/2 rounded-full border border-line bg-surface/90 p-2 text-ink shadow-sm transition-opacity hover:bg-surface ${
        isPrev ? "left-3" : "right-3"
      }`}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <polyline points={isPrev ? "15 18 9 12 15 6" : "9 18 15 12 9 6"} />
      </svg>
    </button>
  );
}
