"use client";

function Bar({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-md bg-line ${className}`} />;
}

/** What the dashboard looks like while its numbers load: the same blocks in
 * the same places, so the page does not jump when they arrive. */
export function DashboardSkeleton({ variant }: { variant: "owner" | "staff" }) {
  return (
    <div className="flex flex-col gap-6" aria-busy="true">
      <p className="sr-only" role="status">
        Loading the dashboard
      </p>
      <div className="flex flex-col gap-2">
        <Bar className="h-8 w-64" />
        <Bar className="h-4 w-80 max-w-full" />
      </div>
      {variant === "owner" ? (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="rounded-lg border border-line bg-surface p-5 lg:col-span-8">
              <Bar className="h-4 w-32" />
              <Bar className="mt-3 h-10 w-52" />
              <Bar className="mt-6 h-[220px] w-full" />
            </div>
            <div className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5 lg:col-span-4">
              <Bar className="h-4 w-20" />
              <Bar className="h-10 w-full" />
              <Bar className="h-10 w-full" />
              <Bar className="h-10 w-full" />
            </div>
          </div>
          <Bar className="h-40 w-full" />
          <Bar className="h-64 w-full" />
        </>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5 lg:col-span-8">
            {Array.from({ length: 6 }, (_, i) => (
              <Bar key={i} className="h-14 w-full" />
            ))}
          </div>
          <div className="flex flex-col gap-4 lg:col-span-4">
            <Bar className="h-52 w-full" />
            <Bar className="h-52 w-full" />
          </div>
        </div>
      )}
    </div>
  );
}

/** A failed load names what failed and offers the way out, instead of a bare
 * red sentence. `onRetry` re-runs the request. */
export function DashboardError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-line bg-surface p-5">
      <div>
        <h2 className="text-sm font-semibold text-ink">The dashboard could not load</h2>
        <p className="mt-1 text-sm text-ink-soft">{message}</p>
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex min-h-11 items-center rounded-lg bg-accent px-4 text-sm font-semibold text-accent-ink transition-transform active:scale-[0.97]"
      >
        Try again
      </button>
    </div>
  );
}
