export default function AdminLoading() {
  return (
    <div role="status" aria-label="Loading" className="flex animate-pulse flex-col gap-4">
      <div className="h-7 w-48 rounded bg-line" />
      <div className="h-40 rounded-lg bg-line" />
      <div className="h-64 rounded-lg bg-line" />
    </div>
  );
}
