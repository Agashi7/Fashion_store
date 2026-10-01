import type { WishlistItem } from "@/lib/api/wishlist";
import { serverGet } from "@/lib/api/server";
import { WishlistView } from "./WishlistView";

// Server-rendered first paint (F78); the client view owns the interactions.
export default async function WishlistPage() {
  const items = await serverGet<WishlistItem[]>("customer", "/wishlist", { returnTo: "/account/wishlist" });
  return <WishlistView initialItems={items} />;
}
