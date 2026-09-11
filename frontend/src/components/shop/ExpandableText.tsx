"use client";

import { useState } from "react";

const COLLAPSE_THRESHOLD = 280;

/** The design collapses the product description behind a "Read more".
 * Short descriptions — which most of this catalog's products have — get
 * no toggle at all: a "Read more" that reveals one extra line is noise. */
export function ExpandableText({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false);
  const needsToggle = text.length > COLLAPSE_THRESHOLD;

  return (
    <div className="flex flex-col items-start gap-1.5">
      <p className={`text-sm leading-relaxed text-ink-soft ${needsToggle && !expanded ? "line-clamp-3" : ""}`}>{text}</p>
      {needsToggle && (
        <button
          type="button"
          onClick={() => setExpanded((current) => !current)}
          className="text-sm font-medium text-accent underline underline-offset-2"
        >
          {expanded ? "Read less" : "Read more"}
        </button>
      )}
    </div>
  );
}
