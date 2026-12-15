import 'server-only';
import nodemailer from 'nodemailer';
import type { OnboardingMailConfig, OnboardingMessage } from '@/lib/email/onboarding-mail.mjs';

// SMTP transport for BRI transactional email: TLS 1.2+ with certificate verification, short timeouts, one
// connection per sending action. Credentials stay in server-side environment variables; nothing is logged.
export function smtpSender(config: OnboardingMailConfig) {
  return async (message: OnboardingMessage) => {
    const transport = nodemailer.createTransport({
      host: config.host, port: config.port, secure: config.secure, requireTLS: !config.secure,
      auth: { user: config.user, pass: config.password }, tls: { minVersion: 'TLSv1.2', rejectUnauthorized: true },
      connectionTimeout: 10_000, greetingTimeout: 10_000, socketTimeout: 20_000, logger: false, debug: false,
    });
    try { return await transport.sendMail(message); } finally { transport.close(); }
  };
}
