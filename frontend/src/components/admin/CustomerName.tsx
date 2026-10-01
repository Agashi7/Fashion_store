import { isPhoneLike } from "@/lib/format";

/** A customer's display name in admin lists. The API falls back to the phone
 * number for guests who never gave a name, which used to fill "Customer name"
 * columns with bare numbers; those now read "Guest" with the number beside it. */
export function CustomerName({ name, className = "text-ink" }: { name: string | null | undefined; className?: string }) {
  if (!name) return <span className="text-ink-soft">Guest</span>;
  if (!isPhoneLike(name)) return <span className={className}>{name}</span>;
  return (
    <span className={className}>
      Guest <span className="font-normal text-ink-soft">· {name}</span>
    </span>
  );
}
