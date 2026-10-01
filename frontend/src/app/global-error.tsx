"use client";

// Last-resort boundary: replaces the root layout, so it must render its own
// <html>/<body> and cannot rely on app CSS, providers or fonts. Inline
// styles only. Next 16: `retry`, not `reset`.
export default function GlobalError({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", display: "grid", placeItems: "center", minHeight: "100vh", margin: 0, textAlign: "center" }}>
        <div role="alert">
          <h1>Something went wrong</h1>
          <p>Please try again in a moment.</p>
          <button type="button" onClick={() => retry()} style={{ padding: "10px 20px", cursor: "pointer" }}>
            Try again
          </button>
        </div>
      </body>
    </html>
  );
}
