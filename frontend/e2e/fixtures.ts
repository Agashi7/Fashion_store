import { expect, test as base } from "@playwright/test";

export { expect };

/** Every spec runs through this `test`: any Content-Security-Policy violation
 * the browser reports while the page is used (enforced or report-only) fails
 * the test, so a new third-party host or inline handler can't slip in. */
export const test = base.extend({
  page: async ({ page }, provide) => {
    const violations: string[] = [];
    page.on("console", (message) => {
      const text = message.text();
      if (/Content Security Policy|Content-Security-Policy/i.test(text)) violations.push(text);
    });
    await provide(page); // (not named `use`: the React hooks lint rule matches that name)
    expect(violations, "CSP violations").toEqual([]);
  },
});
