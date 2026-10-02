const inrWhole = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});
const inrPaise = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** Whole rupees stay clean ("₹4,999"); anything with paise always shows two
 * decimals ("₹18,893.70", never "₹18,893.7"), so a column of amounts never
 * mixes one- and two-digit fractions. */
export function formatInr(amount: number): string {
  const rounded = Math.round(amount * 100) / 100;
  return Number.isInteger(rounded) ? inrWhole.format(rounded) : inrPaise.format(rounded);
}

// Dates are pinned to India time: these helpers run on the server (SSR) and in
// the browser, and a viewer-local zone would differ between the two and
// cause a hydration mismatch — and the store's day is an IST day anyway.
const TZ = "Asia/Kolkata";
type DateStyle = "date" | "dayMonth" | "dateTime";
const DATE_OPTIONS: Record<DateStyle, Intl.DateTimeFormatOptions> = {
  date: { day: "numeric", month: "short", year: "numeric", timeZone: TZ },
  dayMonth: { day: "numeric", month: "short", timeZone: TZ },
  dateTime: { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true, timeZone: TZ },
};
const formatters = new Map<string, Intl.DateTimeFormat>();
function fmt(style: DateStyle, locale: string): Intl.DateTimeFormat {
  const key = `${locale}|${style}`;
  let f = formatters.get(key);
  if (!f) {
    f = new Intl.DateTimeFormat(locale, DATE_OPTIONS[style]);
    formatters.set(key, f);
  }
  return f;
}

// en-IN abbreviates September as "Sept" — the one four-letter month, which
// misaligns columns and chart axes. Every other month is three letters.
const threeLetterMonths = (text: string) => text.replace("Sept", "Sep");

/** "1 Oct 2026". `locale` defaults to en-IN; the storefront passes ta-IN for Tamil. */
export function formatDate(value: string | Date, locale = "en-IN"): string {
  return threeLetterMonths(fmt("date", locale).format(new Date(value)));
}

/** "1 Oct" — for chart axes and compact rows. */
export function formatDayMonth(value: string | Date, locale = "en-IN"): string {
  return threeLetterMonths(fmt("dayMonth", locale).format(new Date(value)));
}

/** "1 Oct 2026, 6:03 pm" — never seconds, never an ambiguous 1/10/2026. */
export function formatDateTime(value: string | Date, locale = "en-IN"): string {
  return threeLetterMonths(fmt("dateTime", locale).format(new Date(value)));
}

const PAYMENT_TYPE_LABELS: Record<string, string> = {
  cod: "Cash on delivery",
  prepaid_full: "Paid online",
  cod_token_advance: "COD with advance",
};

/** The raw enum ("cod", "prepaid_full") is for the API, not for people. */
export function paymentTypeLabel(type: string): string {
  return PAYMENT_TYPE_LABELS[type] ?? type.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

/** Mirrors products/service.py::_max_discount_percent's own logic
 * (variant price below the product's base_price) — the schema has no
 * separate MRP/compare-at field, so "discount" is always this
 * comparison, computed the same way client-side for the PDP's selected
 * variant as the backend already computes it for PLP cards. */
export function discountPercent(basePrice: number, variantPrice: number): number {
  if (basePrice <= 0 || variantPrice >= basePrice) return 0;
  return Math.round(((basePrice - variantPrice) / basePrice) * 100);
}

function trimOneDecimal(value: number): string {
  return (Math.round(value * 10) / 10).toString();
}

/** Short Indian-style numbers for chart axes: 1.2k, 3.4L (lakh), 2Cr (crore).
 * `Intl`'s compact notation for en-IN prints thousands as "T", which reads as
 * trillion on a rupee axis. */
export function compactNumber(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1e7) return `${trimOneDecimal(value / 1e7)}Cr`;
  if (abs >= 1e5) return `${trimOneDecimal(value / 1e5)}L`;
  if (abs >= 1e3) return `${trimOneDecimal(value / 1e3)}k`;
  return String(Math.round(value));
}

export function compactInr(value: number): string {
  return `₹${compactNumber(value)}`;
}

/** True for a bare phone number — what the API returns as a guest's "name". */
export function isPhoneLike(value: string): boolean {
  return /^\+?[\d\s()-]{7,}$/.test(value.trim());
}
