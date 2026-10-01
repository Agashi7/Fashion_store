"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { CustomerAvatar } from "@/components/shop/CustomerAvatar";
import { checkAuthOnMount, useIsAuthenticated } from "@/lib/auth/tokens";
import { useCustomerStore } from "@/store/customer-store";

const NAV_ITEMS = [
  { href: "/account/orders", label: "Orders" },
  { href: "/account/wallet", label: "Wallet" },
  { href: "/account/addresses", label: "Addresses" },
  { href: "/account/wishlist", label: "Wishlist" },
  { href: "/account", label: "Account Details" },
  { href: "/account/data-request", label: "Data & Privacy" },
];

export function AccountShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  // Reactive for changes *during* the session — e.g. a silent-refresh
  // failure clearing tokens while the shopper is already on an
  // /account/* page.
  const loggedIn = useIsAuthenticated("customer");
  const [ready, setReady] = useState(false);
  // An intentional logout ends the session before the navigation to home
  // lands; without this the guard below would race it and send the shopper to
  // /login?next=… instead.
  const loggingOut = useRef(false);

  const customer = useCustomerStore((state) => state.customer);
  const fetchMe = useCustomerStore((state) => state.fetchMe);
  const saveAvatar = useCustomerStore((state) => state.saveAvatar);
  const clearAvatar = useCustomerStore((state) => state.clearAvatar);
  const isSavingAvatar = useCustomerStore((state) => state.isSavingAvatar);
  const avatarError = useCustomerStore((state) => state.error);
  const logout = useCustomerStore((state) => state.logout);

  // A hard page load straight into /account/* (a refresh, a bookmark, a
  // WhatsApp deep link) hydrates this layout with `loggedIn` still at
  // useSyncExternalStore's SSR-safe "false" (it can't read localStorage
  // on the server, so both the server and the first client render agree
  // on "false" to avoid a hydration mismatch). The real value only
  // arrives a render later — but by then a redirect effect keyed off
  // `loggedIn` alone has already fired and bounced a genuinely logged-in
  // shopper to /login. checkAuthOnMount() does a direct localStorage
  // read instead, not tied to that hydration dance, so this gets the
  // real answer on the very first run. See its doc comment for why the
  // check has to live there rather than inlined here.
  useEffect(() => {
    checkAuthOnMount("customer", (loggedInNow) => {
      if (loggedInNow) setReady(true);
      else router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Covers a token clearing later in the session, once `ready` is true.
  useEffect(() => {
    if (ready && !loggedIn && !loggingOut.current) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [ready, loggedIn, pathname, router]);

  // The sidebar's profile card needs the actual customer record, not
  // just "logged in" — fetched once here rather than by every page,
  // since the store is shared and every /account/* page (Profile
  // included) already calls the same fetchMe() on its own mount.
  useEffect(() => {
    if (ready) fetchMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);

  if (!ready) return null; // checking auth, or redirecting

  function handleLogout() {
    loggingOut.current = true;
    logout();
    router.push("/");
  }

  return (
    <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
      <aside className="flex shrink-0 flex-col gap-4 rounded-lg border border-line bg-surface p-5 lg:w-64">
        <div className="flex flex-col items-center gap-2 border-b border-line pb-4 text-center">
          <CustomerAvatar
            name={customer?.name ?? null}
            avatarUrl={customer?.avatar_url ?? null}
            size={72}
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
          <span className="text-sm font-semibold text-ink">{customer?.name || "Your account"}</span>
          <span className="text-xs text-ink-soft">{customer?.phone}</span>
        </div>

        <nav className="flex flex-col gap-1">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`rounded-md px-3 py-2 text-sm ${
                pathname === item.href ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-bg"
              }`}
            >
              {item.label}
            </Link>
          ))}
          <button
            type="button"
            onClick={handleLogout}
            className="rounded-md px-3 py-2 text-left text-sm text-ink-soft hover:bg-bg"
          >
            Log Out
          </button>
        </nav>
      </aside>

      <div className="flex-1">{children}</div>
    </div>
  );
}
