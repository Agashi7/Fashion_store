/** F20 — a real light/dark override behind the admin topbar's toggle
 * (see globals.css's `[data-theme]` blocks). `null` means "follow the
 * system", same three-state model `prefers-color-scheme` already
 * supported — this just adds a way to override it, not a fake switch
 * that resets on reload. */
const STORAGE_KEY = "fs_theme";

export type Theme = "light" | "dark";

export function getStoredTheme(): Theme | null {
  if (typeof window === "undefined") return null;
  const value = window.localStorage.getItem(STORAGE_KEY);
  return value === "light" || value === "dark" ? value : null;
}

export function applyTheme(theme: Theme | null): void {
  if (typeof window === "undefined") return;
  if (theme) {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem(STORAGE_KEY, theme);
  } else {
    delete document.documentElement.dataset.theme;
    window.localStorage.removeItem(STORAGE_KEY);
  }
}

/** Effective current theme, resolving "system" via the media query —
 * what the toggle button itself needs to know which icon/state to show. */
export function getEffectiveTheme(): Theme {
  const stored = getStoredTheme();
  if (stored) return stored;
  if (typeof window === "undefined") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** Inlined verbatim into root layout.tsx's a pre-hydration <script> so
 * the real theme applies before first paint, not after React mounts —
 * the usual no-flash-of-wrong-theme trick. Kept as a string (not an
 * import) since it runs outside any bundle, before hydration. */
export const NO_FLASH_THEME_SCRIPT = `(function(){try{var t=localStorage.getItem("${STORAGE_KEY}");if(t==="light"||t==="dark"){document.documentElement.dataset.theme=t;}}catch(e){}})();`;
