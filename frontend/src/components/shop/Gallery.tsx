"use client";

import Image from "next/image";
import { useState } from "react";
import type { ProductDetail } from "@/lib/api/catalog";

export function Gallery({ images, alt }: { images: ProductDetail["images"]; alt: string }) {
  const [activeIndex, setActiveIndex] = useState(0);
  const sorted = [...images].sort((a, b) => Number(b.is_primary) - Number(a.is_primary) || a.sort_order - b.sort_order);
  const active = sorted[activeIndex];

  if (!active) {
    return (
      <div className="flex aspect-square w-full items-center justify-center rounded-lg bg-line text-sm text-ink-soft">
        No photos yet
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="relative aspect-square w-full overflow-hidden rounded-lg bg-line">
        <Image src={active.url} alt={alt} fill sizes="(min-width: 1024px) 40vw, 90vw" className="object-cover" priority />
      </div>
      {sorted.length > 1 && (
        <div className="flex gap-2 overflow-x-auto">
          {sorted.map((image, index) => (
            <button
              key={image.id}
              type="button"
              onClick={() => setActiveIndex(index)}
              className={`relative h-16 w-16 shrink-0 overflow-hidden rounded-md border-2 ${
                index === activeIndex ? "border-accent" : "border-transparent"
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
