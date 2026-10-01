"use client";

import { useMemo, useState } from "react";
import { useT } from "@/lib/i18n/LangProvider";

/** A parsed chart: ordered rows, each a size label plus its measurements,
 * and the ordered union of measurement column names across those rows. */
interface ParsedChart {
  columns: string[];
  rows: { size: string; values: Record<string, string> }[];
}

/**
 * `size_chart_cm_json` / `size_chart_in_json` are free-text columns
 * (products/models.py) with no server-side schema — nothing validates
 * what an admin puts there. So parse defensively and render nothing at
 * all when the content isn't a chart we can show faithfully; a mangled
 * measurements table is worse for a shopper than no table.
 *
 * Two shapes are accepted, both of which a sane admin payload would use:
 *   {"S": {"Bust": "34", "Waist": "28"}, "M": {…}}
 *   [{"size": "S", "Bust": "34"}, …]
 */
function parseChart(raw: string | null | undefined): ParsedChart | null {
  if (!raw) return null;
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return null;
  }

  const rows: ParsedChart["rows"] = [];

  const toValues = (entry: unknown, sizeKey?: string) => {
    if (typeof entry !== "object" || entry === null || Array.isArray(entry)) return null;
    const values: Record<string, string> = {};
    for (const [key, value] of Object.entries(entry as Record<string, unknown>)) {
      if (sizeKey && key === sizeKey) continue;
      if (value === null || value === undefined) continue;
      if (typeof value === "object") return null; // nested — not a flat chart
      values[key] = String(value);
    }
    return values;
  };

  if (Array.isArray(data)) {
    for (const entry of data) {
      if (typeof entry !== "object" || entry === null) return null;
      const record = entry as Record<string, unknown>;
      const sizeKey = Object.keys(record).find((key) => key.toLowerCase() === "size");
      if (!sizeKey || typeof record[sizeKey] !== "string") return null;
      const values = toValues(record, sizeKey);
      if (!values) return null;
      rows.push({ size: record[sizeKey], values });
    }
  } else if (typeof data === "object" && data !== null) {
    for (const [size, entry] of Object.entries(data as Record<string, unknown>)) {
      const values = toValues(entry);
      if (!values) return null;
      rows.push({ size, values });
    }
  } else {
    return null;
  }

  const columns: string[] = [];
  for (const row of rows) {
    for (const key of Object.keys(row.values)) {
      if (!columns.includes(key)) columns.push(key);
    }
  }
  if (rows.length === 0 || columns.length === 0) return null;
  return { columns, rows };
}

export function SizeChart({ cmJson, inJson }: { cmJson: string | null; inJson: string | null }) {
  const t = useT();
  const cm = useMemo(() => parseChart(cmJson), [cmJson]);
  const inches = useMemo(() => parseChart(inJson), [inJson]);
  const [unit, setUnit] = useState<"cm" | "in">(cm ? "cm" : "in");

  const chart = unit === "cm" ? cm : inches;
  if (!cm && !inches) return null;

  return (
    <details className="group border-t border-line pt-4">
      <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-medium text-ink">
        {t("pdp.size_guide")}
        <span className="text-ink-soft transition-transform group-open:rotate-180" aria-hidden="true">
          ⌄
        </span>
      </summary>

      <div className="mt-3 flex flex-col gap-3">
        {cm && inches && (
          <div className="flex w-fit gap-1 rounded-full border border-line p-0.5 text-xs font-medium">
            {(["cm", "in"] as const).map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => setUnit(option)}
                className={`rounded-full px-3 py-1 ${unit === option ? "bg-accent text-accent-ink" : "text-ink-soft"}`}
              >
                {option}
              </button>
            ))}
          </div>
        )}

        {chart && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[320px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-ink-soft">
                  <th className="py-2 pr-4 font-medium">{t("pdp.size_col")}</th>
                  {chart.columns.map((column) => (
                    <th key={column} className="py-2 pr-4 font-medium">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {chart.rows.map((row) => (
                  <tr key={row.size} className="border-b border-line last:border-0">
                    <td className="py-2 pr-4 font-medium text-ink">{row.size}</td>
                    {chart.columns.map((column) => (
                      <td key={column} className="py-2 pr-4 text-ink-soft">
                        {row.values[column] ?? "—"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </details>
  );
}
