'use server';

import 'server-only';
import { createHash } from 'node:crypto';
import { headers } from 'next/headers';
import nodemailer from 'nodemailer';
import { createRateLimiter, handleDemoRequest, type DemoDeliveryConfig, type DemoMail, type DemoRequestState } from '@/lib/demo-request.mjs';

// Per-instance limiter: a second line behind Turnstile, not the only control.
const allow = createRateLimiter({ limit: 3, windowMs: 10 * 60 * 1000 });

async function sendMail(config: DemoDeliveryConfig, mail: DemoMail) {
  const transport = nodemailer.createTransport({
    host: config.host, port: config.port, secure: config.secure, requireTLS: !config.secure,
    auth: { user: config.user, pass: config.password }, tls: { minVersion: 'TLSv1.2' },
    connectionTimeout: 10_000, greetingTimeout: 10_000, socketTimeout: 20_000,
  });
  try { await transport.sendMail(mail); } finally { transport.close(); }
}

export async function submitDemoRequest(_previous: DemoRequestState, form: FormData): Promise<DemoRequestState> {
  const h = await headers();
  // Only Vercel's own header is trusted: it is set by the platform and cannot be supplied
  // by the client. Without it every request shares one bucket (fails towards limiting).
  const remoteIp = (h.get('x-vercel-forwarded-for') ?? '').split(',')[0].trim() || undefined;
  // The address is used for abuse control only and kept as an in-memory hash.
  const clientKey = createHash('sha256').update('bri-demo:' + (remoteIp ?? 'unknown')).digest('hex').slice(0, 32);
  return handleDemoRequest(form, {
    env: process.env, now: Date.now(), clientKey, remoteIp, allow, sendMail,
    log: (event, ...detail) => console.warn('[BRI_DEMO_REQUEST]', event, ...detail),
  });
}
