import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The API is a separate FastAPI service, so the site ships as static files.
  // Cache Components and Partial Prefetching are not supported with static
  // export, so they stay off.
  output: "export",
  // The development badge would sit on top of the Ask panel.
  devIndicators: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
