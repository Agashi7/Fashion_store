"use client";

import { useT } from "@/lib/i18n/LangProvider";
import { INDIAN_STATES } from "@/lib/shop/indian-states";
import type { Checkout } from "./useCheckout";

/** Saved-address picker or the inline address form, plus the delivery check. */
export function AddressSection({ checkout }: { checkout: Checkout }) {
  const t = useT();
  const { loggedIn, savedAddresses, selectedAddressId, setSelectedAddressId, useInlineForm, setUseInlineForm, address, updateAddress, setQuote, quoteError, isQuoting, handleGetQuote, isUsingInlineAddress, canQuoteInline } = checkout;
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-semibold text-ink">{t("co.delivery_address")}</h2>

      {loggedIn && savedAddresses !== undefined && savedAddresses.length > 0 && !useInlineForm && (
        <div className="flex flex-col gap-2">
          {savedAddresses.map((saved) => (
            <label
              key={saved.id}
              className={`flex cursor-pointer items-start gap-2.5 rounded-md border p-3 text-sm ${
                selectedAddressId === saved.id ? "border-accent bg-accent/5" : "border-line"
              }`}
            >
              <input
                type="radio"
                name="saved-address"
                className="mt-1"
                checked={selectedAddressId === saved.id}
                onChange={() => setSelectedAddressId(saved.id)}
              />
              <span className="flex flex-col gap-0.5">
                <span className="flex items-center gap-2 font-medium text-ink">
                  {saved.label}
                  {saved.is_default && (
                    <span className="rounded bg-line px-1.5 py-0.5 text-[10px] font-semibold uppercase text-ink-soft">
                      {t("co.default")}
                    </span>
                  )}
                </span>
                <span className="text-ink-soft">
                  {saved.line1}
                  {saved.line2 ? `, ${saved.line2}` : ""}, {saved.city}, {saved.state} {saved.pincode}
                </span>
              </span>
            </label>
          ))}
          <button
            type="button"
            onClick={() => {
              setUseInlineForm(true);
              setSelectedAddressId(null);
              setQuote(null);
            }}
            className="w-fit text-sm font-medium text-accent hover:underline"
          >
            {t("co.use_new_address")}
          </button>
        </div>
      )}

      {(useInlineForm || savedAddresses === undefined || savedAddresses.length === 0) && (
        <>
          {loggedIn && savedAddresses !== undefined && savedAddresses.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setUseInlineForm(false);
                const defaultAddress = savedAddresses.find((a) => a.is_default) ?? savedAddresses[0];
                setSelectedAddressId(defaultAddress.id);
              }}
              className="w-fit text-sm font-medium text-accent hover:underline"
            >
              {t("co.use_saved_address")}
            </button>
          )}
          <input
            value={address.line1}
            onChange={(e) => updateAddress("line1", e.target.value)}
            placeholder={t("co.line1")}
            aria-label={t("co.line1")}
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />
          <input
            value={address.line2 ?? ""}
            onChange={(e) => updateAddress("line2", e.target.value)}
            placeholder={t("co.line2")}
            aria-label={t("co.line2")}
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />
          <input
            value={address.landmark ?? ""}
            onChange={(e) => updateAddress("landmark", e.target.value)}
            placeholder={t("co.landmark")}
            aria-label={t("co.landmark")}
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              value={address.city}
              onChange={(e) => updateAddress("city", e.target.value)}
              placeholder={t("co.city")}
              aria-label={t("co.city")}
              className="min-w-0 flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            />
            <select
              aria-label={t("co.state")}
              value={address.state}
              onChange={(e) => updateAddress("state", e.target.value)}
              className="min-w-0 flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            >
              {INDIAN_STATES.map((state) => (
                <option key={state} value={state}>
                  {state}
                </option>
              ))}
            </select>
          </div>
          <input
            value={address.pincode}
            onChange={(e) => updateAddress("pincode", e.target.value.replace(/\D/g, "").slice(0, 6))}
            placeholder={t("co.pincode")}
            aria-label={t("co.pincode")}
            className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />

          <button
            type="button"
            onClick={() => handleGetQuote()}
            disabled={isQuoting || !canQuoteInline}
            className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isQuoting ? t("co.checking") : t("co.check_delivery")}
          </button>
        </>
      )}
      {quoteError && <p className="text-sm text-danger">{quoteError}</p>}
      {isQuoting && !isUsingInlineAddress && <p className="text-sm text-ink-soft">{t("co.checking_delivery")}</p>}
    </div>
  );
}
