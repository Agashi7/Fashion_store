import Link from "next/link";

export interface PipelineStage {
  key: string;
  label: string;
  hint: string;
  count: number;
  /** Filled bead: orders at this stage are waiting on someone at the shop. */
  active?: boolean;
  href?: string;
  /** Verb for the stage's link ("Pack these"); the link only shows while
   * there is something at the stage. */
  action?: string;
}

/** Order counts as beads on a zari thread (F85). The shop's one signature
 * element: where orders sit between "confirmed" and "delivered", read at a
 * glance. `responsive` lays four stages out as a horizontal thread from md
 * up; `vertical` stays a column (the staff dashboard, which only owns the
 * first stages). The thread's styles live in globals.css. */
export function OrderPipeline({
  stages,
  layout = "vertical",
  label,
}: {
  stages: PipelineStage[];
  layout?: "responsive" | "vertical";
  label: string;
}) {
  return (
    <ol className="pipeline" data-layout={layout} aria-label={label}>
      {stages.map((stage) => (
        <li key={stage.key} className="pipeline-stage" data-active={stage.active ? "true" : "false"}>
          <span className="pipeline-bead" aria-hidden="true" />
          <div className="pipeline-row">
            <span className="text-3xl font-semibold leading-tight tracking-tight text-ink tabular-nums">{stage.count}</span>
            <span className="text-sm font-semibold text-ink">{stage.label}</span>
          </div>
          <p className="text-[13px] text-ink-soft">{stage.hint}</p>
          {stage.href && stage.action && stage.count > 0 && (
            <Link
              href={stage.href}
              className="inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink"
            >
              {stage.action}
              <span className="sr-only">: {stage.label.toLowerCase()} orders</span>
            </Link>
          )}
        </li>
      ))}
    </ol>
  );
}
