"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/** Shared kebab row-menu — first built inline for the Team page (F35),
 * pulled out here once Coupons and Reviews needed the same fix (F38).
 *
 * The panel is portaled to `document.body` and positioned in fixed
 * coordinates from the trigger's own bounding rect, rather than being
 * an absolutely-positioned child of the row. That's not stylistic: all
 * three of these tables live inside a `overflow-x-auto` wrapper, and
 * CSS caps the paired axis — if `overflow-x` is `auto`, a `visible`
 * `overflow-y` computes to `auto` too. The wrapper's box ends at the
 * last row, so a panel opening downward past that edge was silently
 * clipped out of view, even though it was genuinely in the DOM and
 * passed every "is it visible" property check. It only ever showed up
 * on the table's last visible row (or a search narrowed to one match),
 * which is why it survived three rounds of live verification before
 * F35 happened to open a menu there. Same portal technique the PLP's
 * quick view (F15) already uses for an analogous clipping problem.
 *
 * `children` is a render prop handed the `close` callback, so an action
 * inside the panel can dismiss it after it succeeds.
 */
export function RowMenu({
  label,
  width = 240,
  onClose,
  children,
}: {
  label: string;
  width?: number;
  onClose?: () => void;
  children: (close: () => void) => React.ReactNode;
}) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);

  function close() {
    setOpen(false);
  }

  // `onClose` fires on the open -> closed transition rather than from
  // inside `close()`, so every path that dismisses the panel (the
  // trigger, an outside click, Escape, an action calling `close`) gets
  // it without each one having to remember, and without keeping the
  // callback in a ref that render would have to touch.
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) onClose?.();
    wasOpen.current = open;
  }, [open, onClose]);

  // Placed in a layout effect so the measure-then-flip below happens
  // before paint — the panel renders hidden for one frame rather than
  // visibly jumping.
  useLayoutEffect(() => {
    if (!open) return;
    function reposition() {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      // Opening downward off the bottom of the window is not a
      // theoretical edge case: it's exactly the last row of a table,
      // the same row the old clipping bug hid. And because the panel
      // is `fixed`, scrolling cannot bring it back into view — so when
      // there isn't room below, it opens upward from the trigger.
      const panelHeight = panelRef.current?.offsetHeight ?? 0;
      const below = rect.bottom + 4;
      const fitsBelow = panelHeight === 0 || below + panelHeight <= window.innerHeight - 8;
      const top = fitsBelow ? below : Math.max(8, rect.top - panelHeight - 4);
      setPos({ top, left: Math.max(8, rect.right - width) });
    }
    reposition();
    // The panel's own height can change while it's open — Coupons'
    // menu swaps to a much taller edit form in place, which turned a
    // panel that fitted below into one running past the bottom of the
    // window, putting its Save/Cancel out of reach. Re-place it
    // whenever its content resizes, not just on open/scroll/resize.
    const observer = new ResizeObserver(() => reposition());
    if (panelRef.current) observer.observe(panelRef.current);
    // `true` — capture phase, so scrolling any ancestor (including the
    // table's own horizontal scroller) repositions the panel too.
    window.addEventListener("scroll", reposition, true);
    window.addEventListener("resize", reposition);
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", reposition, true);
      window.removeEventListener("resize", reposition);
    };
  }, [open, width]);

  useEffect(() => {
    if (!open) return;
    function handlePointerDown(e: MouseEvent) {
      const target = e.target as Node;
      if (panelRef.current?.contains(target) || triggerRef.current?.contains(target)) return;
      setOpen(false);
    }
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => (open ? close() : setOpen(true))}
        className="flex h-7 w-7 items-center justify-center rounded-md text-ink-soft hover:bg-bg"
      >
        <MoreIcon />
      </button>
      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={panelRef}
            data-row-menu=""
            // Rendered as soon as it's open, not once `pos` exists, so
            // the layout effect above has a real node to measure before
            // deciding whether to open downward or upward. Hidden for
            // that single pre-placement frame.
            style={{
              position: "fixed",
              top: pos?.top ?? 0,
              left: pos?.left ?? 0,
              width,
              visibility: pos ? "visible" : "hidden",
            }}
            className="z-50 rounded-lg border border-line bg-surface text-sm shadow-lg"
          >
            {children(close)}
          </div>,
          document.body
        )}
    </>
  );
}

export function MoreIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
      <circle cx="12" cy="5" r="1.6" />
      <circle cx="12" cy="12" r="1.6" />
      <circle cx="12" cy="19" r="1.6" />
    </svg>
  );
}
