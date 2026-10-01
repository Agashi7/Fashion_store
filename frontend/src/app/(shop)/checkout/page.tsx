"use client";

import Link from "next/link";
import { AddressSection } from "@/components/checkout/AddressSection";
import { GuestPhoneField } from "@/components/checkout/GuestPhoneField";
import { OrderPlacedPanel } from "@/components/checkout/OrderPlacedPanel";
import { OrderSummaryPanel } from "@/components/checkout/OrderSummaryPanel";
import { PaymentMethodSection } from "@/components/checkout/PaymentMethodSection";
import { WalletSection } from "@/components/checkout/WalletSection";
import { useCheckout } from "@/components/checkout/useCheckout";
import { useT } from "@/lib/i18n/LangProvider";

// Layout only: state and behaviour live in useCheckout, each card in its own
// component under components/checkout/.
export default function CheckoutPage() {
  const t = useT();
  const checkout = useCheckout();
  const { cart, loggedIn, placedOrder, paymentStatus, paymentError, initiatePayment } = checkout;

  if (placedOrder) {
    return (
      <OrderPlacedPanel
        order={placedOrder}
        paymentStatus={paymentStatus}
        paymentError={paymentError}
        onRetry={() => initiatePayment(placedOrder)}
      />
    );
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="flex flex-col items-center gap-3 py-16 text-center">
        <p className="text-ink">{t("co.cart_empty")}</p>
        <Link href="/products" className="text-sm font-medium text-accent hover:underline">
          {t("cart.continue_shopping")}
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <nav aria-label={t("common.breadcrumb")} className="flex items-center gap-1.5 text-[13px] text-ink-soft">
        <Link href="/" className="hover:text-accent">
          {t("common.home")}
        </Link>
        <span aria-hidden="true">/</span>
        <Link href="/cart" className="hover:text-accent">
          {t("cart.breadcrumb_cart")}
        </Link>
        <span aria-hidden="true">/</span>
        <span className="text-ink">{t("co.title")}</span>
      </nav>

      <h1 className="font-serif text-2xl font-semibold text-ink">{t("co.title")}</h1>

      <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
        <div className="flex flex-1 flex-col gap-5">
          {!loggedIn && <GuestPhoneField checkout={checkout} />}
          <AddressSection checkout={checkout} />
          <WalletSection checkout={checkout} />
          <PaymentMethodSection checkout={checkout} />
        </div>

        <OrderSummaryPanel checkout={checkout} />
      </div>
    </div>
  );
}
