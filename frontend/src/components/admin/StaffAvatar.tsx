/** No photo field on Staff (only customers got one, F17) — a real
 * initials-on-a-circle, same honest-fallback shape as CustomerAvatar,
 * never a stock/generated headshot standing in for a real person. */
export function StaffAvatar({ name, size = 36 }: { name: string | undefined; size?: number }) {
  const initial = (name?.trim().charAt(0) || "?").toUpperCase();
  return (
    <span
      aria-hidden="true"
      className="flex shrink-0 items-center justify-center rounded-full bg-accent font-semibold text-accent-ink"
      style={{ width: size, height: size, fontSize: size * 0.4 }}
    >
      {initial}
    </span>
  );
}
