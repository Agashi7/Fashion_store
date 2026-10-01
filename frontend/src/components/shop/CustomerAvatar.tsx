"use client";

import { useT } from "@/lib/i18n/LangProvider";
import Image from "next/image";
import { useRef } from "react";

/** The account page's avatar — a real uploaded photo (F17:
 * `Customer.avatar_url`, same Cloudinary pipeline the product image
 * editor already uses) when the shopper has set one, and their own
 * initial on a colour circle when they haven't. Never a stock photo or
 * a generated face standing in for a real person — the same honesty
 * rule the PDP's review avatars already follow, just with a real photo
 * now genuinely available to show instead of only ever the initial. */
export function CustomerAvatar({
  name,
  avatarUrl,
  size = 80,
  editable = false,
  isSaving = false,
  onUpload,
  onRemove,
}: {
  name: string | null;
  avatarUrl: string | null;
  size?: number;
  editable?: boolean;
  isSaving?: boolean;
  onUpload?: (file: File) => void;
  onRemove?: () => void;
}) {
  const t = useT();
  const inputRef = useRef<HTMLInputElement>(null);
  const initial = (name?.trim().charAt(0) || "?").toUpperCase();

  return (
    <div className="flex flex-col items-center gap-2">
      <div
        className="relative shrink-0 overflow-hidden rounded-full bg-accent text-accent-ink"
        style={{ width: size, height: size }}
      >
        {avatarUrl ? (
          <Image src={avatarUrl} alt="" fill sizes={`${size}px`} className="object-cover" />
        ) : (
          <span
            className="flex h-full w-full items-center justify-center font-semibold"
            style={{ fontSize: size * 0.4 }}
            aria-hidden="true"
          >
            {initial}
          </span>
        )}
      </div>

      {editable && (
        <div className="flex items-center gap-3 text-xs">
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            disabled={isSaving}
            className="font-medium text-accent hover:underline disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isSaving ? t("acct.saving") : avatarUrl ? t("acct.change_photo") : t("acct.add_photo")}
          </button>
          {avatarUrl && onRemove && (
            <button
              type="button"
              onClick={onRemove}
              disabled={isSaving}
              className="text-ink-soft hover:text-danger disabled:cursor-not-allowed disabled:opacity-50"
            >
              Remove
            </button>
          )}
          <input
            ref={inputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file && onUpload) onUpload(file);
              event.target.value = "";
            }}
          />
        </div>
      )}
    </div>
  );
}
