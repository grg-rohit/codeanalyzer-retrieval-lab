/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,

  // Proxy /api calls to the FastAPI backend during development.
  // In production the nginx reverse proxy handles this.
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.NEXT_PUBLIC_API_URL ?? "http://api:8000"}/api/:path*`,
      },
    ];
  },

  // Standalone output for the production Docker image
  output: process.env.NODE_ENV === "production" ? "standalone" : undefined,
};

export default nextConfig;
