import type { Lang } from "./lang";
import { en, type MessageKey } from "./messages/en";
import { ta } from "./messages/ta";

export type { MessageKey };
export type Params = Record<string, string | number>;

const CATALOGS: Record<Lang, Record<MessageKey, string>> = { en, ta };

/** Looks `key` up in `lang`, filling `{name}` placeholders. A missing Tamil
 * string (impossible while ta.ts is typed against en.ts, but cheap to be safe
 * about) falls back to English rather than rendering a key. */
export function translate(lang: Lang, key: MessageKey, params?: Params): string {
  const template = CATALOGS[lang][key] || en[key];
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (whole, name: string) => (name in params ? String(params[name]) : whole));
}

export type TFunction = (key: MessageKey, params?: Params) => string;

export function makeT(lang: Lang): TFunction {
  return (key, params) => translate(lang, key, params);
}
