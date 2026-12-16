export type OnboardingMailConfig = { host: string; port: number; secure: boolean; user: string; password: string; from: string; support: string; origin: string };
export function readOnboardingMailConfig(env: Record<string, string | undefined>):
  { state: 'ready'; config: OnboardingMailConfig } | { state: 'incomplete'; missing: string[] } | { state: 'invalid'; problems: string[] };
export type OnboardingIssue = { reference: string; email: string; firstName: string; lastName: string; customerName: string;
  loginUrl: string; setupUrl: string; expiresAt: string; expiresInHours: number };
export function parseOnboardingIssue(body: unknown, options: { principalId: string; origin: string }): OnboardingIssue | null;
export type OnboardingMessage = { from: string; to: string; replyTo: string; subject: string; html: string; text: string; headers: Record<string, string> };
export function buildOnboardingEmails(issue: OnboardingIssue, config: OnboardingMailConfig, audience?: 'administrator' | 'user'): OnboardingMessage[];
export type SmtpFailure = { stage: 'dns' | 'tcp' | 'tls' | 'connection' | 'authentication' | 'envelope' | 'message' | 'content' | 'unknown'; code: string; responseCode: number | null };
export function smtpFailure(error: unknown): SmtpFailure;
export function sendOnboardingEmails(issue: OnboardingIssue, config: OnboardingMailConfig,
  sendMail: (message: OnboardingMessage) => Promise<{ accepted?: unknown[] } | undefined>, audience?: 'administrator' | 'user'):
  Promise<{ result: 'submitted' | 'partial' | 'failed'; accepted: number; failure: SmtpFailure | null }>;
