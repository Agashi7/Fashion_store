import { NextResponse, type NextRequest } from "next/server";
import { loginUrl } from "@/lib/auth/redirects";
import { hasIndicator } from "@/lib/auth/indicator";
import { LANG_COOKIE, LANG_COOKIE_MAX_AGE, parseLang } from "@/lib/i18n/lang";

/**
 * Two jobs, both before any page code runs:
 *
 * 1. `?lang=ta|en` (a shared Tamil link) becomes the language cookie and the
 *    visitor is redirected to the same URL without the parameter, so server
 *    components only ever read one source of truth (the cookie).
 * 2. Server-side route guard for the signed-in areas. Without the (non-secret)
 *    session indicator cookie a visitor is redirected before any page code
 *    runs, so there is no flash of an empty shell and nothing to hydrate. This
 *    is a UX gate only: the API enforces authentication and roles on every
 *    request, and a session whose cookies have expired is handled by the
 *    pages themselves (see lib/api/server.ts).
 */
export function proxy(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl;

  const requestedLang = parseLang(searchParams.get("lang"));
  if (requestedLang && !pathname.startsWith("/api/")) {
    const clean = request.nextUrl.clone();
    clean.searchParams.delete("lang");
    const response = NextResponse.redirect(clean);
    response.cookies.set(LANG_COOKIE, requestedLang, { path: "/", maxAge: LANG_COOKIE_MAX_AGE, sameSite: "lax" });
    return response;
  }

  const cookieHeader = request.headers.get("cookie");
  const isAdmin = pathname === "/admin" || pathname.startsWith("/admin/");
  const isAccount = pathname === "/account" || pathname.startsWith("/account/");
  if (!isAdmin && !isAccount) return NextResponse.next();

  const audience = isAdmin ? "staff" : "customer";
  if (isAdmin && (pathname === "/admin/login" || pathname.startsWith("/admin/login/"))) return NextResponse.next();
  if (hasIndicator(cookieHeader, audience)) return NextResponse.next();

  return NextResponse.redirect(new URL(loginUrl(audience, `${pathname}${search}`), request.url));
}

export const config = {
  // Every page, but not Next internals, the API proxy or static files.
  matcher: ["/((?!_next/|api/|favicon.ico|robots.txt|sitemap.xml|.*\\.[a-zA-Z0-9]+$).*)"],
};
