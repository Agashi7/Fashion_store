"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { CustomerAvatar } from "@/components/shop/CustomerAvatar";
import type { Customer } from "@/lib/api/account";
import { useT } from "@/lib/i18n/LangProvider";
import type { MessageKey } from "@/lib/i18n/translate";
import { isAuthenticated, useIsAuthenticated } from "@/lib/auth/tokens";
import { useCustomerStore } from "@/store/customer-store";

const NAV_ITEMS: { href: string; label: MessageKey }[] = [
  { href: "/account/orders", label: "acct.nav_orders" },
  { href: "/account/wallet", label: "acct.nav_wallet" },
  { href: "/account/addresses", label: "acct.nav_addresses" },
  { href: "/account/wishlist", label: "acct.nav_wishlist" },
  { href: "/account", label: "acct.nav_details" },
  { href: "/account/data-request", label: "acct.nav_privacy" },
];

/** `initialCustomer` and the render-immediately behaviour come from the server
 * layout (F78): proxy.ts has already turned away visitors with no session, so
 * the shell renders in the server HTML instead of an empty page until the
 * client has checked auth. The client still verifies on mount. */
export function AccountShell({ children, initialCustomer = null }: { children: ReactNode; initialCustomer?: Customer | null }) {
  const t = useT();
  const router = useRouter();
  const pathname = usePathname();
  // Reactive for changes *during* the session — e.g. a silent-refresh
  // failure clearing tokens while the shopper is already on an
  // /account/* page.
  const loggedIn = useIsAuthenticated("customer");
  // An intentional logout ends the session before the navigation to home
  // lands; without this the guard below would race it and send the shopper to
  // /login?next=… instead.
  const loggingOut = useRef(false);

  const storeCustomer = useCustomerStore((state) => state.customer);
  const customer = storeCustomer ?? initialCustomer;
  const fetchMe = useCustomerStore((state) => state.fetchMe);
  const saveAvatar = useCustomerStore((state) => state.saveAvatar);
  const clearAvatar = useCustomerStore((state) => state.clearAvatar);
  const isSavingAvatar = useCustomerStore((state) => state.isSavingAvatar);
  const avatarError = useCustomerStore((state) => state.error);
  const logout = useCustomerStore((state) => state.logout);

  // Guards the signed-in area on the client too: covers a session that ended
  // mid-visit and a stale server-rendered page. proxy.ts already turned away
  // visitors with no session before this rendered.
  useEffect(() => {
    // Read the cookie itself, not `loggedIn`: during hydration the hook still
    // holds its server-safe "false", which would bounce a signed-in visitor.
    if (!loggedIn && !isAuthenticated("customer") && !loggingOut.current) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [loggedIn, pathname, router]);

  // The sidebar's profile card needs the actual customer record, not
  // just "logged in" — fetched once here rather than by every page,
  // since the store is shared and every /account/* page (Profile
  // included) already calls the same fetchMe() on its own mount.
  useEffect(() => {
    fetchMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleLogout() {
    loggingOut.current = true;
    logout();
    router.push("/");
  }

  return (
    <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
      {/* Phone: a compact profile row and a one-line, swipeable menu, so the
          page the shopper opened starts on the first screen (the full card
          and stacked menu used to fill it). Desktop: the sidebar as before. */}
      <aside className="flex shrink-0 flex-col gap-3 rounded-lg border border-line bg-surface p-3 lg:w-64 lg:gap-4 lg:p-5">
        <div className="flex items-center gap-3 lg:flex-col lg:gap-2 lg:border-b lg:border-line lg:pb-4 lg:text-center">
          <CustomerAvatar
            name={customer?.name ?? null}
            avatarUrl={customer?.avatar_url ?? null}
            size={56}
            editable
            isSaving={isSavingAvatar}
            onUpload={(file) => saveAvatar(file)}
            onRemove={() => clearAvatar()}
          />
          {/* Real gap caught in live verification: a failed upload
              (bad network, an oversized file, a media-provider outage)
              previously reverted the button with zero feedback — the
              store already captured the error, nothing rendered it. */}
          {avatarError && <p className="text-xs text-danger">{avatarError}</p>}
          <div className="flex min-w-0 flex-col lg:items-center">
            <span className="truncate text-sm font-semibold text-ink">{customer?.name || t("acct.your_account")}</span>
            <span className="text-xs text-ink-soft">{customer?.phone}</span>
          </div>
        </div>

        <nav className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1 lg:mx-0 lg:flex-col lg:overflow-visible lg:px-0 lg:pb-0">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={pathname === item.href ? "page" : undefined}
              className={`whitespace-nowrap rounded-md px-3 py-2 text-sm ${
                pathname === item.href ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-bg"
              }`}
            >
              {t(item.label)}
            </Link>
          ))}
          <button
            type="button"
            onClick={handleLogout}
            className="whitespace-nowrap rounded-md px-3 py-2 text-left text-sm text-ink-soft hover:bg-bg"
          >
            {t("acct.logout")}
          </button>
        </nav>
      </aside>

      <div className="flex-1">{children}</div>
    </div>
  );
}
