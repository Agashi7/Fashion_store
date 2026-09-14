// F19 — a real Google Maps Embed API iframe (place mode: Google
// geocodes the address live, no coordinates to store or keep in sync).
// Renders nothing without both a configured API key and a real address
// on file — never a placeholder pin standing in for a real location.
const MAPS_API_KEY = process.env.NEXT_PUBLIC_GOOGLE_MAPS_EMBED_API_KEY;

export function StoreMapEmbed({ address, title }: { address: string | null; title: string }) {
  if (!MAPS_API_KEY || !address) return null;

  const src = `https://www.google.com/maps/embed/v1/place?key=${encodeURIComponent(MAPS_API_KEY)}&q=${encodeURIComponent(address)}`;

  return (
    <iframe
      src={src}
      title={`${title} on Google Maps`}
      className="h-64 w-full rounded-lg border border-line sm:h-80"
      loading="lazy"
      referrerPolicy="no-referrer-when-downgrade"
    />
  );
}
