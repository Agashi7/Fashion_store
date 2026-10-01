import type { MessageKey } from "./translate";

/** Order lifecycle statuses (backend enum values) -> interface strings. */
export const ORDER_STATUS_KEY: Record<string, MessageKey> = {
  placed: "status.placed",
  confirmed: "status.confirmed",
  packed: "status.packed",
  shipped: "status.shipped",
  out_for_delivery: "status.out_for_delivery",
  delivered: "status.delivered",
  cancelled: "status.cancelled",
  returned: "status.returned",
};
