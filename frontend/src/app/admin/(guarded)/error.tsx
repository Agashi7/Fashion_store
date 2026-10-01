"use client";

export default function AdminError({ error, retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-line bg-surface p-6">
      <h1 className="text-lg font-semibold text-ink">This page failed to load</h1>
      <p className="text-sm text-ink-soft">The request did not complete. Try again; if it persists, check the API status.</p>
      {error.digest && <p className="text-xs text-ink-soft">Reference: {error.digest}</p>}
      <button type="button" onClick={() => retry()} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink">
        Try again
      </button>
    </div>
  );
}
