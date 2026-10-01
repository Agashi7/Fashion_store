/** Stands in for a product photo that is missing or fails to load: a quiet
 * woven texture with a small garment mark and a short caption, rather than
 * a flat grey block with bare text. */
export function ImagePlaceholder({ label, compact = false }: { label: string; compact?: boolean }) {
  return (
    <div className="weave flex h-full w-full flex-col items-center justify-center gap-2 bg-line text-ink-soft">
      <svg
        width={compact ? 18 : 34}
        height={compact ? 18 : 34}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        className="opacity-70"
      >
        <path d="M8 3 3 6l2 4 3-1v12h8V9l3 1 2-4-5-3c-.5 1.6-2 2.5-4 2.5S8.5 4.6 8 3Z" />
      </svg>
      {!compact && <span className="text-xs">{label}</span>}
    </div>
  );
}
