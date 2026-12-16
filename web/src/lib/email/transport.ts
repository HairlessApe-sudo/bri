import 'server-only';
import { promises as dns } from 'node:dns';
import net from 'node:net';
import tls from 'node:tls';
import nodemailer from 'nodemailer';
import type { OnboardingMailConfig, OnboardingMessage } from '@/lib/email/onboarding-mail.mjs';
import { smtpFailure } from '@/lib/email/onboarding-mail.mjs';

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

type Stage = { stage: string; ok: boolean; ms: number; note?: string };
export type SmtpCheck = { ok: boolean; stage: string | null; code: string | null; responseCode: number | null; stages: Stage[]; accepted?: boolean };

function timed<T>(work: () => Promise<T>) {
  const start = Date.now();
  return work().then(value => ({ value, ms: Date.now() - start }));
}

function socketStep(open: (done: (error?: Error, note?: string) => void) => net.Socket) {
  return new Promise<string | undefined>((resolve, reject) => {
    let socket: net.Socket | undefined;
    const finish = (error?: Error, note?: string) => { socket?.destroy(); if (error) reject(error); else resolve(note); };
    socket = open(finish);
    socket.setTimeout(10_000, () => finish(Object.assign(new Error('timeout'), { code: 'ETIMEDOUT' })));
    socket.once('error', error => finish(error));
  });
}

// Stage-by-stage check of the BRS mail server: DNS, TCP, TLS (certificate verified) and the SMTP greeting, then
// EHLO + AUTH, then submission of one test message to the BRI support mailbox. Only stage names, timings, the TLS
// version and sanitised codes are returned; never credentials or server reply text.
export async function smtpCheck(config: OnboardingMailConfig): Promise<SmtpCheck> {
  const stages: Stage[] = [];
  const fail = (stage: string, error: unknown): SmtpCheck => {
    const f = smtpFailure(error);
    stages.push({ stage, ok: false, ms: 0 });
    return { ok: false, stage, code: f.code, responseCode: f.responseCode, stages };
  };
  let address: string;
  try {
    const { value, ms } = await timed(() => dns.lookup(config.host));
    address = value.address; stages.push({ stage: 'dns', ok: true, ms, note: value.family === 6 ? 'IPv6' : 'IPv4' });
  } catch (error) { return fail('dns', error); }
  try {
    const { ms } = await timed(() => socketStep(done => net.connect({ host: address, port: config.port }, () => done())));
    stages.push({ stage: 'tcp', ok: true, ms });
  } catch (error) { return fail('tcp', error); }
  if (config.secure) {
    try {
      const { value, ms } = await timed(() => socketStep(done => {
        const socket = tls.connect({ host: address, port: config.port, servername: config.host, minVersion: 'TLSv1.2', rejectUnauthorized: true });
        socket.once('secureConnect', () => {
          const version = socket.getProtocol() ?? 'TLS';
          socket.once('data', chunk => {
            const greeting = String(chunk).slice(0, 3);
            done(greeting === '220' ? undefined : Object.assign(new Error('greeting'), { code: 'EGREETING', responseCode: Number(greeting) || undefined }), version);
          });
        });
        return socket;
      }));
      stages.push({ stage: 'tls', ok: true, ms, note: value }); stages.push({ stage: 'greeting', ok: true, ms: 0 });
    } catch (error) { return fail('tls', error); }
  }
  const transport = nodemailer.createTransport({
    host: config.host, port: config.port, secure: config.secure, requireTLS: !config.secure,
    auth: { user: config.user, pass: config.password }, tls: { minVersion: 'TLSv1.2', rejectUnauthorized: true },
    connectionTimeout: 10_000, greetingTimeout: 10_000, socketTimeout: 20_000, logger: false, debug: false,
  });
  try {
    try {
      const { ms } = await timed(() => transport.verify());
      stages.push({ stage: 'authentication', ok: true, ms });
    } catch (error) { return fail('authentication', error); }
    try {
      const { value, ms } = await timed(() => transport.sendMail({
        from: config.from, to: config.support, replyTo: config.support, subject: 'BRI email delivery check',
        text: `This is an automatic check of BRI transactional email (${new Date().toISOString()}). It confirms that BRI can submit email through the BRS mail server. No action is needed.`,
        headers: { 'Auto-Submitted': 'auto-generated', 'X-Auto-Response-Suppress': 'All' },
      }));
      const accepted = Array.isArray(value.accepted) && (value.accepted as unknown[]).map(a => String(typeof a === 'string' ? a : (a as { address?: string }).address).toLowerCase()).includes(config.support);
      stages.push({ stage: 'submission', ok: accepted, ms });
      return accepted ? { ok: true, stage: null, code: null, responseCode: null, stages, accepted }
        : { ok: false, stage: 'submission', code: 'RECIPIENT_NOT_ACCEPTED', responseCode: null, stages, accepted };
    } catch (error) { return fail('submission', error); }
  } finally { transport.close(); }
}
