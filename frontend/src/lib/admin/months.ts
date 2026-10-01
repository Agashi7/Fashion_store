const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** The last 12 months (this one first) as "2026-10" / "October 2026". A plain
 * list reads better than the browser's month picker, which shows "----- ----"
 * until used, and the shop only ever filters recent months. */
export function recentMonths(now: Date = new Date()): { value: string; label: string }[] {
  // Shifted to IST so the list agrees with the store's own calendar.
  now = new Date(now.getTime() + 5.5 * 3600 * 1000);
  let year = now.getUTCFullYear();
  let monthIndex = now.getUTCMonth();
  const out: { value: string; label: string }[] = [];
  for (let i = 0; i < 12; i++) {
    out.push({ value: `${year}-${String(monthIndex + 1).padStart(2, "0")}`, label: `${MONTH_NAMES[monthIndex]} ${year}` });
    monthIndex -= 1;
    if (monthIndex < 0) {
      monthIndex = 11;
      year -= 1;
    }
  }
  return out;
}

export function monthBounds(month: string): { dateFrom: string; dateTo: string } {
  if (!month) return { dateFrom: "", dateTo: "" };
  const [year, mo] = month.split("-").map(Number);
  // Built from the calendar numbers directly: going through a local-time Date
  // and toISOString() shifted the range back a day for any viewer east of UTC
  // (October began on "09-30" in India).
  const lastDay = new Date(Date.UTC(year, mo, 0)).getUTCDate();
  const pad = (n: number) => String(n).padStart(2, "0");
  return { dateFrom: `${year}-${pad(mo)}-01`, dateTo: `${year}-${pad(mo)}-${pad(lastDay)}` };
}
