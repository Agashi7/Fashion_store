import { NextResponse, type NextRequest } from "next/server";
import { loginUrl } from "@/lib/auth/redirects";
import { hasIndicator } from "@/lib/auth/indicator";

/**
 * Server-side route guard for the signed-in areas. Without the (non-secret)
 * session indicator cookie a visitor is redirected before any page code runs,
 * so there is no flash of an empty shell and nothing to hydrate. This is a UX
 * gate only: the API enforces authentication and roles on every request, and
 * a session whose cookies have expired is handled by the pages themselves
 * (see lib/api/server.ts).
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const cookieHeader = request.headers.get("cookie");
  const isAdmin = pathname === "/admin" || pathname.startsWith("/admin/");
  const audience = isAdmin ? "staff" : "customer";

  if (isAdmin && (pathname === "/admin/login" || pathname.startsWith("/admin/login/"))) return NextResponse.next();
  if (hasIndicator(cookieHeader, audience)) return NextResponse.next();

  return NextResponse.redirect(new URL(loginUrl(audience, `${pathname}${search}`), request.url));
}

export const config = {
  matcher: ["/account/:path*", "/admin/:path*"],
};
