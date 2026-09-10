"use client";

/**
 * Custom next/image loader for Cloudinary — the spec names this exactly
 * ("Cloudinary images via next/image with a custom loader"). The backend
 * (app/core/media.py) stores Cloudinary's own `secure_url` verbatim on
 * upload, e.g.
 *   https://res.cloudinary.com/<cloud>/image/upload/v169.../products/x.jpg
 * so resizing/optimizing happens by injecting a transformation segment
 * right after `/upload/` — Cloudinary's own URL-based transform API —
 * rather than re-uploading or proxying anything.
 */
export default function cloudinaryLoader({
  src,
  width,
  quality,
}: {
  src: string;
  width: number;
  quality?: number;
}): string {
  // Non-Cloudinary sources (a placeholder during local dev without a
  // configured Cloudinary account, or any other absolute URL) pass
  // through untouched rather than producing a broken transform.
  if (!src.includes("res.cloudinary.com") || !src.includes("/upload/")) {
    return src;
  }
  const transform = `w_${width},q_${quality ?? 75},f_auto,c_limit`;
  return src.replace("/upload/", `/upload/${transform}/`);
}
