// The store's day, and so its month, is an IST one (see lib/format.ts).
const IST_OFFSET_MS = 5.5 * 60 * 60 * 1000;

/** The start of next month in India time, as an ISO instant: the moment this
 * month's "Deal of the Month" ends. The countdown runs to this and nothing
 * else: the offer genuinely is this month's best discount, so the month's own
 * end is a real deadline rather than invented urgency. */
export function endOfMonthIso(now: Date = new Date()): string {
  const ist = new Date(now.getTime() + IST_OFFSET_MS);
  return new Date(Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth() + 1, 1) - IST_OFFSET_MS).toISOString();
}

/** The last instant a deal is still running: a minute before the deadline, so
 * a date formatted from it names the last day of the month, not the first of
 * the next. */
export function lastMomentOf(deadlineIso: string): Date {
  return new Date(Date.parse(deadlineIso) - 60_000);
}
