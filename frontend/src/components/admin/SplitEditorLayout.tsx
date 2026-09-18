import type { ReactNode } from "react";

/** A left list-sidebar + right editor-pane shell — first built for the
 * Content redesign's Banners/Policy Pages screens, both real two-pane
 * editors (pick an item on the left, see a real live preview + a real
 * form on the right). Not a page-builder: every field on the right is
 * a real, working control, not a drag-and-drop section/block system. */
export function SplitEditorLayout({ sidebar, children }: { sidebar: ReactNode; children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[300px_1fr] lg:items-start">
      <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3">{sidebar}</div>
      <div className="flex flex-col gap-4">{children}</div>
    </div>
  );
}
