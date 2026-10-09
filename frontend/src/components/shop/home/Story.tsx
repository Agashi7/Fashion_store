import Link from "next/link";
import type { TFunction } from "@/lib/i18n/translate";
import { Fabric } from "./Fabric";
import { ImageSlot } from "./ImageSlot";

/** The sourcing promise, then three cloth textures at different sizes. The
 * textures are decoration (the store has no photography of its looms yet), so
 * they carry no alt text and no caption. */
export function Story({ hasStoryPage, t }: { hasStoryPage: boolean; t: TFunction }) {
  return (
    <section className="home-reveal pt-24 sm:pt-32" aria-labelledby="home-story">
      <h2 id="home-story" className="max-w-[20ch] font-display text-3xl font-semibold tracking-[-0.03em] text-ink text-balance sm:text-4xl lg:text-5xl [&:lang(ta)]:max-w-none">
        {t("home.story_title")}
      </h2>
      <p className="mt-6 max-w-[46ch] text-lg leading-relaxed text-ink-soft">{t("home.story_text")}</p>
      <ul className="mt-6 flex flex-wrap gap-x-8 gap-y-3 font-medium text-ink">
        <li>{t("home.claim_handwoven")}</li>
        <li>{t("home.claim_zari")}</li>
      </ul>
      {/* Only offered when the owner has actually published the page, since a
          link to an unwritten page would 404. */}
      {hasStoryPage && (
        <Link href="/pages/about-us" className="mt-3 inline-flex min-h-12 items-center font-medium underline underline-offset-[5px] hover:text-accent">
          {t("home.our_story")}
        </Link>
      )}

      <div className="mt-14 grid grid-cols-6 items-start gap-3 sm:gap-4 lg:grid-cols-12">
        <ImageSlot src={null} alt="" sizes="40vw" className="col-span-4 aspect-[4/5] lg:col-span-5" fallback={<Fabric kind="warp" tone="teal" />} />
        <ImageSlot src={null} alt="" sizes="25vw" className="col-span-2 aspect-[3/5] self-end lg:col-span-4 lg:aspect-square" fallback={<Fabric kind="warp" tone="copper" />} />
        <ImageSlot src={null} alt="" sizes="25vw" className="col-span-6 aspect-[16/9] lg:col-span-3 lg:mt-14 lg:aspect-[3/4]" fallback={<Fabric kind="plain" tone="pale" />} />
      </div>
    </section>
  );
}
