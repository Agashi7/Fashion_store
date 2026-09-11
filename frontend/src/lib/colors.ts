/**
 * Variant colours arrive as free-text names an admin typed ("Maroon",
 * "Royal Brown"), not hex. The PDP's colour picker shows a swatch, so
 * the name has to resolve to something paintable — but guessing wrong
 * is worse than not painting at all: a shopper choosing a saree by the
 * dot would be choosing by a colour the garment isn't.
 *
 * So: paint only names that map unambiguously to a known colour, and
 * fall back to a labelled chip for everything else. The list below is
 * deliberately conservative and apparel-oriented; a name that isn't in
 * it (or a qualifier like "Royal Brown") returns null and gets the chip.
 */
const NAMED_COLORS: Record<string, string> = {
  black: "#000000",
  white: "#FFFFFF",
  ivory: "#FFFFF0",
  cream: "#FFFDD0",
  beige: "#F5F5DC",
  grey: "#808080",
  gray: "#808080",
  charcoal: "#36454F",
  silver: "#C0C0C0",
  red: "#D32F2F",
  maroon: "#800000",
  crimson: "#DC143C",
  rust: "#B7410E",
  orange: "#ED8B00",
  mustard: "#E1AD01",
  gold: "#D4AF37",
  yellow: "#F4C430",
  green: "#2E7D32",
  olive: "#808000",
  teal: "#008080",
  turquoise: "#40E0D0",
  blue: "#1565C0",
  navy: "#000080",
  indigo: "#4B0082",
  purple: "#6A1B9A",
  violet: "#7F00FF",
  lavender: "#E6E6FA",
  pink: "#E91E63",
  rose: "#FF007F",
  peach: "#FFE5B4",
  brown: "#795548",
  tan: "#D2B48C",
  bronze: "#CD7F32",
  copper: "#B87333",
};

/** The swatch colour for a variant's colour name, or `null` when the
 * name can't be resolved confidently — callers render a labelled chip
 * instead of a wrong swatch. */
export function swatchColor(name: string): string | null {
  return NAMED_COLORS[name.trim().toLowerCase()] ?? null;
}
