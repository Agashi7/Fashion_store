import type { CSSProperties } from "react";

export type FabricKind = "saree" | "check" | "stripe" | "warp" | "plain";
export type FabricTone = "teal" | "copper" | "sage" | "pale" | "indigo" | "ink";

// [light end, dark end, accent thread]. Fabric colours are product colours,
// not interface colours: they stay the same in light and dark mode.
const TONES: Record<FabricTone, [string, string, string]> = {
  teal: ["#12808A", "#0A4A50", "#E8A261"],
  copper: ["#C97B3A", "#8F4A12", "#F3D9A8"],
  sage: ["#86AAA1", "#5F8A80", "#F5F8F7"],
  pale: ["#E4ECE8", "#CBDAD4", "rgba(14,107,115,0.22)"],
  indigo: ["#24506A", "#16334A", "rgba(255,255,255,0.14)"],
  ink: ["#1B4045", "#0F2A2E", "rgba(232,162,97,0.55)"],
};

const WARP = "repeating-linear-gradient(90deg,rgba(255,255,255,0.06) 0 1px,transparent 1px 3px)";
const PLEAT =
  "repeating-linear-gradient(90deg,rgba(0,0,0,0.14) 0 3px,rgba(255,255,255,0.05) 3px 28px,rgba(0,0,0,0.08) 28px 32px,transparent 32px 60px)";

/** A woven-cloth texture drawn with gradients: the stand-in shown wherever a
 * store has no photograph yet (or a photograph fails to load), so an empty
 * shop looks like cloth rather than a grey box. Never meant to pass for a
 * real product photo; every use is decorative. */
export function fabricStyle(kind: FabricKind, tone: FabricTone): CSSProperties {
  const [c1, c2, c3] = TONES[tone];
  const base = `linear-gradient(165deg,${c1},${c2})`;
  let layers: string;
  if (kind === "saree") {
    const band = (position: string) => `linear-gradient(${c3},${c3}) ${position} no-repeat`;
    layers = [band("0 82% / 100% 2px"), band("0 87% / 100% 10%"), band("0 97% / 100% 2px"), WARP, PLEAT, base].join(",");
  } else if (kind === "check") {
    layers = [
      `repeating-linear-gradient(0deg,${c3} 0 2px,transparent 2px 26px)`,
      `repeating-linear-gradient(90deg,${c3} 0 2px,transparent 2px 26px)`,
      WARP,
      base,
    ].join(",");
  } else if (kind === "stripe") {
    layers = [`repeating-linear-gradient(90deg,${c3} 0 3px,transparent 3px 22px)`, WARP, base].join(",");
  } else if (kind === "warp") {
    layers = [
      `repeating-linear-gradient(90deg,${c3} 0 1px,transparent 1px 6px)`,
      "repeating-linear-gradient(90deg,rgba(0,0,0,0.18) 0 2px,transparent 2px 16px)",
      base,
    ].join(",");
  } else {
    layers = [PLEAT, WARP, base].join(",");
  }
  return { background: layers, backgroundColor: c2 };
}

export function Fabric({ kind, tone }: { kind: FabricKind; tone: FabricTone }) {
  return <span aria-hidden="true" className="absolute inset-0 block" style={fabricStyle(kind, tone)} />;
}
