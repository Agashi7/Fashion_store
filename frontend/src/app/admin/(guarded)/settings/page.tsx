"use client";

import { useEffect, useState } from "react";
import { StatCard } from "@/components/admin/StatCard";
import { getStoreSettings, listServiceablePincodes } from "@/lib/api/admin-settings";
import type { ServiceablePincode, StoreSettings } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";
import { BusinessInfoCard } from "@/components/admin/settings/BusinessInfoCard";
import { PolicyCard } from "@/components/admin/settings/PolicyCard";
import { CodPolicyCard } from "@/components/admin/settings/CodPolicyCard";
import { BankDetailsCard } from "@/components/admin/settings/BankDetailsCard";
import { PincodesCard } from "@/components/admin/settings/PincodesCard";

// Owner-only on the backend (require_owner) throughout — store-wide
// business/tax/COD/return-policy configuration and payout bank
// details, not day-to-day fulfillment work.
export default function StoreSettingsPage() {
  const [settings, setSettings] = useState<StoreSettings | null>(null);
  const [pincodes, setPincodes] = useState<ServiceablePincode[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getStoreSettings()
      .then(setSettings)
      .catch((err) => setError(errorMessage(err, "Could not load store settings — you may not have permission.")));
    listServiceablePincodes()
      .then(setPincodes)
      .catch(() => {});
  }, []);

  if (error && !settings) return <p className="text-sm text-danger">{error}</p>;
  if (!settings) return <p className="text-sm text-ink-soft">Loading…</p>;

  return (
    // No page-level <h1> — the admin topbar already shows "Settings"
    // for this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Default GST rate" value={`${settings.default_tax_rate_percent}%`} />
        <StatCard label="Return window" value={`${settings.return_window_days}d`} />
        <StatCard label="Serviceable pin codes" value={pincodes ? String(pincodes.length) : "…"} />
        <StatCard label="COD-enabled pin codes" value={pincodes ? String(pincodes.filter((p) => p.cod_enabled).length) : "…"} />
      </div>

      <BusinessInfoCard settings={settings} onSaved={setSettings} />
      <PolicyCard settings={settings} onSaved={setSettings} />
      <CodPolicyCard settings={settings} onSaved={setSettings} />
      <BankDetailsCard settings={settings} onSaved={setSettings} />
      <PincodesCard pincodes={pincodes} onChanged={setPincodes} />
    </div>
  );
}
