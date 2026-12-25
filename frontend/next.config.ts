import type { NextConfig } from "next";

function getBackendOrigin(): string {
  const configuredUrl =
    process.env.KIP_API_BASE_URL ?? "http://127.0.0.1:8000";

  const url = new URL(configuredUrl);

  if (
    !["http:", "https:"].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.pathname !== "/" ||
    url.search ||
    url.hash
  ) {
    throw new Error(
      "KIP_API_BASE_URL must be a valid HTTP or HTTPS origin.",
    );
  }

  return url.origin;
}

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,

  async rewrites() {
    const backend = getBackendOrigin();

    return [
      {
        source: "/api/kip/documents",
        destination: `${backend}/documents`,
      },
      {
        source: "/api/kip/documents/:documentId",
        destination: `${backend}/documents/:documentId`,
      },
      {
        source: "/api/kip/documents/:documentId/index",
        destination: `${backend}/documents/:documentId/index`,
      },
      {
        source: "/api/kip/questions/ask",
        destination: `${backend}/questions/ask`,
      },
      {
        source: "/api/kip/analytics/reports",
        destination: `${backend}/analytics/reports`,
      },
      {
        source: "/api/kip/analytics/reports/:reportId",
        destination: `${backend}/analytics/reports/:reportId`,
      },
      {
        source: "/api/kip/health",
        destination: `${backend}/health`,
      },
      {
        source: "/api/kip/health/ready",
        destination: `${backend}/health/ready`,
      },
    ];
  },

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
