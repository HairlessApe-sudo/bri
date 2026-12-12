import type { NextConfig } from 'next';
import { backendProxyPrefix } from './src/lib/backend-proxy.mjs';

const nextConfig: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  reactStrictMode: true,
  // Let exact proxy routes reject a trailing slash rather than redirecting to an allowed path.
  skipTrailingSlashRedirect: true,
  // bri.brstudios.nl is the canonical public domain. The project's default vercel.app production
  // alias redirects there (exact host only); deployment URLs, previews and protection are untouched.
  async redirects() {
    return [{ source: '/:path*', has: [{ type: 'host', value: 'bri-weld\\.vercel\\.app' }],
      destination: 'https://bri.brstudios.nl/:path*', permanent: true }];
  },
  // Do not print protected proxy URLs or invitation URL aliases/proofs.
  logging: { incomingRequests: { ignore: [backendProxyPrefix, /^\/users(?:[/?]|$)/, /^\/(?:a|%61)(?:u|%75)(?:t|%74)(?:h|%68)(?:\/|%2f)(?:i|%69)(?:n|%6e)(?:v|%76)(?:i|%69)(?:t|%74)(?:e|%65)(?:[/?]|%2f|$)/i] } },
};

export default nextConfig;
