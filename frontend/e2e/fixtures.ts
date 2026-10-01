import { expect, test as base } from "@playwright/test";

export { expect };

const CSP = /Content Security Policy|Content-Security-Policy/i;
// React reports a server/client mismatch as a console error; production builds
// only carry the minified code (#418 text mismatch, #423/#425 recoverable).
const HYDRATION = /hydrat|Minified React error #(418|423|425)/i;

/** Every spec runs through this `test`: a Content-Security-Policy violation, a
 * React hydration mismatch or an uncaught page exception fails the test, so a
 * new third-party host, inline handler or server/client divergence can't slip in. */
export const test = base.extend({
  page: async ({ page }, provide) => {
    const problems: string[] = [];
    page.on("console", (message) => {
      const text = message.text();
      if (CSP.test(text)) problems.push(`CSP: ${text}`);
      else if (message.type() === "error" && HYDRATION.test(text)) problems.push(`hydration: ${text}`);
    });
    page.on("pageerror", (error) => problems.push(`uncaught: ${error.message}`));
    await provide(page); // (not named `use`: the React hooks lint rule matches that name)
    expect(problems, "CSP / hydration / uncaught errors").toEqual([]);
  },
});
