import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  images: {
    loader: "custom",
    loaderFile: "./src/lib/media/cloudinary-loader.ts",
  },
};

export default nextConfig;
