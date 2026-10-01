/** The admin shell's real routes and their real require_any_staff /
 * require_owner split — same access rules admin/(guarded)/layout.tsx
 * has always enforced, now shared between AdminSidebar (which needs
 * the grouping, for its own icons) and the topbar's page title (which
 * just needs the flat list to match a pathname against).
 */
export interface NavLink {
  href: string;
  label: string;
}

export const MAIN_MENU: NavLink[] = [
  { href: "/admin", label: "Dashboard" },
  { href: "/admin/orders", label: "Orders" },
  { href: "/admin/customers", label: "Customers" },
  { href: "/admin/logistics", label: "COD" },
  { href: "/admin/returns", label: "Returns" },
];

export const CATALOG_MENU: NavLink[] = [
  { href: "/admin/catalog", label: "Catalog" },
  { href: "/admin/catalog/categories", label: "Categories" },
  { href: "/admin/reviews", label: "Reviews" },
  { href: "/admin/content", label: "Content" },
  { href: "/admin/coupons", label: "Coupons" },
];

export const OWNER_MENU: NavLink[] = [
  { href: "/admin/marketing", label: "Marketing" },
  { href: "/admin/compliance", label: "Compliance" },
  { href: "/admin/reporting", label: "Reports" },
  { href: "/admin/settings", label: "Settings" },
  { href: "/admin/audit-log", label: "Audit log" },
  { href: "/admin/staff", label: "Team" },
];

const ALL_LINKS = [...MAIN_MENU, ...CATALOG_MENU, ...OWNER_MENU];

/** Longest-prefix match so a detail route (e.g. /admin/orders/abc123)
 * still resolves to its list page's title ("Orders"), not a blank. */
export function getPageTitle(pathname: string): string {
  let best: NavLink | null = null;
  for (const link of ALL_LINKS) {
    const matches = link.href === "/admin" ? pathname === "/admin" : pathname.startsWith(link.href);
    if (matches && (!best || link.href.length > best.href.length)) best = link;
  }
  return best?.label ?? "Admin";
}

/** Routes the API restricts to the owner (`require_owner`) — the sidebar already
 * hides them from staff, but a typed or bookmarked URL used to land on a page
 * full of raw 403 messages. The shell shows a proper notice for these instead. */
export function isOwnerOnlyPath(pathname: string): boolean {
  return OWNER_MENU.some(({ href }) => pathname === href || pathname.startsWith(`${href}/`));
}

/** Where the topbar search goes from the current page: it searches the thing
 * you are looking at, and says so in its placeholder. Pages without a list of
 * their own fall back to orders — what staff look up most. */
export interface SearchTarget {
  href: string;
  placeholder: string;
}

const ORDERS_TARGET: SearchTarget = { href: "/admin/orders", placeholder: "Search orders, customers, products…" };
const CUSTOMERS_TARGET: SearchTarget = { href: "/admin/customers", placeholder: "Search customers by name or phone…" };
const PRODUCTS_TARGET: SearchTarget = { href: "/admin/catalog", placeholder: "Search products by name…" };

export function getSearchTarget(pathname: string): SearchTarget {
  if (pathname === "/admin/customers" || pathname.startsWith("/admin/customers/")) return CUSTOMERS_TARGET;
  if (pathname === "/admin/catalog" || pathname.startsWith("/admin/catalog/products")) return PRODUCTS_TARGET;
  return ORDERS_TARGET;
}
