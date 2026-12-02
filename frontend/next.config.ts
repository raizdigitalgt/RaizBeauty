import type { NextConfig } from "next";

const config: NextConfig = {
  distDir: process.env.RAIZ_E2E_DIST === "1" ? ".next-playwright" : ".next",
  poweredByHeader: false,
  devIndicators: false,
  output: "standalone",
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination:
          (process.env.API_BASE_URL ?? "http://127.0.0.1:8000") +
          "/api/v1/:path*",
      },
    ];
  },
};

export default config;
