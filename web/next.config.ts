import type { NextConfig } from 'next';
import { backendProxyPrefix } from './src/lib/backend-proxy.mjs';

const nextConfig: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  reactStrictMode: true,
  // Let exact proxy routes reject a trailing slash rather than redirecting to an allowed path.
  skipTrailingSlashRedirect: true,
  // Do not print protected proxy URLs or invitation URL aliases/proofs.
  logging: { incomingRequests: { ignore: [backendProxyPrefix, /^\/users(?:[/?]|$)/, /^\/(?:a|%61)(?:u|%75)(?:t|%74)(?:h|%68)(?:\/|%2f)(?:i|%69)(?:n|%6e)(?:v|%76)(?:i|%69)(?:t|%74)(?:e|%65)(?:[/?]|%2f|$)/i] } },
};

export default nextConfig;
