/** GeoFusion AI web UI — local only (127.0.0.1:8851). All data comes from the local FastAPI backend via a same-origin proxy. */
const API = process.env.GEOFUSION_API_URL || "http://127.0.0.1:8850";
export default {
  reactStrictMode: true,
  poweredByHeader: false,
  eslint: { ignoreDuringBuilds: true },   // type safety is enforced by `npm run typecheck`
  async rewrites() { return [{ source: "/api/:path*", destination: `${API}/api/:path*` }]; },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Content-Type-Options", value: "nosniff" }, { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" }, { key: "X-Frame-Options", value: "DENY" },
      { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" } ] }];
  },
};
