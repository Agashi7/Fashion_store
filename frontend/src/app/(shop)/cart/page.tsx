"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import { formatInr } from "@/lib/format";
import { useCartStore } from "@/store/cart-store";

export default function CartPage() {
  const cart = useCartStore((state) => state.cart);
  const isLoading = useCartStore((state) => state.isLoading);
  const error = useCartStore((state) => state.error);
  const fetchCart = useCartStore((state) => state.fetchCart);
  const updateItem = useCartStore((state) => state.updateItem);
  const removeItem = useCartStore((state) => state.removeItem);
  const applyCoupon = useCartStore((state) => state.applyCoupon);
  const removeCoupon = useCartStore((state) => state.removeCoupon);

  const [couponInput, setCouponInput] = useState("");
  const [hasLoadedOnce, setHasLoadedOnce] = useState(false);

  useEffect(() => {
    fetchCart().then(() => setHasLoadedOnce(true));
    // Runs once on mount — the store's own action identity is stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!hasLoadedOnce && isLoading) {
    return <p className="py-12 text-center text-sm text-ink-soft">Loading your cart…</p>;
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="flex flex-col items-center gap-3 py-16 text-center">
        <p className="text-ink">Your cart is empty.</p>
        <Link href="/products" className="text-sm font-medium text-accent hover:underline">
          Continue shopping →
        </Link>
      </div>
    );
  }

  async function handleApplyCoupon() {
    if (!couponInput.trim()) return;
    const ok = await applyCoupon(couponInput.trim());
    if (ok) setCouponInput("");
  }

  return (
    <div className="flex flex-col gap-6">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[13px] text-ink-soft">
        <Link href="/" className="hover:text-accent">
          Home
        </Link>
        <span aria-hidden="true">/</span>
        <span className="text-ink">Cart</span>
      </nav>

      <h1 className="font-serif text-2xl font-semibold text-ink">Your Cart</h1>

      <div className="flex flex-col gap-8 lg:flex-row lg:items-start">
        <div className="flex-1">
          {/* Column headers — desktop only; each row is its own
              self-labelled card at phone width instead of a table,
              since a real table can't reflow to a narrow screen without
              becoming unreadable. */}
          <div className="hidden border-b border-line pb-2 text-xs font-medium uppercase tracking-wide text-ink-soft sm:grid sm:grid-cols-[minmax(0,1fr)_100px_120px_100px]">
            <span>Product</span>
            <span className="text-right">Price</span>
            <span className="text-center">Qty</span>
            <span className="text-right">Total</span>
          </div>

          <ul className="flex flex-col divide-y divide-line">
            {cart.items.map((item) => (
              <li
                key={item.id}
                className="grid grid-cols-[72px_minmax(0,1fr)] gap-4 py-5 sm:grid-cols-[72px_minmax(0,1fr)_100px_120px_100px] sm:items-center"
              >
                <div className="relative row-span-2 h-20 w-18 shrink-0 overflow-hidden rounded-md bg-line sm:row-span-1">
                  {item.image_url ? (
                    <Image src={item.image_url} alt={item.product_name} fill sizes="72px" className="object-cover" />
                  ) : (
                    <div className="flex h-full items-center justify-center text-[10px] text-ink-soft">No image</div>
                  )}
                </div>

                <div className="flex flex-col gap-0.5">
                  <Link href={`/products/${item.product_slug}`} className="text-sm font-medium text-ink hover:underline">
                    {item.product_name}
                  </Link>
                  <span className="text-xs text-ink-soft">
                    {item.size} / {item.color}
                  </span>
                  {item.stock_warning && <span className="text-xs font-medium text-warn">{item.stock_warning}</span>}
                  <button
                    type="button"
                    disabled={isLoading}
                    onClick={() => removeItem(item.id)}
                    className="mt-1 w-fit text-xs text-ink-soft underline hover:text-danger disabled:opacity-30 sm:hidden"
                  >
                    Remove
                  </button>
                </div>

                <span className="hidden text-right text-sm text-ink-soft sm:block">{formatInr(item.unit_price)}</span>

                <div className="col-span-2 mt-2 flex items-center justify-between sm:col-span-1 sm:mt-0 sm:justify-center">
                  <div className="flex items-center rounded-md border border-line">
                    <button
                      type="button"
                      disabled={isLoading || item.quantity <= 1}
                      onClick={() => updateItem(item.id, item.quantity - 1)}
                      className="px-2.5 py-1 text-sm text-ink disabled:opacity-30"
                      aria-label="Decrease quantity"
                    >
                      −
                    </button>
                    <span className="min-w-8 text-center text-sm text-ink">{item.quantity}</span>
                    <button
                      type="button"
                      disabled={isLoading || item.quantity >= item.available_stock}
                      onClick={() => updateItem(item.id, item.quantity + 1)}
                      className="px-2.5 py-1 text-sm text-ink disabled:opacity-30"
                      aria-label="Increase quantity"
                    >
                      +
                    </button>
                  </div>
                  <span className="text-sm font-semibold text-ink sm:hidden">{formatInr(item.line_total)}</span>
                </div>

                <span className="hidden text-right text-sm font-semibold text-ink sm:block">{formatInr(item.line_total)}</span>

                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => removeItem(item.id)}
                  aria-label={`Remove ${item.product_name} from cart`}
                  className="hidden text-ink-soft hover:text-danger disabled:opacity-30 sm:block"
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <polyline points="3 6 5 6 21 6" />
                    <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6m5 0V4a2 2 0 0 1 2-2h0a2 2 0 0 1 2 2v2" />
                  </svg>
                </button>
              </li>
            ))}
          </ul>

          <Link href="/products" className="mt-6 inline-block text-sm font-medium text-accent hover:underline">
            ← Continue shopping
          </Link>
        </div>

        <div className="flex w-full flex-col gap-4 rounded-lg border border-line bg-surface p-4 lg:w-80 lg:shrink-0">
          <div className="flex flex-col gap-2">
            <span className="text-xs font-medium text-ink-soft">Coupon code</span>
            {cart.coupon_code ? (
              <div className="flex items-center justify-between rounded-md bg-good-soft px-3 py-2 text-sm">
                <span className="font-medium text-good">{cart.coupon_code}</span>
                <button type="button" onClick={() => removeCoupon()} className="text-xs text-ink-soft underline">
                  Remove
                </button>
              </div>
            ) : (
              <div className="flex gap-2">
                <input
                  type="text"
                  value={couponInput}
                  onChange={(e) => setCouponInput(e.target.value.toUpperCase())}
                  placeholder="Enter coupon code"
                  className="min-w-0 flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink focus:border-accent focus:outline-none"
                />
                <button
                  type="button"
                  onClick={handleApplyCoupon}
                  disabled={isLoading}
                  className="shrink-0 rounded-md border border-line px-3 py-1.5 text-sm font-medium text-ink hover:border-accent disabled:opacity-50"
                >
                  Apply
                </button>
              </div>
            )}
            {cart.coupon_invalid_reason && <span className="text-xs text-danger">{cart.coupon_invalid_reason}</span>}
          </div>

          <div className="flex flex-col gap-1 border-t border-line pt-3 text-sm">
            <div className="flex justify-between text-ink-soft">
              <span>Subtotal</span>
              <span className="font-semibold text-ink">{formatInr(cart.subtotal)}</span>
            </div>
            {cart.coupon_discount > 0 && (
              <div className="flex justify-between text-good">
                <span>Coupon discount</span>
                <span>−{formatInr(cart.coupon_discount)}</span>
              </div>
            )}
            <p className="pt-1 text-xs text-ink-soft">Tax and shipping are calculated at checkout.</p>
          </div>

          {error && <p className="text-sm text-danger">{error}</p>}

          <Link
            href={cart.has_stock_warnings ? "#" : "/checkout"}
            aria-disabled={cart.has_stock_warnings}
            className={`w-full rounded-md py-3 text-center text-sm font-semibold ${
              cart.has_stock_warnings
                ? "cursor-not-allowed bg-line text-ink-soft"
                : "bg-accent text-accent-ink hover:opacity-90"
            }`}
            onClick={(e) => cart.has_stock_warnings && e.preventDefault()}
          >
            {cart.has_stock_warnings ? "Resolve stock issues to continue" : "Proceed to Checkout"}
          </Link>
        </div>
      </div>
    </div>
  );
}
