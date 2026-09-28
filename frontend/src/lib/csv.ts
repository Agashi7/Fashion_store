/** Shared client-side CSV cell escaping for every admin page that builds
 * its own export (audit log, coupons, marketing, orders, reviews, staff
 * — the backend's own reporting/catalog exports have their own copy of
 * this same defense, app/core/export_safety.py).
 *
 * A pentest pass found these pages only ever escaped quotes/commas/
 * newlines, with no CSV formula-injection guard: a cell whose text
 * begins with `=`, `+`, `-`, or `@` is evaluated as a formula the
 * moment Excel/LibreOffice/Google Sheets opens the file — e.g. a CMS
 * slug or customer name of `=1+1`. Every one of these exports reads
 * staff- or customer-controlled free text with no character
 * restriction, and each is opened by the store owner's own
 * spreadsheet, so a malicious entry becomes code execution on the
 * owner's machine, not just ugly data.
 */
const FORMULA_PREFIXES = ["=", "+", "-", "@", "\t", "\r"];

export function csvCell(value: string): string {
  // Standard mitigation: a leading single quote forces spreadsheet
  // apps to treat the cell as text without displaying the quote
  // itself — same defense, same reasoning, as the backend's own
  // sanitize_export_cell.
  const safe = FORMULA_PREFIXES.some((prefix) => value.startsWith(prefix)) ? `'${value}` : value;
  return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}
