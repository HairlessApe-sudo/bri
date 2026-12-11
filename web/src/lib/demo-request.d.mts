export type DemoRequestState =
  | { status: 'idle' }
  | { status: 'sent' }
  | { status: 'unavailable'; message: string }
  | { status: 'error'; message: string }
  | { status: 'invalid'; message: string; errors: Record<string, string> };
export declare const DEMO_INTERESTS: ReadonlyArray<readonly [string, string]>;
export declare const MIN_FILL_MS: number;
export declare const GENERIC_FAILURE: string;
export declare const NOT_ENABLED: string;
export declare function validateDemoRequest(form: FormData): { ok: boolean; values: Record<string, unknown>; errors: Record<string, string> };
export declare function looksAutomated(form: FormData, now: number): boolean;
export type DemoDeliveryConfig = { host: string; port: number; secure: boolean; user: string; password: string; from: string; recipient: string; turnstileSecret: string; origin: string; hostname: string };
export declare function readDemoDeliveryConfig(env: Record<string, string | undefined>): { state: 'disabled' } | { state: 'incomplete'; missing: string[] } | { state: 'invalid'; problems: string[] } | { state: 'ready'; config: DemoDeliveryConfig };
export type DemoMail = { to: string; from: string; replyTo: string; subject: string; text: string; headers: Record<string, string> };
export declare function buildDemoEmail(values: Record<string, unknown>, options: { recipient: string; from: string; origin: string; now: number }): DemoMail;
export declare function createRateLimiter(options?: { limit?: number; windowMs?: number; maxKeys?: number }): (key: string, now: number) => boolean;
export declare function verifyTurnstileToken(token: unknown, options: { secret: string; remoteIp?: string; fetchImpl?: typeof fetch; expectedHostname?: string }): Promise<boolean>;
export declare function handleDemoRequest(form: FormData, deps: {
  env: Record<string, string | undefined>; now: number; clientKey: string; remoteIp?: string;
  allow: (key: string, now: number) => boolean;
  verifyTurnstile?: typeof verifyTurnstileToken;
  sendMail: (config: DemoDeliveryConfig, mail: DemoMail) => Promise<unknown>;
  log?: (...args: unknown[]) => void;
}): Promise<DemoRequestState>;
